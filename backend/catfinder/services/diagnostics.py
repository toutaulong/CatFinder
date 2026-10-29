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


async def build_text_summary(
    root: Path,
    session: AsyncSession,
    *,
    config: Mapping[str, object] | None = None,
) -> str:
    """Build a human-readable, fully-redacted diagnostic log (no secrets)."""
    from catfinder.db.models import Article, RunEvent, Task, TaskConfig, TaskRun

    lines: list[str] = ["CatFinder diagnostics", "=" * 21, ""]

    # Credentials & email — state only, never values.
    user = (config or {}).get("user")
    if isinstance(user, Mapping):
        lines.append("[Credentials & email]")
        lines.append(f"  contact_email: {'configured' if user.get('contact_email') else 'not set'}")
        for key, label in (
            ("core_api_key", "core_api_key"),
            ("openalex_api_key", "openalex_api_key"),
            ("springer_nature_api_key", "springer_nature_api_key"),
            ("elsevier_api_key", "elsevier_api_key"),
        ):
            lines.append(f"  {label}: {'configured' if user.get(key) else 'not set'}")
        lines.append("")

    # Active task preset (resolved from the DB, not the runtime defaults).
    runs = list(await session.scalars(select(TaskRun).order_by(TaskRun.id.desc()).limit(20)))
    lines.append(f"[Recent runs] ({len(runs)})")
    for run in runs:
        task = await session.get(Task, run.task_id)
        name = task.name if task is not None else f"task#{run.task_id}"
        lines.append(
            f"  run #{run.id} task={name!r} status={run.status} "
            f"discovered={run.discovered_count} scored={run.scored_count} "
            f"downloaded={run.downloaded_count} failed={run.failed_count} "
            f"bot_blocked={run.blocked_count}"
            f"{f' stop={run.stop_reason}' if run.stop_reason else ''}"
        )
    lines.append("")

    # Task preset of the most recent run (actual saved config).
    if runs:
        recent = runs[0]
        task_config = await session.scalar(
            select(TaskConfig).where(TaskConfig.task_id == recent.task_id)
        )
        if task_config is not None:
            recent_task = await session.get(Task, recent.task_id)
            lines.append(
                f"[Task preset] (task={recent_task.name if recent_task else recent.task_id})"
            )
            for key in (
                "profile",
                "keyword_groups",
                "discovery_source_order",
                "retrieval_source_order",
                "weight_age",
                "weight_metric",
                "weight_citations",
                "delay_ms",
                "limit_count",
                "storage_mode",
            ):
                lines.append(f"  {key}: {getattr(task_config, key, None)!r}")
            lines.append("")

    # Recent run log lines (per-article retrieval outcomes + candidate breakdown).
    log_events = list(
        await session.scalars(
            select(RunEvent)
            .where(RunEvent.kind == "log_line")
            .order_by(RunEvent.id.desc())
            .limit(200)
        )
    )
    lines.append(f"[Recent log lines] ({len(log_events)}, newest first)")
    for event in log_events:
        payload = event.payload or {}
        lines.append(f"  {payload.get('message') or event.kind}")
    lines.append("")

    attempts = list(
        await session.scalars(select(FetchAttempt).order_by(FetchAttempt.id.desc()).limit(200))
    )
    doi_by_id: dict[int, str | None] = {}
    if attempts:
        doi_by_id = {
            row.id: row.doi
            for row in await session.scalars(
                select(Article).where(Article.id.in_([a.article_id for a in attempts]))
            )
        }
    lines.append(f"[Recent retrieval attempts] ({len(attempts)}, newest first)")
    for attempt in attempts:
        lines.append(
            f"  article={attempt.article_id} "
            f"doi={doi_by_id.get(attempt.article_id or -1)} "
            f"source={attempt.source} "
            f"route={attempt.route_id} outcome={attempt.outcome} "
            f"http={attempt.http_status}"
            f"{f' reason={attempt.block_reason_code}' if attempt.block_reason_code else ''}"
        )
    lines.append("")

    errors = list(
        await session.scalars(
            select(RunEvent).where(RunEvent.kind == "error").order_by(RunEvent.id.desc()).limit(50)
        )
    )
    lines.append(f"[Recent errors] ({len(errors)})")
    for event in errors:
        payload = event.payload or {}
        lines.append(f"  run={event.run_id} {payload.get('message') or event.kind}")
    lines.append("")

    logs_dir = root / "logs"
    if logs_dir.is_dir():
        for log in sorted(logs_dir.glob("*.log"))[-3:]:
            try:
                tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
            except OSError:
                continue
            lines.append(f"[log {log.name}] (last {len(tail)} lines)")
            lines.extend(tail)
            lines.append("")

    return "\n".join(lines)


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
