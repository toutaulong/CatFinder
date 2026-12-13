# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Regression tests for the per-(source, group) scan stop/resume boundary (§5)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catfinder.config import Config, TaskConfig, UserConfig
from catfinder.core.pipeline import Pipeline
from catfinder.core.runs import RunManager
from catfinder.db.ddl import migrate
from catfinder.db.models import SearchProgress, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.discovery.queries import KeywordGroup, SourceRecord, keyword_group_hash
from catfinder.discovery.watermark import save_progress


class _FakeAdapter:
    """Yields pre-baked records newest-first, like the date-sorted sources."""

    def __init__(self, records: list[SourceRecord]) -> None:
        self._records = records

    async def search(self, group: KeywordGroup):  # noqa: ANN202
        for record in self._records:
            yield record


def _record(doi: str, date: str) -> SourceRecord:
    return SourceRecord(
        source="openalex",
        source_id=doi,
        doi=doi,
        publication_date=date,
        date_precision="day",
    )


@pytest.fixture
async def session_factory(tmp_path: Path) -> async_sessionmaker[AsyncSession]:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'progress.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    yield factory
    await engine.dispose()


@pytest.fixture
async def task_id(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.commit()
        await session.refresh(task)
        return task.id


def _pipeline(session_factory: async_sessionmaker[AsyncSession], task_id: int) -> Pipeline:
    return Pipeline(
        task_id=task_id,
        cfg=Config(user=UserConfig(contact_email="a@example.com"), task=TaskConfig()),
        session_factory=session_factory,
        runs=RunManager(session_factory),
    )


async def test_fresh_scan_is_not_truncated_by_lookback(
    session_factory: async_sessionmaker[AsyncSession], task_id: int
) -> None:
    # Nine records spanning many months; a fresh scan (no prior watermark) must
    # return every one of them rather than stopping 14 days past the newest.
    dates = [f"2026-0{i}-01" for i in reversed(range(1, 10))]  # 09-01 .. 01-01
    records = [_record(f"10.0/{i}", dates[i - 1]) for i in range(1, 10)]
    group = KeywordGroup(operator="and", field="title_abstract", terms=["x"])
    result = await _pipeline(session_factory, task_id)._discover_group(
        "openalex", _FakeAdapter(records), group, 0, set()
    )
    assert len(result) == len(records)


async def test_resume_scan_stops_at_prior_watermark(
    session_factory: async_sessionmaker[AsyncSession], task_id: int
) -> None:
    group = KeywordGroup(operator="and", field="title_abstract", terms=["x"])
    async with session_factory() as session:
        await save_progress(
            session,
            SearchProgress(
                task_id=task_id,
                source="openalex",
                keyword_group_hash=keyword_group_hash(group),
                counter=0,
                watermark="2026-09-01",
            ),
        )

    dates = [
        "2026-09-10",
        "2026-09-05",
        "2026-08-20",
        "2026-08-15",
        "2026-08-01",
        "2026-07-01",
    ]
    records = [_record(f"10.0/{i}", date) for i, date in enumerate(dates)]
    result = await _pipeline(session_factory, task_id)._discover_group(
        "openalex", _FakeAdapter(records), group, 0, set()
    )
    # Prior watermark 2026-09-01 minus the 14-day lookback = 2026-08-18; the scan
    # stops at the first record older than that (2026-08-15) and never reaches
    # the two far-older records.
    assert [r.doi for r in result] == ["10.0/0", "10.0/1", "10.0/2", "10.0/3"]


async def test_same_keywords_across_tasks_each_scan_fully(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # Two tasks sharing the same keyword group must not share the watermark:
    # each new task performs a full scan (regression for the global-key bug).
    async with session_factory() as session:
        task_a = Task(name="a")
        task_b = Task(name="b")
        session.add_all([task_a, task_b])
        await session.commit()
        await session.refresh(task_a)
        await session.refresh(task_b)
        id_a, id_b = task_a.id, task_b.id

    dates = [f"2026-0{i}-01" for i in reversed(range(1, 10))]
    records = [_record(f"10.0/{i}", dates[i - 1]) for i in range(1, 10)]
    group = KeywordGroup(operator="and", field="title_abstract", terms=["x"])

    result_a = await _pipeline(session_factory, id_a)._discover_group(
        "openalex", _FakeAdapter(records), group, 0, set()
    )
    result_b = await _pipeline(session_factory, id_b)._discover_group(
        "openalex", _FakeAdapter(records), group, 0, set()
    )
    assert len(result_a) == len(records)
    assert len(result_b) == len(records)
