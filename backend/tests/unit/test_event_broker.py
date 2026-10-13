# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Event broker: contiguous sequence, replay boundary, and live fan-out."""

from __future__ import annotations

from catfinder.core.event_broker import EventBroker, project
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Task, TaskRun
from catfinder.db.session import create_engine, create_sessionmaker


async def _seed_run(session_factory) -> int:
    async with session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.flush()
        run = TaskRun(task_id=task.id, status="running")
        session.add(run)
        await session.commit()
        return run.id


async def test_publish_and_replay_contiguous(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)

    for i in range(5):
        await broker.publish(run_id, "log", {"message": f"line {i}"})

    events = await broker.replay(run_id, 1)
    assert [e.seq for e in events] == [1, 2, 3, 4, 5]
    assert await broker.current_seq(run_id) == 5
    await engine.dispose()


async def test_subscribe_boundary_and_live(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)

    await broker.publish(run_id, "run_started")

    subscription = await broker.subscribe(run_id)
    assert subscription.boundary == 1

    await broker.publish(run_id, "run_finished", {"status": "finished"})
    live = await subscription.queue.get()
    assert live.seq == 2
    assert live.seq > subscription.boundary

    broker.unsubscribe(subscription)
    await engine.dispose()


async def test_sequences_are_per_run(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)

    await broker.publish(run_id, "a")
    await broker.publish(run_id, "b")

    assert [e.seq for e in await broker.replay(run_id, 1)] == [1, 2]
    await engine.dispose()


async def test_project_discriminated_frames(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)

    log = await broker.publish(run_id, "log_line", {"level": "info", "message": "hello"})
    frame = project(log)
    assert frame["type"] == "log_line"
    assert frame["run_id"] == run_id
    assert frame["seq"] == 1
    assert frame["ts"]
    assert frame["payload"]["level"] == "info"
    assert frame["payload"]["message"] == "hello"

    progress = await broker.publish(run_id, "run_progress", {"stage": "discovery", "discovered": 3})
    frame = project(progress)
    assert frame["type"] == "run_progress"
    assert frame["payload"]["stage"] == "discovery"
    assert frame["payload"]["counters"]["discovered"] == 3
    assert frame["payload"]["state"] == "running"

    from catfinder.api.serializers import article_to_response

    async with session_factory() as session:
        task = Task(name="t2")
        session.add(task)
        await session.flush()
        row = Article(task_id=task.id, doi="10.1/x")
        session.add(row)
        await session.flush()
        article_dict = article_to_response(row).model_dump(mode="json")
        await session.commit()

    article = await broker.publish(
        run_id, "article_updated", {"change": "scored", "article": article_dict}
    )
    frame = project(article)
    assert frame["type"] == "article_updated"
    assert frame["payload"]["change"] == "scored"
    assert frame["payload"]["article"]["id"] == row.id
    assert frame["payload"]["article"]["doi"] == "10.1/x"
    await engine.dispose()


async def test_project_remaining_event_types(tmp_path) -> None:
    """Every broker kind projects to a discriminated frame (queue_changed,
    run_finished, error, source_status complete the seven-event catalogue)."""
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)

    queue = await broker.publish(
        run_id, "queue_changed", {"remaining_count": 4, "delta": 1, "group": "pending"}
    )
    frame = project(queue)
    assert frame["type"] == "queue_changed"
    assert frame["payload"]["remaining_count"] == 4
    assert frame["payload"]["delta"] == 1

    finished = await broker.publish(
        run_id, "run_finished", {"state": "finished", "downloaded": 2, "failed": 1}
    )
    frame = project(finished)
    assert frame["type"] == "run_finished"
    assert frame["payload"]["state"] == "finished"
    assert frame["payload"]["counters"]["downloaded"] == 2
    assert frame["payload"]["counters"]["failed"] == 1

    error = await broker.publish(
        run_id, "error", {"code": "blocked_403", "message": "denied", "scope": "article"}
    )
    frame = project(error)
    assert frame["type"] == "error"
    assert frame["payload"]["error"]["code"] == "blocked_403"
    assert frame["payload"]["scope"] == "article"

    source = await broker.publish(
        run_id, "source_status", {"source_id": "unpaywall", "state": "reachable"}
    )
    frame = project(source)
    assert frame["type"] == "source_status"
    assert frame["payload"]["source_id"] == "unpaywall"
    assert frame["payload"]["state"] == "reachable"
    await engine.dispose()
