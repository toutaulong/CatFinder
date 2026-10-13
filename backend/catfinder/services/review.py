# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Review orchestration: resolve/skip, manual attach, and two-step dropped-file matching."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile, ReviewAction
from catfinder.enums import DownloadStatus, FileRole, ReviewStatus, SiStatus
from catfinder.errors import ConflictError, NotFoundError, ValidationError
from catfinder.retrieval import manual_queue, review_handoff
from catfinder.retrieval.review_handoff import QUEUE_IDENTITY
from catfinder.retrieval.validate import validate_pdf
from catfinder.storage.paths import article_folder
from catfinder.storage.slug import first_author_surname, folder_name
from catfinder.storage.writer import (
    MAIN_MAX_BYTES,
    SI_MAX_BYTES,
    next_si_ordinal,
    register_blob,
)

_MAIN_RESOLUTIONS = frozenset({"attached_file", "acknowledged_unavailable"})
_IDENTITY_RESOLUTIONS = frozenset({"confirmed_identity"})
_SI_FORMATS = frozenset({"pdf", "docx", "xlsx", "csv", "txt", "zip", "cif"})
_DOI_RE = re.compile(r"10\.\d{4,9}[/_][^\s\"'\.]+")


@dataclass(frozen=True)
class AttachResult:
    ok: bool
    fail_reason: str | None = None
    file_id: int | None = None
    file_name: str | None = None
    role: str | None = None


async def _get_article(session: AsyncSession, article_id: int) -> Article:
    article = await session.get(Article, article_id)
    if article is None:
        raise NotFoundError(f"article {article_id}")
    return article


async def resolve(
    session: AsyncSession, article_id: int, *, resolution: str, reason: str | None
) -> ReviewAction:
    """Resolve a queue item; the resolution type is validated against the review group."""
    article = await _get_article(session, article_id)
    if article.review_status != ReviewStatus.NEEDS_MANUAL.value:
        raise ConflictError("article is not awaiting review")
    group = review_handoff._classify_group(article)
    valid = _IDENTITY_RESOLUTIONS if group == QUEUE_IDENTITY else _MAIN_RESOLUTIONS
    if resolution not in valid:
        raise ValidationError(f"resolution {resolution!r} is not valid for group {group!r}")
    article.review_status = ReviewStatus.RESOLVED.value
    row = ReviewAction(
        article_id=article.id, action="resolve", reason=f"{resolution}:{reason or ''}"
    )
    session.add(row)
    await session.flush()
    return row


async def skip(session: AsyncSession, article_id: int, *, reason: str | None) -> ReviewAction:
    """Skip a queue item; history is recorded and file/retrieval state left unchanged."""
    article = await _get_article(session, article_id)
    if article.review_status != ReviewStatus.NEEDS_MANUAL.value:
        raise ConflictError("article is not awaiting review")
    article.review_status = ReviewStatus.SKIPPED.value
    row = ReviewAction(article_id=article.id, action="skip", reason=reason or "")
    session.add(row)
    await session.flush()
    return row


def _ensure_folder(article: Article, task_root: Path) -> Path:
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


async def _attach_main_file(
    session: AsyncSession, article: Article, data: bytes, task_root: Path
) -> AttachResult:
    if len(data) > MAIN_MAX_BYTES:
        return AttachResult(False, "too_large")
    result = validate_pdf(data)
    if not result.ok:
        return AttachResult(False, result.fail_reason)
    sha256 = hashlib.sha256(data).hexdigest()
    folder = _ensure_folder(article, task_root)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "article.pdf"
    target.write_bytes(data)
    await register_blob(session, sha256, size_bytes=len(data), fmt="pdf")
    af = ArticleFile(
        article_id=article.id,
        sha256=sha256,
        role=FileRole.MAIN.value,
        ordinal=0,
        source="manual_queue",
        original_filename="article.pdf",
        format="pdf",
        size_bytes=len(data),
        status="downloaded",
        validation_result="valid",
    )
    session.add(af)
    await session.flush()
    article.download_status = DownloadStatus.DOWNLOADED.value
    article.fail_reason = None
    return AttachResult(True, None, af.id, "article.pdf", FileRole.MAIN.value)


