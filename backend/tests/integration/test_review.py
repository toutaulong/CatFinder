# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-REVIEW-02: backend rejects resolution/group combinations that are invalid."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from catfinder.app import create_app
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task
from catfinder.enums import DownloadStatus, ReviewStatus


async def _seed_article(runtime, *, download_status: str) -> tuple[int, int]:
    async with runtime.session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        article = Article(
            task_id=task.id,
            doi="10.1000/x",
            title="T",
            download_status=download_status,
            review_status=ReviewStatus.NEEDS_MANUAL.value,
        )
        session.add(article)
        await session.commit()
        return task.id, article.id


async def test_identity_group_rejects_main_resolution(runtime) -> None:
    await migrate(runtime.engine)
    _, article_id = await _seed_article(runtime, download_status=DownloadStatus.PENDING.value)

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {runtime.handshake.token}"}
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        response = await client.post(
            f"/review/{article_id}/resolve",
            headers=headers,
            json={"resolution": "attached_file"},
        )
        assert response.status_code == 422

        ok = await client.post(
            f"/review/{article_id}/resolve",
            headers=headers,
            json={"resolution": "confirmed_identity"},
        )
        assert ok.status_code == 200
        assert ok.json()["review_status"] == ReviewStatus.RESOLVED.value


async def test_main_group_rejects_identity_resolution(runtime) -> None:
    await migrate(runtime.engine)
    _, article_id = await _seed_article(runtime, download_status=DownloadStatus.FAILED.value)

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {runtime.handshake.token}"}
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        response = await client.post(
            f"/review/{article_id}/resolve",
            headers=headers,
            json={"resolution": "confirmed_identity"},
        )
        assert response.status_code == 422
