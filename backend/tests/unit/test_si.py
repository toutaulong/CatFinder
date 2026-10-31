# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Supporting-Information chain tests (offline respx + fake stages)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.ddl import migrate
from catfinder.db.models import Article, ArticleFile, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.enums import FileRole, SiStatus
from catfinder.retrieval import ladder as ladder_module
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.si.chain import SiChain
from catfinder.si.priority import si_sort_key


def _pdf() -> bytes:
    return b"%PDF-1.4\n" + b"x" * 200 + b"\n%%EOF"


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


class FakeStage:
    def __init__(self, candidates: list[FetchCandidate]) -> None:
        self._candidates = candidates

    async def collect(self, article: Article, client: httpx.AsyncClient) -> list[FetchCandidate]:
        return self._candidates


def _candidate(url: str, route: str = "crossref_link") -> FetchCandidate:
    return FetchCandidate(
        source=route,
        adapter_id=route,
        route_id=route,
        role="si",
        url=url,
        format_hint="pdf",
    )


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


def test_si_priority() -> None:
    candidates = [
        _candidate("https://x/a", "external_repo"),
        _candidate("https://x/b", "crossref_link"),
        _candidate("https://x/c", "html_landing"),
        _candidate("https://x/d", "si_doi"),
    ]
    ordered = sorted(candidates, key=si_sort_key)
    assert [c.route_id for c in ordered] == [
        "crossref_link",
        "html_landing",
        "external_repo",
        "si_doi",
    ]


async def test_target_limit_partial(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    candidates = [_candidate(f"https://example.com/si{i}.pdf") for i in range(4)]
    with respx.mock:
        for i, c in enumerate(candidates):
            respx.get(c.url).mock(
                return_value=httpx.Response(
                    200, content=b"%PDF-1.4\n" + bytes([i + 1]) * 200 + b"\n%%EOF"
                )
            )
        async with session_factory() as session:
            article = await _article(session, "10.1/si")
            chain = SiChain(
                session, httpx.AsyncClient(), output_root=tmp_path, stages=[FakeStage(candidates)]
            )
            await chain.run(article)
            await session.commit()
            assert article.si_status == SiStatus.PARTIAL.value


async def test_duplicate_hash_no_second_ordinal(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    candidates = [
        _candidate("https://example.com/dup1.pdf"),
        _candidate("https://example.com/dup2.pdf"),
    ]
    with respx.mock:
        for c in candidates:
            respx.get(c.url).mock(return_value=httpx.Response(200, content=_pdf()))
        async with session_factory() as session:
            article = await _article(session, "10.1/dup")
            chain = SiChain(
                session, httpx.AsyncClient(), output_root=tmp_path, stages=[FakeStage(candidates)]
            )
            await chain.run(article)
            await session.commit()
            files = list(
                await session.scalars(
                    select(ArticleFile).where(
                        ArticleFile.article_id == article.id,
                        ArticleFile.role == FileRole.SI.value,
                    )
                )
            )
            assert len(files) == 1
            assert article.si_status == SiStatus.FOUND.value


async def test_no_si_none_found(session_factory, tmp_path: Path) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/none")
        chain = SiChain(session, httpx.AsyncClient(), output_root=tmp_path, stages=[FakeStage([])])
        await chain.run(article)
        assert article.si_status == SiStatus.NONE_FOUND.value


async def test_html_landing_relative_si_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """A relative SI href must be resolved against the landing URL."""
    from catfinder.si import html_landing

    async def fake_resolve(url: str) -> list[str]:
        return ["203.0.113.5"]

    monkeypatch.setattr(html_landing, "resolve_and_validate", fake_resolve)
    with respx.mock:
        respx.get("https://example.com/landing").mock(
            return_value=httpx.Response(
                200,
                text='<html><a href="files/si.zip">Supporting information</a></html>',
            )
        )
        async with httpx.AsyncClient() as client:
            article = Article(
                doi="10.1/si", title="T", landing_page_url="https://example.com/landing"
            )
            result = await html_landing.HtmlLandingStage().collect(article, client)
    assert len(result) == 1
    assert result[0].url == "https://example.com/files/si.zip"
    assert result[0].format_hint == "zip"


async def test_si_failure_leaves_no_folder(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An SI download that fails validation must not leave an empty folder."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    with respx.mock:
        respx.get("https://example.com/bad.pdf").mock(
            return_value=httpx.Response(200, text="<html><body>not a pdf</body></html>")
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/no-si-folder")
            chain = SiChain(
                session,
                httpx.AsyncClient(),
                output_root=tmp_path,
                stages=[FakeStage([_candidate("https://example.com/bad.pdf")])],
            )
            await chain.run(article)
            await session.commit()
            assert article.si_status == SiStatus.NONE_FOUND.value
            assert article.folder_path is None
            assert not (tmp_path / "downloads" / "10.1_no-si-folder").exists()
            assert list((tmp_path / "downloads").glob(".incoming-*")) == []
