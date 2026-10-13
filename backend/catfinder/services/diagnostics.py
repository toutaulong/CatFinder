# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Diagnostics zip service: logs + redacted config/environment + last 200 attempts (§15)."""

from __future__ import annotations

import json
import os
import zipfile
from collections.abc import AsyncIterator, Mapping
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import FetchAttempt

_SECRET_KEYS = (
    "api_key",
    "core_api_key",
    "springer_nature_api_key",
    "contact_email",
    "email",
    "password",
    "token",
    "authorization",
    "secret",
)


def redact_config(cfg: Mapping[str, object]) -> dict[str, object]:
    """Strip secret-like keys and contact addresses from a mapping."""
    result: dict[str, object] = {}
    for key, value in cfg.items():
        if any(secret in key.lower() for secret in _SECRET_KEYS):
            result[key] = "<redacted>"
        elif isinstance(value, dict):
            result[key] = redact_config({str(k): v for k, v in value.items()})
        else:
            result[key] = value
    return result


async def build_diagnostics(
    root: Path,
    session: AsyncSession,
    target: Path,
    *,
    config: Mapping[str, object] | None = None,
) -> Path:
    """Write a diagnostics zip; return its path."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "environment.json",
            json.dumps(redact_config(dict(os.environ)), indent=2, sort_keys=True),
        )
        if config is not None:
            archive.writestr(
                "config.json",
                json.dumps(redact_config(config), indent=2, sort_keys=True),
            )
        logs_dir = root / "logs"
        if logs_dir.is_dir():
            for log in sorted(logs_dir.glob("*.log")):
                archive.write(log, arcname=f"logs/{log.name}")
        attempts = list(
            await session.scalars(select(FetchAttempt).order_by(FetchAttempt.id.desc()).limit(200))
        )
        rows = [
            {
                "id": a.id,
                "article_id": a.article_id,
                "source": a.source,
                "adapter_id": a.adapter_id,
                "route_id": a.route_id,
                "outcome": a.outcome,
                "http_status": a.http_status,
                "block_reason_code": a.block_reason_code,
                "attempted_at": a.attempted_at,
            }
            for a in attempts
        ]
        archive.writestr("fetch_attempts.json", json.dumps(rows, indent=2, sort_keys=True))
    return target


async def stream_diagnostics(
    root: Path,
    session: AsyncSession,
    *,
    config: Mapping[str, object] | None = None,
) -> AsyncIterator[bytes]:
    """Build to a temp file and stream it; the temp artifact is always deleted."""
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    target = Path(tmp_name)
    try:
        await build_diagnostics(root, session, target, config=config)
        with target.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                yield chunk
    finally:
        target.unlink(missing_ok=True)
