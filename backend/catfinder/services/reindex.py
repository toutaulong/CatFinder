# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""re-index service: rebuild files/article_files from the filesystem (§10)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile
from catfinder.enums import FileRole
from catfinder.services.verify import _sha256_file
from catfinder.storage.writer import register_blob

_SI_RE = re.compile(r"^si_(\d+)\.(.+)$")


def sidecar_path(file_path: Path) -> Path:
    """Return the ``.meta.json`` sidecar path for a file."""
    return file_path.with_name(file_path.name + ".meta.json")


def _infer_role_ordinal(filename: str) -> tuple[str, int] | None:
    if filename == "article.pdf":
        return (FileRole.MAIN.value, 0)
    match = _SI_RE.match(filename)
    if match:
        return (FileRole.SI.value, int(match.group(1)))
    return None


def _str(meta: dict[str, object], key: str) -> str | None:
    value = meta.get(key)
    return value if isinstance(value, str) else None


async def reindex(task_root: Path, session: AsyncSession) -> int:
    """Rebuild files/article_files from downloads/ + optional sidecars; return count."""
    downloads = task_root / "downloads"
    articles = list(await session.scalars(select(Article)))
    count = 0
    for article in articles:
        folder = downloads / (article.folder_name or "")
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            inferred = _infer_role_ordinal(path.name)
            if inferred is None:
                continue
            role, ordinal = inferred
            meta: dict[str, object] = {}
            if sidecar_path(path).is_file():
                try:
                    parsed = json.loads(sidecar_path(path).read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    parsed = None
                if isinstance(parsed, dict):
                    meta = parsed
            sha256 = _sha256_file(path)
            if sha256 is None:
                continue
            size = path.stat().st_size
            fmt = path.suffix.lstrip(".") or None
            await register_blob(session, sha256, size_bytes=size, fmt=fmt)
            session.add(
                ArticleFile(
                    article_id=article.id,
                    sha256=sha256,
                    role=role,
                    ordinal=ordinal,
                    source=_str(meta, "source"),
                    source_url=_str(meta, "source_url"),
                    final_url=_str(meta, "final_url"),
                    original_filename=path.name,
                    format=fmt,
                    size_bytes=size,
                    status="downloaded",
                    validation_result=_str(meta, "validation_result"),
                    version_type=_str(meta, "version_type"),
                    adapter_id=_str(meta, "adapter_id"),
                    route_id=_str(meta, "route_id"),
                    license_raw=_str(meta, "license_raw"),
                    downloaded_at=_str(meta, "downloaded_at"),
                )
            )
            count += 1
    await session.flush()
    return count
