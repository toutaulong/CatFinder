# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-REVIEW-01: main/SI attachment and post-attach resolution."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from catfinder.app import create_app
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task
from catfinder.enums import DownloadStatus, ReviewStatus, SiStatus


def _pdf() -> bytes:
    return b"%PDF-1.4\n" + b"0" * 10300 + b"\n%%EOF"


async def test_main_and_si_attach_then_resolve(runtime, tmp_path) -> None:
    await migrate(runtime.engine)
    runtime.root = tmp_path
    async with runtime.session_factory() as session:
        task = Task(name="attach-task")
        session.add(task)
        await session.flush()
        article = Article(
            task_id=task.id,
            doi="10.1000/attach",
            title="Attach me",
            review_status=ReviewStatus.NEEDS_MANUAL.value,
            download_status=DownloadStatus.FAILED.value,
        )
        session.add(article)
        await session.commit()
        article_id = article.id

    app = create_app(runtime)
    transport = ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {runtime.handshake.token}"}
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:49152") as client:
        main = await client.post(
            f"/articles/{article_id}/attach",
            headers=headers,
            files={"file": ("paper.pdf", _pdf(), "application/pdf")},
            data={"role": "main"},
        )
        assert main.status_code == 201
        assert main.json()["status"] == "attached"

        si = await client.post(
            f"/articles/{article_id}/attach",
            headers=headers,
            files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")},
            data={"role": "si"},
        )
        assert si.status_code == 201

        resolved = await client.post(
            f"/review/{article_id}/resolve",
            headers=headers,
            json={"resolution": "attached_file"},
        )
        assert resolved.status_code == 200

    async with runtime.session_factory() as session:
        article = await session.get(Article, article_id)
        assert article is not None
        assert article.download_status == DownloadStatus.DOWNLOADED.value
        assert article.si_status == SiStatus.FOUND.value
        assert article.review_status == ReviewStatus.RESOLVED.value
