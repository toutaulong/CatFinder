# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the run state machine, lock, preflight and handshake."""

import json
import os
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from catfinder.config import Config, EmailValidation, TaskConfig, UserConfig
from catfinder.core import ipc
from catfinder.core.event_broker import EventBroker
from catfinder.core.pipeline import Pipeline, RunCancelled, preflight
from catfinder.core.runs import RunManager, RunState, can_resume, can_transition
from catfinder.core.stages import STAGE_ORDER
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, RunEvent, SearchProgress, Task, TaskRun, utc_now
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.errors import ValidationError


@pytest.fixture(autouse=True)
def _disable_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("catfinder.config._check_mx", lambda domain: None)


@pytest.fixture(autouse=True)
def _mock_disk_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    usage = type("Usage", (), {"total": 200 * 1024**3, "used": 0, "free": 100 * 1024**3})()
    monkeypatch.setattr("shutil.disk_usage", lambda path: usage)


def _config(tmp_path: Path) -> Config:
    return Config(
        user=UserConfig(contact_email="a@example.com", output_root=tmp_path / "out"),
        task=TaskConfig(),
    )


async def _setup(tmp_path: Path) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession], str]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(db_url)
    await migrate(engine)
    return engine, create_sessionmaker(engine), db_url


async def _make_task(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as session:
        task = Task(name="t")
        session.add(task)
        await session.commit()
        await session.refresh(task)
        return task.id


def test_state_transitions() -> None:
    assert can_transition(RunState.RUNNING, RunState.PAUSED)
    assert can_transition(RunState.RUNNING, RunState.FINISHED)
    assert can_transition(RunState.PAUSED, RunState.RUNNING)
    assert not can_transition(RunState.FINISHED, RunState.RUNNING)
    assert not can_transition(RunState.CANCELLED, RunState.FINISHED)


def test_terminal_states_cannot_resume() -> None:
    assert not can_resume(RunState.RUNNING)
    assert can_resume(RunState.PAUSED)
    assert can_resume(RunState.CANCELLED)
    assert can_resume(RunState.CRASHED)
    assert not can_resume(RunState.FINISHED)


async def test_lock_rejects_second_run(tmp_path: Path) -> None:
    engine, session_factory, _ = await _setup(tmp_path)
    task_id = await _make_task(session_factory)
    manager = RunManager(session_factory)
    run_id = await manager.start(task_id)
    with pytest.raises(ValidationError):
        await manager.start(task_id)
    await manager.finish(run_id)
    run2 = await manager.start(task_id)
    assert run2 != run_id
    await engine.dispose()


async def test_run_counters(tmp_path: Path) -> None:
    engine, session_factory, _ = await _setup(tmp_path)
    task_id = await _make_task(session_factory)
    manager = RunManager(session_factory)
    run_id = await manager.start(task_id)
    await manager.increment(run_id, "scored")
    await manager.increment(run_id, "scored")
    async with session_factory() as session:
        run = await session.get(TaskRun, run_id)
        assert run.scored_count == 2
    await manager.finish(run_id)
    await engine.dispose()


async def test_preflight_idempotent(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    cfg = _config(tmp_path)
    result1 = await preflight(cfg, db_url)
    result2 = await preflight(cfg, db_url)
    assert result1.blockers == result2.blockers
    assert result1.warnings == result2.warnings
    assert result1.ok()


async def test_preflight_blockers_and_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    cfg = _config(tmp_path)

    monkeypatch.setattr(
        "catfinder.core.pipeline.validate_email",
        lambda addr: EmailValidation(syntax_ok=False, disposable=False, mx_verified=None),
    )
    result = await preflight(cfg, db_url)
    assert any("contact_email" in b for b in result.blockers)

    monkeypatch.setattr(
        "catfinder.core.pipeline.validate_email",
        lambda addr: EmailValidation(syntax_ok=True, disposable=False, mx_verified=None),
    )
    result = await preflight(cfg, db_url)
    assert any("CORE" in w for w in result.warnings)
    assert result.ok()


async def test_pipeline_runs_stages_in_order(tmp_path: Path) -> None:
    engine, session_factory, db_url = await _setup(tmp_path)
    task_id = await _make_task(session_factory)
    cfg = _config(tmp_path)
    manager = RunManager(session_factory)
    pipeline = Pipeline(task_id, cfg, session_factory, manager, db_url)
    run_id = await pipeline.run()
    assert pipeline.stages_run == list(STAGE_ORDER)
    assert run_id > 0
    await engine.dispose()


@respx.mock
async def test_pipeline_discovers_and_persists_articles(tmp_path: Path) -> None:
    engine, session_factory, db_url = await _setup(tmp_path)
    task_id = await _make_task(session_factory)
    cfg = Config(
        user=UserConfig(contact_email="a@example.com", output_root=tmp_path / "out"),
        task=TaskConfig(
            keyword_groups=[{"operator": "and", "terms": ["carbon"]}],
            discovery_source_order=["openalex"],
        ),
    )
    respx.get("https://api.openalex.org/works").mock(
        return_value=httpx.Response(
            200,
            json={
                "meta": {"next_cursor": None},
                "results": [
                    {
                        "id": "https://openalex.org/W1",
                        "doi": "https://doi.org/10.1000/pipeline1",
                        "title": "Pipeline Test Article",
                        "publication_year": 2021,
                        "publication_date": "2021-06-15",
                        "type": "article",
                        "primary_location": {"landing_page_url": "https://example.com/1"},
                        "open_access": {"is_oa": True, "oa_status": "gold"},
                        "authorships": [
                            {
                                "author_position": "first",
                                "author": {"display_name": "Alice Smith"},
                            }
                        ],
                        "cited_by_count": 3,
                        "is_retracted": False,
                    }
                ],
            },
        )
    )

    manager = RunManager(session_factory)
    pipeline = Pipeline(task_id, cfg, session_factory, manager, db_url)
    run_id = await pipeline.run()

    async with session_factory() as session:
        articles = (
            (await session.execute(select(Article).where(Article.task_id == task_id)))
            .scalars()
            .all()
        )
        progress = (await session.execute(select(SearchProgress))).scalars().all()

    assert run_id > 0
    assert len(articles) == 1
    assert articles[0].doi == "10.1000/pipeline1"
    assert articles[0].download_status == "pending"
    assert articles[0].si_status == "not_attempted"
    assert articles[0].review_status == "none"
    assert len(progress) == 1
    assert progress[0].source == "openalex"
    await engine.dispose()


def test_handshake_writes_and_deletes_port_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATFINDER_RUNTIME_DIR", str(tmp_path / "runtime"))
    sock = ipc.bind_loopback_socket()
    port = int(sock.getsockname()[1])
    info = ipc.HandshakeInfo(
        port=port, pid=os.getpid(), token=ipc.generate_token(), started_at=utc_now()
    )
    ipc.publish_port_json(info)
    path = ipc.port_json_path()
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"port", "pid", "token", "started_at"}
    assert data["port"] == info.port
    assert data["token"] == info.token
    assert data["pid"] == info.pid
    # A stale/mismatched pid+token must not delete this process's file.
    other = ipc.HandshakeInfo(
        port=port, pid=os.getpid() + 1, token="stale", started_at=info.started_at
    )
    ipc.delete_port_json_if_owned(other)
    assert path.exists()
    ipc.delete_port_json_if_owned(info)
    assert not path.exists()
    sock.close()


async def test_cancelled_run_emits_terminal_event(tmp_path: Path) -> None:
    """A cancelled run must emit a terminal run_finished event, not just a status."""
    engine, session_factory, db_url = await _setup(tmp_path)
    task_id = await _make_task(session_factory)
    manager = RunManager(session_factory)
    run_id = await manager.start(task_id)
    await manager.cancel(run_id, "cancelled by user")

    broker = EventBroker(session_factory)
    pipeline = Pipeline(task_id, _config(tmp_path), session_factory, manager, db_url, broker)
    with pytest.raises(RunCancelled):
        await pipeline.run_stages(run_id)

    async with session_factory() as session:
        events = (
            (await session.execute(select(RunEvent).where(RunEvent.run_id == run_id)))
            .scalars()
            .all()
        )
    terminal = [e for e in events if e.kind == "run_finished"]
    assert terminal, "a cancelled run must emit a terminal run_finished event"
    assert terminal[0].payload is not None
    assert terminal[0].payload["state"] == "cancelled"
    assert terminal[0].payload["resumable"] is True
    await engine.dispose()
