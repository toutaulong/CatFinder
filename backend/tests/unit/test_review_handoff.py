# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the queue-ready manual-review handoff (spec §7/§8 boundary)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.ddl import migrate
from catfinder.db.models import Article, FetchAttempt, FetchCandidate, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.enums import DownloadStatus, ReviewStatus, SiStatus
from catfinder.retrieval.review_handoff import (
    QUEUE_IDENTITY,
    QUEUE_MAIN,
    QUEUE_SI,
    mark_identity_ambiguous,
    mark_main_exhausted,
    mark_si_only,
    mark_si_unresolved,
    queue_ready_records,
)


@pytest.fixture
async def session_factory(tmp_path: Path):
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    yield factory
    await engine.dispose()


async def _article(session: AsyncSession, doi: str, *, folder: str | None = None) -> Article:
    task = Task(
        name=f"task-{doi}",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    session.add(task)
    await session.flush()
    article = Article(task_id=task.id, doi=doi, title=f"title {doi}", folder_path=folder)
    session.add(article)
    await session.flush()
    return article


async def test_main_exhausted(session_factory) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/main")
        await mark_main_exhausted(session, article)
        await session.commit()
        assert article.download_status == DownloadStatus.FAILED.value
        assert article.review_status == ReviewStatus.NEEDS_MANUAL.value
        assert article.fail_reason == "all_eligible_main_routes_exhausted"


async def test_si_unresolved_keeps_fail_reason_null(session_factory) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/si")
        article.download_status = DownloadStatus.DOWNLOADED.value
        await mark_si_unresolved(session, article)
        await session.commit()
        assert article.si_status == SiStatus.UNAVAILABLE.value
        assert article.fail_reason is None


async def test_si_only_writes_incomplete_marker(session_factory, tmp_path: Path) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/sionly", folder=str(tmp_path))
        await mark_si_only(session, article)
        await session.commit()
        assert article.download_status == DownloadStatus.FAILED.value
        assert article.si_status == SiStatus.FOUND.value
        assert (tmp_path / "_incomplete").exists()


async def test_identity_ambiguous_not_started(session_factory) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/identity")
        await mark_identity_ambiguous(session, article)
        await session.commit()
        assert article.download_status == DownloadStatus.PENDING.value
        assert article.review_status == ReviewStatus.NEEDS_MANUAL.value


async def test_queue_ready_records_groups(session_factory) -> None:
    async with session_factory() as session:
        a1 = await _article(session, "10.1/main")
        await mark_main_exhausted(session, a1)
        session.add(
            FetchCandidate(
                article_id=a1.id, source="unpaywall", adapter_id="unpaywall", route_id="oa"
            )
        )
        session.add(FetchAttempt(article_id=a1.id, source="unpaywall", outcome="not_found"))
        a2 = await _article(session, "10.1/si")
        a2.download_status = DownloadStatus.DOWNLOADED.value
        await mark_si_unresolved(session, a2)
        a4 = await _article(session, "10.1/identity")
        await mark_identity_ambiguous(session, a4)
        await session.commit()

        records = await queue_ready_records(session)
        by_doi = {record.doi: record for record in records}
        assert by_doi["10.1/main"].queue_group == QUEUE_MAIN
        assert by_doi["10.1/main"].reason_code == "all_eligible_main_routes_exhausted"
        assert len(by_doi["10.1/main"].candidates) == 1
        assert len(by_doi["10.1/main"].attempts) == 1
        assert by_doi["10.1/si"].queue_group == QUEUE_SI
        assert by_doi["10.1/si"].reason_code is None
        assert by_doi["10.1/identity"].queue_group == QUEUE_IDENTITY
        assert by_doi["10.1/identity"].reason_code == "doi_recovery_ambiguous"
