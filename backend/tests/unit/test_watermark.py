# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for stop/resume rules and ``search_progress`` persistence (spec §5)."""

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catfinder.db.ddl import migrate
from catfinder.db.models import SearchProgress, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.discovery.watermark import (
    KNOWN_DOI_STREAK_LIMIT,
    can_advance_watermark,
    load_progress,
    save_progress,
    should_stop,
)


@pytest.fixture
async def session_factory(tmp_path: Path) -> async_sessionmaker[AsyncSession]:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'progress.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    yield factory
    await engine.dispose()


def test_can_advance_watermark() -> None:
    assert can_advance_watermark("2020-01-01", "day") is True
    assert can_advance_watermark("2020-06", "month") is True
    assert can_advance_watermark("2020", "year") is False


def test_should_stop_known_streak() -> None:
    assert should_stop(KNOWN_DOI_STREAK_LIMIT, None, None, "day") == (
        True,
        "known_doi_streak",
    )
    assert should_stop(KNOWN_DOI_STREAK_LIMIT - 1, None, None, "day") == (False, None)


def test_should_stop_watermark_lookback() -> None:
    assert should_stop(0, "2026-09-20", "2026-09-01", "day") == (
        True,
        "past_watermark_lookback",
    )
    assert should_stop(0, "2026-09-20", "2026-09-10", "day") == (False, None)


def test_should_stop_year_precision_skips_lookback() -> None:
    assert should_stop(0, "2026-09-20", "2010", "year") == (False, None)


async def test_load_save_progress_roundtrip(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        task_id = task.id
        await save_progress(
            session,
            SearchProgress(
                task_id=task_id,
                source="openalex",
                keyword_group_hash="h1",
                counter=3,
                stop_reason="known_doi_streak",
                watermark="2026-09-20",
            ),
        )

    async with session_factory() as session:
        row = await load_progress(session, task_id, "openalex", "h1")
        assert row is not None
        assert row.counter == 3
        assert row.stop_reason == "known_doi_streak"
        assert row.watermark == "2026-09-20"

    # Upsert the same (task, source, keyword_group_hash) key.
    async with session_factory() as session:
        await save_progress(
            session,
            SearchProgress(
                task_id=task_id,
                source="openalex",
                keyword_group_hash="h1",
                counter=7,
                stop_reason=None,
                watermark="2026-09-21",
            ),
        )

    async with session_factory() as session:
        row = await load_progress(session, task_id, "openalex", "h1")
        assert row is not None
        assert row.counter == 7
        assert row.watermark == "2026-09-21"
        assert row.stop_reason is None
