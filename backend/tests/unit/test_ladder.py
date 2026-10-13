# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Offline ladder integration tests (spec §8)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.enums import DownloadStatus, ReviewStatus
from catfinder.retrieval import ladder as ladder_module
from catfinder.retrieval.candidates import FetchCandidate as Candidate
from catfinder.retrieval.ladder import Ladder, TerminalState, transition_terminal


def _pdf(size: int = 12_000) -> bytes:
    return b"%PDF-1.4\n" + b"x" * size + b"\n%%EOF"


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


class FakeSource:
    def __init__(self, candidates: list[Candidate]) -> None:
        self.source = "fake"
        self._candidates = candidates

    def enabled(self) -> bool:
        return True

    async def collect_main(self, article: Article, client: httpx.AsyncClient) -> list[Candidate]:
        return self._candidates


@pytest.fixture
async def session_factory(tmp_path: Path):
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    yield factory
    await engine.dispose()


async def _article(session: AsyncSession, doi: str) -> Article:
    task = Task(
        name=f"t-{doi}",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    session.add(task)
    await session.flush()
    article = Article(task_id=task.id, doi=doi, title="T")
    session.add(article)
    await session.flush()
    return article


def test_transition_terminal() -> None:
    assert transition_terminal(main_files=1, si_files=0) == TerminalState.MAIN_SUCCESS
    assert transition_terminal(main_files=0, si_files=0) == TerminalState.MAIN_EXHAUSTED
    assert transition_terminal(main_files=0, si_files=1) == TerminalState.SI_ONLY
    assert (
        transition_terminal(main_files=1, si_files=0, advertised_si=1)
        == TerminalState.SI_UNRESOLVED
    )


async def test_ladder_success(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    pdf = _pdf()
    with respx.mock:
        respx.get("https://example.com/a.pdf").mock(
            return_value=httpx.Response(
                200, content=pdf, headers={"content-type": "application/pdf"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/ladder")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/a.pdf",
                        format_hint="pdf",
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.DOWNLOADED.value
            assert article.retrieval_source == "fake"
            stored = tmp_path / "downloads" / "10.1_ladder" / "article.pdf"
            assert stored.read_bytes() == pdf


async def test_ladder_exhaustion(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    with respx.mock:
        respx.get("https://example.com/missing.pdf").mock(return_value=httpx.Response(404))
        async with session_factory() as session:
            article = await _article(session, "10.1/exhausted")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/missing.pdf",
                        format_hint="pdf",
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.FAILED.value
            assert article.review_status == ReviewStatus.NEEDS_MANUAL.value
            assert article.fail_reason == "all_eligible_main_routes_exhausted"


async def test_ladder_transport_error_records_failed_attempt(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A transport failure must record a failed attempt, not leave the article pending."""
    from sqlalchemy import select

    from catfinder.db.models import FetchAttempt

    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    with respx.mock:
        respx.get("https://example.com/down.pdf").mock(
            side_effect=httpx.ConnectError("connection refused")
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/down")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/down.pdf",
                        format_hint="pdf",
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.FAILED.value
            attempts = list(
                await session.scalars(
                    select(FetchAttempt).where(FetchAttempt.article_id == article.id)
                )
            )
            assert attempts, "a failed attempt must be recorded"
            assert attempts[0].outcome == "network_error"


async def test_ladder_unsafe_url_source_does_not_block_others(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source raising UnsafeUrlError must not abort later sources."""
    from catfinder.retrieval.url_safety import UnsafeUrlError

    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    pdf = _pdf()

    class UnsafeSource:
        source = "unsafe"

        def enabled(self) -> bool:
            return True

        async def collect_main(self, article, client):
            raise UnsafeUrlError("unsafe landing")

    with respx.mock:
        respx.get("https://example.com/a.pdf").mock(
            return_value=httpx.Response(
                200, content=pdf, headers={"content-type": "application/pdf"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/unsafe-source")
            working = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/a.pdf",
                        format_hint="pdf",
                    )
                ]
            )
            ladder = Ladder(
                session,
                httpx.AsyncClient(),
                output_root=tmp_path,
                sources=[UnsafeSource(), working],
            )
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.DOWNLOADED.value
            assert article.retrieval_source == "fake"
