# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-PAGE-01: 1-based pagination, default 50, max 100, correct totals."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from catfinder.app import create_app
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task
from catfinder.enums import ReviewStatus


async def test_articles_pagination(runtime) -> None:
    await migrate(runtime.engine)
    async with runtime.session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        for i in range(101):
            session.add(Article(task_id=task.id, doi=f"10.1000/{i}", title=f"Art {i}"))
        await session.commit()
        task_id = task.id

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    token = runtime.handshake.token
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        default = await client.get("/articles", params={"task_id": task_id}, headers=headers)
        assert default.status_code == 200
        assert default.json()["meta"]["total_items"] == 101
        assert default.json()["meta"]["total_pages"] == 3
        assert len(default.json()["items"]) == 50  # default page size

        max_page = await client.get(
            "/articles", params={"task_id": task_id, "page_size": 100}, headers=headers
        )
        assert len(max_page.json()["items"]) == 100

        over_limit = await client.get(
            "/articles", params={"task_id": task_id, "page_size": 101}, headers=headers
        )
        assert over_limit.status_code == 422

        last_page = await client.get(
            "/articles", params={"task_id": task_id, "page": 3}, headers=headers
        )
        assert len(last_page.json()["items"]) == 1


async def test_review_list_is_paginated(runtime) -> None:
    await migrate(runtime.engine)
    async with runtime.session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        for i in range(3):
            session.add(
                Article(
                    task_id=task.id,
                    doi=f"10.1000/r{i}",
                    title=f"R{i}",
                    review_status=ReviewStatus.NEEDS_MANUAL.value,
                )
            )
        await session.commit()
        task_id = task.id

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    token = runtime.handshake.token
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        response = await client.get(
            "/review", params={"task_id": task_id, "page": 1, "page_size": 2}, headers=headers
        )
        assert response.status_code == 200
        body = response.json()
        assert body["meta"]["total_items"] == 3
        assert body["meta"]["total_pages"] == 2
        assert len(body["items"]) == 2
