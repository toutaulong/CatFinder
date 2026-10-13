# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-RETRY-01: targeted retry returns 202 with a same-task run id and re-scores the article."""

from __future__ import annotations

import asyncio

from httpx import ASGITransport, AsyncClient

from catfinder.app import create_app
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task, TaskConfig


async def test_retry_returns_202_same_task_and_rescores(runtime) -> None:
    await migrate(runtime.engine)
    app = create_app(runtime)
    transport = ASGITransport(app=app)
    token = runtime.handshake.token

    async with runtime.session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        # Hermetic: empty discovery + retrieval source orders so the retry run
        # performs no live scholarly HTTP.
        session.add(
            TaskConfig(task_id=task.id, discovery_source_order=[], retrieval_source_order=[])
        )
        article = Article(task_id=task.id, doi="10.1000/x", title="T", year=2020)
        session.add(article)
        await session.commit()
        task_id, article_id = task.id, article.id

    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.post(f"/articles/{article_id}/retry", headers=headers)
        assert response.status_code == 202
        body = response.json()
        assert body["task_id"] == task_id
        run_id = body["id"]

        # Poll the targeted run to terminal state (10 s budget; the hermetic run
        # finishes in milliseconds).
        status = ""
        for _ in range(200):
            run = (await client.get(f"/runs/{run_id}", headers=headers)).json()
            status = run["status"]
            if status in ("finished", "crashed", "cancelled", "failed"):
                break
            await asyncio.sleep(0.05)

    assert status == "finished"

    async with runtime.session_factory() as session:
        article = await session.get(Article, article_id)
        # Targeted re-score ran; prior article row is preserved.
        assert article is not None
        assert article.score is not None
