# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Manual-queue backend workflow tests (spec §7 / MANUAL_QUEUE_HANDOFF.md)."""

from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.ddl import migrate
from catfinder.db.models import Article, FetchAttempt, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.enums import DownloadStatus
from catfinder.retrieval import manual_queue, review_handoff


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


def _pdf() -> bytes:
    return b"%PDF-1.4\n" + b"x" * 12000 + b"\n%%EOF"


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


def test_match_dropped_file() -> None:
    rows = [
        {"id": 1, "doi": "10.1234/a", "title": "A"},
        {"id": 2, "doi": "10.1234/b", "title": "B"},
    ]
    decision = manual_queue.match_dropped_file("paper.pdf", {"doi": "10.1234/a"}, rows)
    assert decision.article_id == 1 and decision.requires_confirmation is False
    decision2 = manual_queue.match_dropped_file("10.1234_b.pdf", {}, rows)
    assert decision2.article_id == 2 and decision2.evidence == "filename_doi"
    decision3 = manual_queue.match_dropped_file("unknown.pdf", {}, rows)
    assert decision3.requires_confirmation is True


async def test_grouped_queue(session_factory) -> None:
    async with session_factory() as session:
        a1 = await _article(session, "10.1/g1")
        await review_handoff.mark_main_exhausted(session, a1)
        session.add(
            FetchAttempt(
                article_id=a1.id,
                source="acs",
                adapter_id="acs",
                route_id="declared_blocked_pdf",
                outcome="declared_blocked",
            )
        )
        a2 = await _article(session, "10.1/g2")
        a2.download_status = DownloadStatus.DOWNLOADED.value
        await review_handoff.mark_si_unresolved(session, a2)
        await session.commit()
        groups = await manual_queue.grouped_queue(session)
        assert len(groups) == 2
        groups_by_key = {g.group_key: g for g in groups}
        assert groups_by_key[review_handoff.QUEUE_MAIN].publisher == "acs"
        assert len(groups_by_key[review_handoff.QUEUE_MAIN].items) == 1


async def test_import_from_file(session_factory, tmp_path: Path) -> None:
    pdf = _pdf()
    dropped = tmp_path / "dropped.pdf"
    dropped.write_bytes(pdf)
    async with session_factory() as session:
        article = await _article(session, "10.1/f")
        result = await manual_queue.import_from_file(
            session, article.id, dropped, task_root=tmp_path
        )
        await session.commit()
    assert result.ok and result.article_file_id is not None
    assert article.download_status == DownloadStatus.DOWNLOADED.value


async def test_import_from_url(
    session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manual_queue, "resolve_and_validate", _fake_resolve)
    pdf = _pdf()
    with respx.mock:
        respx.get("https://example.com/a.pdf").mock(
            return_value=httpx.Response(
                200, content=pdf, headers={"content-type": "application/pdf"}
            )
        )
        async with session_factory() as session:
            article = await _article(session, "10.1/u")
            result = await manual_queue.import_from_url(
                session,
                article.id,
                "https://example.com/a.pdf",
                client=httpx.AsyncClient(),
                task_root=tmp_path,
            )
            await session.commit()
    assert result.ok and result.article_file_id is not None


async def test_import_from_url_rejects_unsafe(session_factory, tmp_path: Path) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/bad")
        result = await manual_queue.import_from_url(
            session,
            article.id,
            "https://127.0.0.1/a.pdf",
            client=httpx.AsyncClient(),
            task_root=tmp_path,
        )
    assert result.ok is False and result.fail_reason == "unsafe_url"


async def test_write_queue_export(session_factory, tmp_path: Path) -> None:
    async with session_factory() as session:
        article = await _article(session, "10.1/e")
        await review_handoff.mark_main_exhausted(session, article)
        session.add(
            FetchAttempt(article_id=article.id, adapter_id="acs", route_id="r", outcome="blocked")
        )
        await session.commit()
        target = tmp_path / "manual_queue.txt"
        await manual_queue.write_queue_export(session, target)
    content = target.read_text(encoding="utf-8")
    assert review_handoff.QUEUE_MAIN in content
    assert "acs" in content


async def test_import_timing_ten_items(session_factory, tmp_path: Path) -> None:
    pdf = _pdf()
    paths = []
    async with session_factory() as session:
        articles = []
        for i in range(10):
            articles.append(await _article(session, f"10.1/{i}"))
            p = tmp_path / f"p{i}.pdf"
            p.write_bytes(pdf)
            paths.append(p)
        start = time.monotonic()
        for article, p in zip(articles, paths, strict=True):
            await manual_queue.import_from_file(session, article.id, p, task_root=tmp_path)
        elapsed = time.monotonic() - start
        await session.commit()
    assert elapsed < 20
