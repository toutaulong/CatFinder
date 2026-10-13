# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""prune service: remove only duplicates, .part leftovers, and opted-out zips (§10)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile
from catfinder.services.verify import _sha256_file


@dataclass(frozen=True)
class PruneReport:
    bytes_reclaimed: int
    files_removed: int


def is_acknowledged(task_root: Path, paper_id: str) -> bool:
    """Return True when CatFilter has acknowledged extraction of ``paper_id``."""
    return (task_root / "extraction" / f"{paper_id}.done").is_file()


async def prune(task_root: Path, session: AsyncSession) -> PruneReport:
    """Remove ``.part`` leftovers, byte-identical duplicates, and orphan ``.zip`` files."""
    downloads = task_root / "downloads"
    bytes_reclaimed = 0
    removed = 0

    for part in downloads.rglob("*.part"):
        if part.is_file():
            bytes_reclaimed += part.stat().st_size
            part.unlink(missing_ok=True)
            removed += 1

    referenced = {
        af.original_filename
        for af in await session.scalars(select(ArticleFile))
        if af.original_filename
    }

    seen: dict[str, Path] = {}
    for path in sorted(downloads.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix == ".zip" and path.name not in referenced:
            bytes_reclaimed += path.stat().st_size
            path.unlink(missing_ok=True)
            removed += 1
            continue
        digest = _sha256_file(path)
        if digest is None:
            continue
        if digest in seen:
            bytes_reclaimed += path.stat().st_size
            path.unlink(missing_ok=True)
            removed += 1
        else:
            seen[digest] = path

    return PruneReport(bytes_reclaimed=bytes_reclaimed, files_removed=removed)


async def delete_acknowledged_archives(task_root: Path, session: AsyncSession) -> int:
    """Delete archive folders gated by ``.done`` acknowledgement + hash verification."""
    extraction_dir = task_root / "extraction"
    if not extraction_dir.is_dir():
        return 0
    reclaimed = 0
    for done in sorted(extraction_dir.glob("*.done")):
        paper_id = done.stem
        if not paper_id.isdigit():
            continue
        article = await session.get(Article, int(paper_id))
        if article is None:
            continue
        folder = task_root / "downloads" / (article.folder_name or "")
        if not folder.is_dir():
            continue
        main = await session.scalar(
            select(ArticleFile).where(
                ArticleFile.article_id == article.id,
                ArticleFile.role == "main",
            )
        )
        if (
            main is not None
            and _sha256_file(folder / (main.original_filename or "")) != main.sha256
        ):
            continue  # hash mismatch: do not delete
        reclaimed += _folder_bytes(folder)
        shutil.rmtree(folder, ignore_errors=True)
        done.unlink(missing_ok=True)
    return reclaimed


def _folder_bytes(folder: Path) -> int:
    total = 0
    for path in folder.rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total
