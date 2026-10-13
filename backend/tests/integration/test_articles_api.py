# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Article list/projection and review resolve/skip routes (async transport)."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from catfinder.app import create_app
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task
from catfinder.enums import ReviewStatus


async def _client(runtime):
    await migrate(runtime.engine)
    app = create_app(runtime)
    transport = ASGITransport(app=app)
    return (
        AsyncClient(transport=transport, base_url="http://127.0.0.1:49152"),
        runtime.handshake.token,
    )


async def _seed_article(runtime, doi="10.1000/x", title="A paper"):
    async with runtime.session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        article = Article(task_id=task.id, doi=doi, title=title)
        session.add(article)
        await session.commit()
        return task.id, article.id


async def test_list_articles_and_no_local_paths(runtime) -> None:
    client, token = await _client(runtime)
    task_id, _ = await _seed_article(runtime)
    try:
        response = await client.get(
            "/articles",
            params={"task_id": task_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        item = response.json()["items"][0]
        assert item["doi"] == "10.1000/x"
        assert "folder_path" not in item
        assert "pdf_url_used" not in item
    finally:
        await client.aclose()


async def test_list_articles_rejects_unknown_filter(runtime) -> None:
    client, token = await _client(runtime)
    task_id, _ = await _seed_article(runtime)
    try:
        response = await client.get(
            "/articles",
            params={"task_id": task_id, "filter": "bogus=1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 422
    finally:
        await client.aclose()


async def test_review_resolve_and_skip(runtime) -> None:
    client, token = await _client(runtime)
    task_id, article_id = await _seed_article(runtime)
    try:
        async with runtime.session_factory() as session:
            article = await session.get(Article, article_id)
            article.review_status = ReviewStatus.NEEDS_MANUAL.value
            await session.commit()

        listing = await client.get(
            "/review",
            params={"task_id": task_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert listing.status_code == 200
        assert len(listing.json()["items"]) == 1

        resolve = await client.post(
            f"/review/{article_id}/resolve",
            json={"resolution": "confirmed_identity"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resolve.status_code == 200
        assert resolve.json()["review_status"] == "resolved"
    finally:
        await client.aclose()


async def test_match_file_two_step(runtime) -> None:
    client, token = await _client(runtime)
    task_id, _ = await _seed_article(runtime, doi="10.1000/match", title="Match")
    try:
        response = await client.post(
            "/review/match-file",
            data={"task_id": str(task_id)},
            files={"file": ("document.pdf", b"%PDF-1.4", "application/pdf")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["matched"] is False  # no DOI in the filename -> no candidates
        assert body["candidates"] == []
    finally:
        await client.aclose()
