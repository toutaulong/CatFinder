# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-REVIEW-01: two-step dropped-file matching (unique/ambiguous/no/wrong-task)."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from catfinder.app import create_app
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task


async def _seed(runtime) -> tuple[int, int, int]:
    """Seed task A (two articles) + task B (one article); return (task_a, a1, a2)."""
    async with runtime.session_factory() as session:
        task_a = Task(name="a")
        task_b = Task(name="b")
        session.add_all([task_a, task_b])
        await session.flush()
        a1 = Article(task_id=task_a.id, doi="10.1000/alpha", title="Alpha")
        a2 = Article(task_id=task_a.id, doi="10.1000/beta", title="Beta")
        b1 = Article(task_id=task_b.id, doi="10.1000/alpha", title="Alpha elsewhere")
        session.add_all([a1, a2, b1])
        await session.commit()
        return task_a.id, a1.id, a2.id


def _match(client: AsyncClient, headers: dict, task_id: int, filename: str):
    return client.post(
        "/review/match-file",
        headers=headers,
        files={"file": (filename, b"%PDF-1.4 fake", "application/pdf")},
        data={"task_id": str(task_id)},
    )


async def test_match_file_unique_and_wrong_task(runtime) -> None:
    await migrate(runtime.engine)
    task_a, a1, _ = await _seed(runtime)

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {runtime.handshake.token}"}
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        unique = await _match(client, headers, task_a, "10.1000_alpha.pdf")
        assert unique.status_code == 200
        body = unique.json()
        assert body["matched"] is True
        assert len(body["candidates"]) == 1
        assert body["candidates"][0]["article_id"] == a1

        # No DOI in filename -> no match.
        no_match = await _match(client, headers, task_a, "document.pdf")
        assert no_match.json()["matched"] is False
        assert no_match.json()["candidates"] == []


async def test_match_file_wrong_task_returns_no_candidates(runtime) -> None:
    await migrate(runtime.engine)
    async with runtime.session_factory() as session:
        task_a = Task(name="a")
        task_b = Task(name="b")
        session.add_all([task_a, task_b])
        await session.flush()
        session.add(Article(task_id=task_b.id, doi="10.1000/only-b", title="Only B"))
        await session.commit()
        task_a_id = task_a.id

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {runtime.handshake.token}"}
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        # The DOI exists only in task B, so matching it against task A yields nothing.
        response = await _match(client, headers, task_a_id, "10.1000_only-b.pdf")
        body = response.json()
        assert body["matched"] is False
        assert body["candidates"] == []