async def _attach_main_url(
    session: AsyncSession,
    article: Article,
    url: str,
    client: httpx.AsyncClient,
    task_root: Path,
) -> AttachResult:
    return _to_attach_result(
        await manual_queue.import_from_url(
            session, article.id, url, client=client, task_root=task_root
        )
    )


async def _attach_si_file(
    session: AsyncSession, article: Article, data: bytes, file_name: str, task_root: Path
) -> AttachResult:
    safe_name = Path(file_name).name
    ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    if ext not in _SI_FORMATS:
        return AttachResult(False, "media_type_unsupported")
    if len(data) > SI_MAX_BYTES:
        return AttachResult(False, "too_large")
    sha256 = hashlib.sha256(data).hexdigest()
    folder = _ensure_folder(article, task_root)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / safe_name).write_bytes(data)
    await register_blob(session, sha256, size_bytes=len(data), fmt=ext)
    existing = list(
        await session.scalars(
            select(ArticleFile.ordinal).where(
                ArticleFile.article_id == article.id, ArticleFile.role == FileRole.SI.value
            )
        )
    )
    ordinal = next_si_ordinal([int(o) for o in existing])
    af = ArticleFile(
        article_id=article.id,
        sha256=sha256,
        role=FileRole.SI.value,
        ordinal=ordinal,
        source="manual_queue",
        original_filename=safe_name,
        format=ext,
        size_bytes=len(data),
        status="downloaded",
        validation_result="valid",
    )
    session.add(af)
    await session.flush()
    article.si_status = SiStatus.FOUND.value
    return AttachResult(True, None, af.id, safe_name, FileRole.SI.value)


def _to_attach_result(result: manual_queue.ImportResult) -> AttachResult:
    if not result.ok:
        return AttachResult(False, result.fail_reason)
    return AttachResult(True, None, result.article_file_id, None, FileRole.MAIN.value)


async def attach(
    session: AsyncSession,
    article_id: int,
    *,
    role: str,
    file_name: str | None = None,
    data: bytes | None = None,
    source_url: str | None = None,
    client: httpx.AsyncClient | None = None,
    task_root: Path | None = None,
) -> AttachResult:
    """Attach exactly one uploaded file or pasted URL for the given role."""
    article = await _get_article(session, article_id)
    if (data is None) == (source_url is None):
        raise ValidationError("provide exactly one of file or source_url")
    if task_root is None:
        raise ValidationError("task root is required")
    if role == FileRole.MAIN.value:
        if data is not None and file_name is not None:
            return await _attach_main_file(session, article, data, task_root)
        if source_url is not None and client is not None:
            return await _attach_main_url(session, article, source_url, client, task_root)
        raise ValidationError("main attach requires file bytes or a URL with a client")
    if role == FileRole.SI.value:
        if data is not None and file_name is not None:
            return await _attach_si_file(session, article, data, file_name, task_root)
        raise ValidationError("SI attach requires an uploaded file")
    raise ValidationError(f"unknown role {role!r}")


def _filename_doi(filename: str) -> str | None:
    match = _DOI_RE.search(filename)
    if not match:
        return None
    return match.group(0).replace("_", "/").rstrip(".,);")


async def match_file(
    session: AsyncSession, task_id: int, file_name: str
) -> tuple[bool, list[dict[str, object]]]:
    """Two-step match: return unambiguous single match, else the ambiguous candidates."""
    doi = _filename_doi(file_name)
    if doi is None:
        return False, []
    query = select(Article).where(Article.task_id == task_id, Article.doi == doi)
    articles = list(await session.scalars(query))
    candidates: list[dict[str, object]] = []
    for a in articles:
        entry: dict[str, object] = {
            "article_id": a.id,
            "doi": a.doi,
            "title": a.title,
            "similarity": 1.0 if a.doi == doi else None,
        }
        candidates.append(entry)
    matched = len(candidates) == 1
    return matched, candidates
