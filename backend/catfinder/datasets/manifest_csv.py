# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Atomic RFC-4180 manifest CSVs with formula-prefix neutralisation (spec §10)."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile, File, Task
from catfinder.enums import FileRole

MANIFEST_CSV_COLUMNS: tuple[str, ...] = (
    "paper_id",
    "doi",
    "doi_display",
    "doi_source",
    "title",
    "year",
    "publication_date",
    "date_precision",
    "journal",
    "issn",
    "publisher",
    "license",
    "oa_status",
    "version_type",
    "source_found",
    "retrieval_source",
    "score",
    "scoring_version",
    "t_age",
    "t_metric",
    "t_cite",
    "data_missing",
    "download_status",
    "si_status",
    "review_status",
    "si_count",
    "main_file",
    "main_sha256",
    "main_bytes",
    "si_files",
    "task_name",
    "run_id",
    "added_at",
    "updated_at",
    "archive_version",
)

MANIFEST_FILES_COLUMNS: tuple[str, ...] = (
    "paper_id",
    "role",
    "ordinal",
    "filename",
    "relative_path",
    "sha256",
    "bytes",
    "format",
    "mime",
    "source",
    "source_url",
    "final_url",
    "original_filename",
    "downloaded_at",
    "validation_result",
    "version_type",
    "adapter_id",
    "route_id",
    "license_raw",
)

_NEUTRALIZE_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def neutralize(value: object) -> str:
    """Neutralise spreadsheet/formula prefixes and control chars in a field."""
    text = "" if value is None else str(value)
    if text.startswith(_NEUTRALIZE_PREFIXES):
        return "'" + text
    return text


def csv_quote(value: object) -> str:
    """Return a single RFC-4180 quoted field."""
    return '"' + neutralize(value).replace('"', '""') + '"'


def _write_csv(target: Path, columns: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_ALL, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([neutralize(row.get(column)) for column in columns])
    os.replace(tmp, target)


async def write_manifest_csv(task_root: Path, rows: list[dict[str, object]]) -> None:
    """Write ``manifest.csv`` atomically from collected rows."""
    _write_csv(task_root / "manifest.csv", MANIFEST_CSV_COLUMNS, rows)


async def write_manifest_files_csv(task_root: Path, rows: list[dict[str, object]]) -> None:
    """Write ``manifest_files.csv`` atomically from collected file rows."""
    _write_csv(task_root / "manifest_files.csv", MANIFEST_FILES_COLUMNS, rows)


async def _files_for(session: AsyncSession, article_id: int) -> list[ArticleFile]:
    result = await session.scalars(
        select(ArticleFile)
        .where(ArticleFile.article_id == article_id)
        .order_by(ArticleFile.role, ArticleFile.ordinal)
    )
    return list(result)


async def collect_manifest_rows(
    session: AsyncSession,
    *,
    article_ids: list[int],
    run_id: int | None = None,
    archive_version: str = "1",
) -> list[dict[str, object]]:
    """Collect manifest.csv rows from exactly the selected articles + their files."""
    articles = list(
        await session.scalars(
            select(Article).where(Article.id.in_(article_ids)).order_by(Article.id)
        )
    )
    rows: list[dict[str, object]] = []
    for article in articles:
        task = await session.get(Task, article.task_id)
        files = await _files_for(session, article.id)
        main = next((f for f in files if f.role == FileRole.MAIN.value), None)
        si_files = [f for f in files if f.role == FileRole.SI.value]
        rows.append(
            {
                "paper_id": article.id,
                "doi": article.doi,
                "doi_display": article.doi_display,
                "doi_source": article.doi_source,
                "title": article.title,
                "year": article.year,
                "publication_date": article.publication_date,
                "date_precision": article.date_precision,
                "journal": article.journal,
                "issn": article.journal_issn,
                "publisher": article.publisher,
                "license": article.license,
                "oa_status": article.oa_status,
                "version_type": article.version_type,
                "source_found": article.source_found,
                "retrieval_source": article.retrieval_source,
                "score": article.score,
                "scoring_version": article.scoring_version,
                "t_age": article.t_age,
                "t_metric": article.t_metric,
                "t_cite": article.t_cite,
                "data_missing": article.data_missing,
                "download_status": article.download_status,
                "si_status": article.si_status,
                "review_status": article.review_status,
                "si_count": len(si_files),
                "main_file": main.original_filename if main else "",
                "main_sha256": main.sha256 if main else "",
                "main_bytes": main.size_bytes if main else "",
                "si_files": json.dumps([f.original_filename for f in si_files]),
                "task_name": task.name if task else "",
                "run_id": run_id or "",
                "added_at": article.discovered_at,
                "updated_at": article.updated_at,
                "archive_version": archive_version,
            }
        )
    return rows


async def collect_file_rows(
    session: AsyncSession, article_ids: list[int]
) -> list[dict[str, object]]:
    """Collect manifest_files.csv rows from exactly the selected articles' files."""
    articles = list(
        await session.scalars(
            select(Article).where(Article.id.in_(article_ids)).order_by(Article.id)
        )
    )
    rows: list[dict[str, object]] = []
    for article in articles:
        files = await _files_for(session, article.id)
        for af in files:
            blob = await session.get(File, af.sha256)
            rows.append(
                {
                    "paper_id": article.id,
                    "role": af.role,
                    "ordinal": af.ordinal,
                    "filename": af.original_filename,
                    "relative_path": f"{article.folder_name or ''}/{af.original_filename}",
                    "sha256": af.sha256,
                    "bytes": af.size_bytes,
                    "format": af.format,
                    "mime": blob.mime if blob else "",
                    "source": af.source,
                    "source_url": af.source_url,
                    "final_url": af.final_url,
                    "original_filename": af.original_filename,
                    "downloaded_at": af.downloaded_at,
                    "validation_result": af.validation_result,
                    "version_type": af.version_type,
                    "adapter_id": af.adapter_id,
                    "route_id": af.route_id,
                    "license_raw": af.license_raw,
                }
            )
    return rows
