# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Manual-review queue backend service (spec §7 / MANUAL_QUEUE_HANDOFF.md)."""

from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile
from catfinder.enums import DownloadStatus, FileRole
from catfinder.retrieval import review_handoff
from catfinder.retrieval.review_handoff import QueueRecord
from catfinder.retrieval.url_safety import (
    UnsafeUrlError,
    resolve_and_validate,
    safe_stream,
    validate_url,
)
from catfinder.retrieval.validate import validate_pdf
from catfinder.storage.paths import article_folder
from catfinder.storage.slug import first_author_surname, folder_name
from catfinder.storage.writer import MAIN_MAX_BYTES, ByteCeilingError, register_blob, write_bounded

_DOI_RE = re.compile(r"10\.\d{4,9}[/_][^\s\"'\.]+")


@dataclass(frozen=True)
class QueueGroup:
    group_key: str
    reason_code: str | None
    publisher: str | None
    items: list[QueueRecord] = field(default_factory=list)


@dataclass(frozen=True)
class ImportResult:
    ok: bool
    fail_reason: str | None
    sha256: str | None
    bytes: int
    article_file_id: int | None


@dataclass(frozen=True)
class MatchDecision:
    article_id: int | None
    confidence: float
    evidence: str
    requires_confirmation: bool


def _publisher(record: QueueRecord) -> str | None:
    for attempt in record.attempts:
        adapter = attempt.get("adapter_id") or attempt.get("source")
        if adapter:
            return str(adapter)
    return None


async def grouped_queue(session: AsyncSession, *, limit: int = 100) -> list[QueueGroup]:
    """Group queue-ready records by reason and publisher/provider."""
    records = await review_handoff.queue_ready_records(session, limit=limit)
    grouped: dict[tuple[str, str | None, str | None], list[QueueRecord]] = {}
    for record in records:
        publisher = _publisher(record)
        key = (record.queue_group, record.reason_code, publisher)
        grouped.setdefault(key, []).append(record)
    return [
        QueueGroup(group_key=key[0], reason_code=key[1], publisher=key[2], items=items)
        for key, items in sorted(grouped.items())
    ]


def _extract_doi(text: str) -> str | None:
    match = _DOI_RE.search(text)
    if not match:
        return None
    return match.group(0).replace("_", "/").rstrip(".,);")


def _row_id(row: dict[str, object]) -> int | None:
    value = row.get("id")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def match_dropped_file(
    filename: str,
    pdf_metadata: dict[str, object],
    candidate_rows: list[dict[str, object]],
) -> MatchDecision:
    """Match a dropped file by PDF-metadata DOI, then filename DOI; conflict → confirm."""
    meta_doi = pdf_metadata.get("doi")
    if isinstance(meta_doi, str) and meta_doi:
        matches = [r for r in candidate_rows if r.get("doi") == meta_doi]
        if len(matches) == 1:
            match_id = _row_id(matches[0])
            if match_id is not None:
                return MatchDecision(match_id, 1.0, "pdf_metadata_doi", False)
        if len(matches) >= 1:
            return MatchDecision(None, 0.0, "", True)
    filename_doi = _extract_doi(filename)
    if filename_doi:
        matches = [r for r in candidate_rows if r.get("doi") == filename_doi]
        if len(matches) == 1:
            match_id = _row_id(matches[0])
            if match_id is not None:
                return MatchDecision(match_id, 0.8, "filename_doi", False)
        if len(matches) >= 1:
            return MatchDecision(None, 0.0, "", True)
    return MatchDecision(None, 0.0, "", True)


def _neutralize(text: str) -> str:
    return "".join(ch for ch in text if ch >= " " and ch != "\x7f")


