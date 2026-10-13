# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""verify-task / verify-dataset re-hash services (§10)."""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile

_SKIP_NAMES = frozenset(
    {"manifest.csv", "manifest_files.csv", "manifest.jsonl", "dataset.json", "_READY"}
)


@dataclass(frozen=True)
class VerifyReport:
    ok: bool
    missing: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def verify_file(rel_path: Path, expected_sha256: str) -> bool:
    """Return True when ``rel_path`` hashes to ``expected_sha256``."""
    return _sha256_file(rel_path) == expected_sha256


def _extra_files(base: Path, expected: set[Path], task_root: Path) -> list[str]:
    extra: list[str] = []
    if not base.is_dir():
        return extra
    for path in base.rglob("*"):
        if path.is_file() and path.resolve() not in expected:
            extra.append(str(path.relative_to(task_root)))
    return extra


async def verify_task(task_root: Path, session: AsyncSession) -> VerifyReport:
    """Re-hash every article_file against the archive; report missing/mismatched/extra."""
    downloads = task_root / "downloads"
    missing: list[str] = []
    mismatched: list[str] = []
    expected: set[Path] = set()
    articles = list(await session.scalars(select(Article)))
    for article in articles:
        files = list(
            await session.scalars(select(ArticleFile).where(ArticleFile.article_id == article.id))
        )
        for af in files:
            if not af.original_filename:
                continue
            path = downloads / (article.folder_name or "") / af.original_filename
            expected.add(path.resolve())
            actual = _sha256_file(path)
            if actual is None:
                missing.append(str(path.relative_to(task_root)))
            elif actual != af.sha256:
                mismatched.append(str(path.relative_to(task_root)))
    extra = _extra_files(downloads, expected, task_root)
    return VerifyReport(
        ok=not missing and not mismatched and not extra,
        missing=missing,
        mismatched=mismatched,
        extra=extra,
    )


async def verify_dataset(dataset_root: Path) -> VerifyReport:
    """Re-hash the dataset's manifest_files.csv entries; report missing/mismatched/extra."""
    manifest = dataset_root / "manifest_files.csv"
    missing: list[str] = []
    mismatched: list[str] = []
    expected: set[Path] = set()
    if manifest.is_file():
        with manifest.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rel = row.get("relative_path", "")
                sha256 = row.get("sha256", "")
                if not rel:
                    continue
                path = dataset_root / rel
                expected.add(path.resolve())
                actual = _sha256_file(path)
                if actual is None:
                    missing.append(rel)
                elif actual != sha256:
                    mismatched.append(rel)
    extra: list[str] = []
    for path in dataset_root.rglob("*"):
        if path.is_file() and path.resolve() not in expected:
            if path.name in _SKIP_NAMES or path.suffix == ".db":
                continue
            extra.append(str(path.relative_to(dataset_root)))
    return VerifyReport(
        ok=not missing and not mismatched and not extra,
        missing=missing,
        mismatched=mismatched,
        extra=extra,
    )
