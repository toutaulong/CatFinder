# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Nullable task-scoped DOI uniqueness migration."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task
from catfinder.db.session import create_engine, create_sessionmaker


async def test_doi_is_task_scoped_and_nullable(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)

    async with session_factory() as session:
        t1 = Task(name="t1")
        t2 = Task(name="t2")
        session.add_all([t1, t2])
        await session.flush()
        # A nullable DOI is allowed.
        session.add(Article(task_id=t1.id, doi=None, title="no doi"))
        # The same DOI in two different tasks is allowed.
        session.add(Article(task_id=t1.id, doi="10.1000/x"))
        session.add(Article(task_id=t2.id, doi="10.1000/x"))
        await session.commit()

    async with session_factory() as session:
        t1_id = (await session.execute(select(Task.id).where(Task.name == "t1"))).scalar()
        session.add(Article(task_id=t1_id, doi="10.1000/x"))
        with pytest.raises(IntegrityError):
            await session.commit()

    await engine.dispose()
