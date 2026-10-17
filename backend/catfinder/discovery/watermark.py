# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Stop/resume rules and ``search_progress`` persistence (spec §5)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import SearchProgress

KNOWN_DOI_STREAK_LIMIT = 25
WATERMARK_LOOKBACK_DAYS = 14


def can_advance_watermark(value: str, precision: str) -> bool:
    """Return whether a record's publication date may advance the watermark (§5)."""
    return precision != "year"


def _parse_date(value: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def should_stop(
    known_streak: int, watermark: str | None, newest: str | None, precision: str
) -> tuple[bool, str | None]:
    """Return (stop, reason) for the per-(source, keyword-group) scan."""
    if known_streak >= KNOWN_DOI_STREAK_LIMIT:
        return True, "known_doi_streak"
    if watermark is not None and newest is not None and precision != "year":
        watermark_date = _parse_date(watermark)
        newest_date = _parse_date(newest)
        if watermark_date is not None and newest_date is not None:
            cutoff = watermark_date - timedelta(days=WATERMARK_LOOKBACK_DAYS)
            if newest_date < cutoff:
                return True, "past_watermark_lookback"
    return False, None


async def load_progress(
    session: AsyncSession, task_id: int, source: str, group_hash: str
) -> SearchProgress | None:
    """Load the persisted stop/resume row for a task, source and keyword group."""
    result: SearchProgress | None = await session.scalar(
        select(SearchProgress).where(
            SearchProgress.task_id == task_id,
            SearchProgress.source == source,
            SearchProgress.keyword_group_hash == group_hash,
        )
    )
    return result


async def save_progress(session: AsyncSession, row: SearchProgress) -> None:
    """Upsert the stop/resume row, preserving the ``(task_id, source, keyword_group_hash)`` key."""
    existing = await session.scalar(
        select(SearchProgress).where(
            SearchProgress.task_id == row.task_id,
            SearchProgress.source == row.source,
            SearchProgress.keyword_group_hash == row.keyword_group_hash,
        )
    )
    if existing is not None:
        existing.newest_seen = row.newest_seen
        existing.oldest_seen = row.oldest_seen
        existing.watermark = row.watermark
        existing.counter = row.counter
        existing.stop_reason = row.stop_reason
    else:
        session.add(row)
    await session.commit()