async def write_queue_export(session: AsyncSession, target: Path) -> None:
    """Write ``exports/manual_queue.txt``; neutralise control chars; no signed URLs/secrets."""
    groups = await grouped_queue(session)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for group in groups:
        header = (
            f"[{group.group_key}] reason={group.reason_code or ''} "
            f"publisher={group.publisher or ''}"
        )
        lines.append(header)
        for item in group.items:
            lines.append(
                f"  article={item.article_id} doi={_neutralize(item.doi or '')} "
                f"routes={len(item.attempts)}"
            )
            for attempt in item.attempts:
                route = _neutralize(str(attempt.get("route_id") or attempt.get("adapter_id") or ""))
                outcome = _neutralize(str(attempt.get("outcome") or ""))
                lines.append(f"    - {route}: {outcome}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _resolve_folder(article: Article, task_root: Path) -> Path:
    if article.folder_path:
        return Path(article.folder_path)
    name = folder_name(
        year=article.year,
        first_author_surname=first_author_surname(article.authors),
        title=article.title,
        doi=article.doi,
        existing=set(),
    )
    article.folder_name = name
    folder = article_folder(task_root, name)
    article.folder_path = str(folder)
    return folder


def _register_main(
    article: Article, sha256: str, size: int, url: str | None, source: str
) -> ArticleFile:
    return ArticleFile(
        article_id=article.id,
        sha256=sha256,
        role=FileRole.MAIN.value,
        ordinal=0,
        source=source,
        source_url=url,
        final_url=url,
        original_filename="article.pdf",
        format="pdf",
        size_bytes=size,
        status="downloaded",
        validation_result="valid",
    )


async def import_from_url(
    session: AsyncSession,
    article_id: int,
    url: str,
    *,
    client: httpx.AsyncClient,
    task_root: Path,
) -> ImportResult:
    """Import a main PDF from a pasted URL using the same SSRF/validate/hash path as automatic."""
    article = await session.get(Article, article_id)
    if article is None:
        return ImportResult(False, "not_found", None, 0, None)
    try:
        validate_url(url)
        await resolve_and_validate(url)
    except UnsafeUrlError:
        return ImportResult(False, "unsafe_url", None, 0, None)
    folder = _resolve_folder(article, task_root)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "article.pdf"
    try:
        async with safe_stream(client, "GET", url, resolve=resolve_and_validate) as response:
            if response.status_code != 200:
                return ImportResult(False, f"http_{response.status_code}", None, 0, None)
            sha256, size = await write_bounded(
                response.aiter_bytes(), target, max_bytes=MAIN_MAX_BYTES
            )
    except UnsafeUrlError:
        target.unlink(missing_ok=True)
        return ImportResult(False, "unsafe_url", None, 0, None)
    except ByteCeilingError:
        target.unlink(missing_ok=True)
        return ImportResult(False, "too_large", None, 0, None)
    result = validate_pdf(target.read_bytes())
    if not result.ok:
        target.unlink(missing_ok=True)
        return ImportResult(False, result.fail_reason, None, 0, None)
    await register_blob(session, sha256, size_bytes=size, fmt="pdf")
    af = _register_main(article, sha256, size, url, "manual_queue")
    session.add(af)
    await session.flush()
    article.download_status = DownloadStatus.DOWNLOADED.value
    article.pdf_url_used = url
    article.fail_reason = None
    return ImportResult(True, None, sha256, size, af.id)


async def import_from_file(
    session: AsyncSession, article_id: int, path: Path, *, task_root: Path
) -> ImportResult:
    """Import a main PDF from a dropped local file (same validate/hash/register path)."""
    article = await session.get(Article, article_id)
    if article is None:
        return ImportResult(False, "not_found", None, 0, None)
    data = path.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    size = len(data)
    result = validate_pdf(data)
    if not result.ok:
        return ImportResult(False, result.fail_reason, None, size, None)
    folder = _resolve_folder(article, task_root)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "article.pdf"
    shutil.copy2(path, target)
    await register_blob(session, sha256, size_bytes=size, fmt="pdf")
    af = _register_main(article, sha256, size, None, "manual_queue")
    session.add(af)
    await session.flush()
    article.download_status = DownloadStatus.DOWNLOADED.value
    article.fail_reason = None
    return ImportResult(True, None, sha256, size, af.id)
