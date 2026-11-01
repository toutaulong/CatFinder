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
from catfinder.enums import DownloadStatus, FetchOutcome, ReviewStatus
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


def test_blocked_as_expected() -> None:
    classify = Ladder._blocked_as_expected
    assert classify([]) is False
    # A single hard block (challenge/declared/plain 403) is blocked.
    assert classify([FetchOutcome.CHALLENGE]) is True
    assert classify([FetchOutcome.DECLARED_BLOCKED]) is True
    assert classify([FetchOutcome.BLOCKED]) is True
    # A hard block plus a benign OA 404 is still blocked, not failed.
    assert classify([FetchOutcome.CHALLENGE, FetchOutcome.NOT_FOUND]) is True
    # A 404 alone (no hard block) is not blocked.
    assert classify([FetchOutcome.NOT_FOUND]) is False
    # An actionable failure downgrades the article to failed even beside a block.
    assert classify([FetchOutcome.CHALLENGE, FetchOutcome.INVALID_CONTENT]) is False
    assert classify([FetchOutcome.CHALLENGE, FetchOutcome.NETWORK_ERROR]) is False
    assert classify([FetchOutcome.CHALLENGE, FetchOutcome.TIMEOUT]) is False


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


async def test_ladder_jats_xml_fallback(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A JATS XML body (publisher TDM API) is stored as the main artifact."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    jats = (
        b'<?xml version="1.0"?><article><front><article-meta>'
        b"<title>t</title></article-meta></front><body/></article>"
    )
    with respx.mock:
        respx.get("https://example.com/a.xml").mock(
            return_value=httpx.Response(
                200, content=jats, headers={"content-type": "application/xml"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/jats")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/a.xml",
                        format_hint="jats",
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.DOWNLOADED.value
            assert article.retrieval_source == "fake"
            stored = tmp_path / "downloads" / "10.1_jats" / "article.xml"
            assert stored.read_bytes() == jats


async def test_ladder_passes_request_headers(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A candidate's API-key request headers are forwarded on download."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    pdf = _pdf()
    with respx.mock:
        route = respx.get("https://example.com/keyed.pdf").mock(
            return_value=httpx.Response(
                200, content=pdf, headers={"content-type": "application/pdf"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/headers")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/keyed.pdf",
                        format_hint="pdf",
                        request_headers={"X-ELS-APIKey": "k"},
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.DOWNLOADED.value
            assert route.calls[0].request.headers["x-els-apikey"] == "k"


async def test_ladder_prefers_pdf_over_jats(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later reachable PDF must supersede an earlier JATS XML artifact."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    jats = (
        b'<?xml version="1.0"?><article><front><article-meta>'
        b"<title>t</title></article-meta></front><body/></article>"
    )
    pdf = _pdf()

    class XmlSource:
        source = "xml_source"

        def enabled(self) -> bool:
            return True

        async def collect_main(self, article, client):
            return [
                Candidate(
                    source="xml_source",
                    adapter_id="x",
                    route_id="r",
                    url="https://example.com/a.xml",
                    format_hint="jats",
                )
            ]

    class PdfSource:
        source = "pdf_source"

        def enabled(self) -> bool:
            return True

        async def collect_main(self, article, client):
            return [
                Candidate(
                    source="pdf_source",
                    adapter_id="p",
                    route_id="r",
                    url="https://example.com/b.pdf",
                    format_hint="pdf",
                )
            ]

    with respx.mock:
        respx.get("https://example.com/a.xml").mock(
            return_value=httpx.Response(
                200, content=jats, headers={"content-type": "application/xml"}
            )
        )
        respx.get("https://example.com/b.pdf").mock(
            return_value=httpx.Response(
                200, content=pdf, headers={"content-type": "application/pdf"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/prefer-pdf")
            ladder = Ladder(
                session,
                httpx.AsyncClient(),
                output_root=tmp_path,
                sources=[XmlSource(), PdfSource()],
            )
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.DOWNLOADED.value
            stored = tmp_path / "downloads" / "10.1_prefer-pdf" / "article.pdf"
            assert stored.read_bytes() == pdf
            assert not (tmp_path / "downloads" / "10.1_prefer-pdf" / "article.xml").exists()


async def test_ladder_derived_url_drops_api_key(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A landing-fallback PDF host must not receive the candidate's API key."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    pdf = _pdf()
    landing_html = (
        '<html><meta name="citation_pdf_url" ' 'content="https://untrusted.example/pdf"></html>'
    )
    with respx.mock:
        respx.get("https://api.elsevier.com/keyed").mock(return_value=httpx.Response(403))
        respx.get("https://example.com/landing").mock(
            return_value=httpx.Response(200, text=landing_html)
        )
        pdf_route = respx.get("https://untrusted.example/pdf").mock(
            return_value=httpx.Response(
                200, content=pdf, headers={"content-type": "application/pdf"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/leak")
            article.landing_page_url = "https://example.com/landing"
            source = FakeSource(
                [
                    Candidate(
                        source="elsevier",
                        adapter_id="elsevier",
                        route_id="r",
                        url="https://api.elsevier.com/keyed",
                        format_hint="jats",
                        request_headers={"X-ELS-APIKey": "top-secret"},
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.DOWNLOADED.value
            assert "x-els-apikey" not in pdf_route.calls[0].request.headers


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


async def test_ladder_pow_challenge_classified_blocked(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 200 HTML proof-of-work page is a bot challenge, not a failed download."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    with respx.mock:
        respx.get("https://example.com/pow.pdf").mock(
            return_value=httpx.Response(
                200, text="<html><title>Preparing to download ...</title></html>"
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/pow")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/pow.pdf",
                        format_hint="pdf",
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.BLOCKED.value
            assert article.fail_reason == "challenge_page"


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


async def test_ladder_failure_leaves_no_folder(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed article must not leave an empty downloads folder behind."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    with respx.mock:
        respx.get("https://example.com/html.pdf").mock(
            return_value=httpx.Response(200, text="<html><body>paywall</body></html>")
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/no-folder")
            source = FakeSource(
                [
                    Candidate(
                        source="fake",
                        adapter_id="fake",
                        route_id="r",
                        url="https://example.com/html.pdf",
                        format_hint="pdf",
                    )
                ]
            )
            ladder = Ladder(session, httpx.AsyncClient(), output_root=tmp_path, sources=[source])
            await ladder.retrieve(article)
            await session.commit()
            assert article.download_status == DownloadStatus.FAILED.value
            assert article.folder_path is None
            assert not (tmp_path / "downloads" / "10.1_no-folder").exists()
            assert list((tmp_path / "downloads").glob(".incoming-*")) == []
