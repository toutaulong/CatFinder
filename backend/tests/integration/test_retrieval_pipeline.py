# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Retrieval stage integration: detached-row persistence and SI call site."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import select

from catfinder.config import Config, TaskConfig, UserConfig
from catfinder.core.pipeline import Pipeline
from catfinder.core.runs import RunManager
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, ArticleFile, Task, TaskRun
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.enums import DownloadStatus, FileRole
from catfinder.retrieval import ladder as ladder_module
from catfinder.retrieval import publisher_http as publisher_module
from catfinder.si import chain as si_chain
from catfinder.si import crossref_link, html_landing


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


def _pdf(size: int = 12_000) -> bytes:
    return b"%PDF-1.4\n" + b"x" * size + b"\n%%EOF"


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("catfinder.config._check_mx", lambda domain: None)


async def test_retrieval_persists_detached_article_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Article state mutated by Ladder/SiChain must persist (no detached rows)."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(publisher_module, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(si_chain, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(html_landing, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(crossref_link, "resolve_and_validate", _fake_resolve)

    db_url = f"sqlite+aiosqlite:///{tmp_path / 't.db'}"
    engine = create_engine(db_url)
    await migrate(engine)
    session_factory = create_sessionmaker(engine)

    async with session_factory() as session:
        task = Task(name="retr")
        session.add(task)
        await session.flush()
        article = Article(
            task_id=task.id,
            doi="10.1000/retr",
            title="Retrieval Article",
            year=2021,
            citation_count=3,
            landing_page_url="https://example.com/landing",
            download_status=DownloadStatus.PENDING.value,
        )
        session.add(article)
        await session.flush()
        task_id = task.id
        article_id = article.id
        await session.commit()

    cfg = Config(
        user=UserConfig(contact_email="a@example.com", output_root=tmp_path / "out"),
        task=TaskConfig(retrieval_source_order=["publisher_http"]),
    )

    with respx.mock:
        respx.get("https://example.com/landing").mock(
            return_value=httpx.Response(
                200,
                text=(
                    '<html><meta name="citation_pdf_url" '
                    'content="https://example.com/a.pdf"></html>'
                ),
            )
        )
        respx.get("https://example.com/a.pdf").mock(
            return_value=httpx.Response(
                200, content=_pdf(), headers={"content-type": "application/pdf"}
            )
        )
        respx.get(host="api.crossref.org").mock(
            return_value=httpx.Response(200, json={"message": {}})
        )

        pipeline = Pipeline(task_id, cfg, session_factory, RunManager(session_factory), db_url)
        run_id = await pipeline.run()

    async with session_factory() as session:
        row = await session.get(Article, article_id)
        run = await session.get(TaskRun, run_id)
        files = list(
            await session.scalars(
                select(ArticleFile).where(
                    ArticleFile.article_id == article_id,
                    ArticleFile.role == FileRole.MAIN.value,
                )
            )
        )

    assert row is not None
    assert row.download_status == DownloadStatus.DOWNLOADED.value
    assert row.retrieval_source == "publisher_http"
    assert row.folder_name is not None
    assert row.si_status != "not_attempted"
    assert len(files) == 1
    assert run.downloaded_count == 1
    assert run.scored_count == 1

    await engine.dispose()


async def test_retrieval_failure_persists_failed_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed retrieval must persist the failed article state + failed counter."""
    monkeypatch.setattr(ladder_module, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(publisher_module, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(si_chain, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(html_landing, "resolve_and_validate", _fake_resolve)
    monkeypatch.setattr(crossref_link, "resolve_and_validate", _fake_resolve)

    db_url = f"sqlite+aiosqlite:///{tmp_path / 't.db'}"
    engine = create_engine(db_url)
    await migrate(engine)
    session_factory = create_sessionmaker(engine)

    async with session_factory() as session:
        task = Task(name="retr-fail")
        session.add(task)
        await session.flush()
        article = Article(
            task_id=task.id,
            doi="10.1000/fail",
            title="No OA",
            year=2020,
            citation_count=0,
            landing_page_url="https://example.com/landing",
            download_status=DownloadStatus.PENDING.value,
        )
        session.add(article)
        await session.flush()
        task_id = task.id
        article_id = article.id
        await session.commit()

    cfg = Config(
        user=UserConfig(contact_email="a@example.com", output_root=tmp_path / "out"),
        task=TaskConfig(retrieval_source_order=["publisher_http"]),
    )

    with respx.mock:
        # Landing page has no PDF link → main ladder exhausts → article failed.
        respx.get("https://example.com/landing").mock(
            return_value=httpx.Response(200, text="<html><body>no pdf</body></html>")
        )
        respx.get(host="api.crossref.org").mock(
            return_value=httpx.Response(200, json={"message": {}})
        )

        pipeline = Pipeline(task_id, cfg, session_factory, RunManager(session_factory), db_url)
        run_id = await pipeline.run()

    async with session_factory() as session:
        row = await session.get(Article, article_id)
        run = await session.get(TaskRun, run_id)

    assert row.download_status == DownloadStatus.FAILED.value
    assert row.fail_reason is not None
    assert run.failed_count == 1
    assert run.downloaded_count == 0

    await engine.dispose()
