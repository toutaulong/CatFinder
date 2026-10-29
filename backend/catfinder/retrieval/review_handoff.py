# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Queue-ready manual-review handoff (Iteration 4 half of the §7/§8 boundary)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, FetchAttempt, FetchCandidate, ReviewAction
from catfinder.enums import DownloadStatus, FailReason, ReviewStatus, SiStatus

QUEUE_MAIN = "main file unavailable"
QUEUE_SI = "supplementary material unavailable"
QUEUE_IDENTITY = "identity needs review"

_IDENTITY_REASON = "doi_recovery_ambiguous"


@dataclass
class QueueRecord:
    """A queue-ready manual-review item with complete route evidence."""

    article_id: int
    doi: str | None
    title: str | None
    queue_group: str
    reason_code: str | None
    next_action: str
    candidates: list[dict[str, object]] = field(default_factory=list)
    attempts: list[dict[str, object]] = field(default_factory=list)


async def enqueue(session: AsyncSession, article: Article, *, next_action: str) -> ReviewAction:
    """Mark an article ``needs_manual`` and log a safe next-action decision."""
    article.review_status = ReviewStatus.NEEDS_MANUAL.value
    row = ReviewAction(
        article_id=article.id,
        action=ReviewStatus.NEEDS_MANUAL.value,
        reason=next_action,
    )
    session.add(row)
    return row


async def mark_main_exhausted(session: AsyncSession, article: Article) -> ReviewAction:
    """Terminal case 1: all eligible main routes exhausted."""
    article.download_status = DownloadStatus.FAILED.value
    article.fail_reason = FailReason.ALL_ELIGIBLE_MAIN_ROUTES_EXHAUSTED.value
    return await enqueue(
        session,
        article,
        next_action="No automated main-PDF route remains. Review manually or import a PDF.",
    )


async def mark_bot_blocked(
    session: AsyncSession, article: Article, fail_reason: str | None = None
) -> ReviewAction:
    """Terminal case 5: no automated download route (bot-protected or gated)."""
    article.download_status = DownloadStatus.BLOCKED.value
    article.fail_reason = fail_reason or FailReason.CHALLENGE_PAGE.value
    return await enqueue(
        session,
        article,
        next_action=(
            "No automated download route (bot-protected or entitlement-gated). "
            "Retrieve the PDF manually."
        ),
    )


async def mark_si_unresolved(session: AsyncSession, article: Article) -> ReviewAction:
    """Terminal case 2: main succeeded but advertised SI could not be fetched."""
    article.si_status = SiStatus.UNAVAILABLE.value
    return await enqueue(
        session,
        article,
        next_action=(
            "Main PDF retrieved but advertised supplementary material was not "
            "retrievable automatically."
        ),
    )


async def mark_si_only(session: AsyncSession, article: Article) -> ReviewAction:
    """Terminal case 3: SI-only success, main PDF missing (``_incomplete``)."""
    article.download_status = DownloadStatus.FAILED.value
    article.si_status = SiStatus.FOUND.value
    article.fail_reason = article.fail_reason or FailReason.NO_OA.value
    _write_incomplete_marker(article)
    return await enqueue(
        session,
        article,
        next_action="Only supplementary material was retrievable; main PDF is missing.",
    )


async def mark_identity_ambiguous(session: AsyncSession, article: Article) -> ReviewAction:
    """Terminal case 4: DOI identity ambiguous; retrieval must not start."""
    article.download_status = DownloadStatus.PENDING.value
    return await enqueue(
        session,
        article,
        next_action=(
            "DOI identity is ambiguous (zero or multiple qualifying DOIs); "
            "confirm identity before retrieval."
        ),
    )


def _write_incomplete_marker(article: Article) -> None:
    if article.folder_path:
        Path(article.folder_path, "_incomplete").touch()


def _classify_group(article: Article) -> str:
    if article.download_status == DownloadStatus.PENDING.value:
        return QUEUE_IDENTITY
    if (
        article.download_status == DownloadStatus.DOWNLOADED.value
        and article.si_status == SiStatus.UNAVAILABLE.value
    ):
        return QUEUE_SI
    return QUEUE_MAIN


def _reason_code(article: Article, group: str) -> str | None:
    if group == QUEUE_IDENTITY:
        return _IDENTITY_REASON
    return article.fail_reason


async def queue_ready_records(session: AsyncSession, *, limit: int = 100) -> list[QueueRecord]:
    """Return queue-ready articles, distinguishing main / SI / identity review."""
    result = await session.scalars(
        select(Article)
        .where(Article.review_status == ReviewStatus.NEEDS_MANUAL.value)
        .order_by(Article.id)
        .limit(limit)
    )
    records: list[QueueRecord] = []
    for article in list(result):
        group = _classify_group(article)
        action = await session.scalar(
            select(ReviewAction)
            .where(
                ReviewAction.article_id == article.id,
                ReviewAction.action == ReviewStatus.NEEDS_MANUAL.value,
            )
            .order_by(ReviewAction.id.desc())
        )
        candidates = await session.scalars(
            select(FetchCandidate).where(FetchCandidate.article_id == article.id)
        )
        attempts = await session.scalars(
            select(FetchAttempt).where(FetchAttempt.article_id == article.id)
        )
        records.append(
            QueueRecord(
                article_id=article.id,
                doi=article.doi,
                title=article.title,
                queue_group=group,
                reason_code=_reason_code(article, group),
                next_action=(action.reason or "") if action is not None else "",
                candidates=[_candidate_row(c) for c in candidates],
                attempts=[_attempt_row(a) for a in attempts],
            )
        )
    return records


def _candidate_row(candidate: FetchCandidate) -> dict[str, object]:
    return {
        "source": candidate.source,
        "adapter_id": candidate.adapter_id,
        "route_id": candidate.route_id,
        "url": candidate.url,
        "declared_blocked": candidate.declared_blocked,
        "block_reason_code": candidate.block_reason_code,
    }


def _attempt_row(attempt: FetchAttempt) -> dict[str, object]:
    return {
        "source": attempt.source,
        "adapter_id": attempt.adapter_id,
        "route_id": attempt.route_id,
        "url_tried": attempt.url_tried,
        "outcome": attempt.outcome,
        "http_status": attempt.http_status,
        "block_reason_code": attempt.block_reason_code,
    }
