# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Restart reconciliation (spec §12): orphaned operations and interrupted runs reconcile."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from catfinder.core.runs import RunManager, RunState
from catfinder.db.ddl import migrate
from catfinder.db.models import Task, TaskRun
from catfinder.errors import ConflictError


async def test_operations_reconcile_interrupted(runtime) -> None:
    await migrate(runtime.engine)
    op = await runtime.operations.create("dataset_export", "task:1")
    await runtime.operations.mark_running(op.id)

    assert await runtime.operations.reconcile() == 1

    fetched = await runtime.operations.get(op.id)
    assert fetched.state == "failed"
    assert fetched.error["code"] == "interrupted"


async def test_reconcile_skips_terminal_operations(runtime) -> None:
    await migrate(runtime.engine)
    op = await runtime.operations.create("dataset_verify", "task:2")
    await runtime.operations.mark_succeeded(op.id, {"files": 0})

    assert await runtime.operations.reconcile() == 0

    fetched = await runtime.operations.get(op.id)
    assert fetched.state == "succeeded"


async def _seed_run(session_factory, status: str = RunState.RUNNING.value, name: str = "t") -> int:
    async with session_factory() as session:
        task = Task(name=name)
        session.add(task)
        await session.flush()
        run = TaskRun(task_id=task.id, status=status)
        session.add(run)
        await session.commit()
        return run.id


async def test_finished_run_cannot_resume(runtime) -> None:
    await migrate(runtime.engine)
    manager = RunManager(runtime.session_factory)
    run_id = await _seed_run(runtime.session_factory)
    await manager.finish(run_id)

    with pytest.raises(ConflictError):
        await manager.resume(run_id)


async def test_crashed_run_resumes(runtime) -> None:
    await migrate(runtime.engine)
    manager = RunManager(runtime.session_factory)
    run_id = await _seed_run(runtime.session_factory)
    await manager.crash(run_id, "boom")

    await manager.resume(run_id)

    async with runtime.session_factory() as session:
        run = await session.get(TaskRun, run_id)
        assert run.status == RunState.RUNNING.value
        assert run.finished_at is None


async def test_reconcile_runs_marks_interrupted(runtime) -> None:
    """A backend restart must reconcile active runs to a resumable crashed state."""
    await migrate(runtime.engine)
    manager = RunManager(runtime.session_factory)
    running_id = await _seed_run(runtime.session_factory, RunState.RUNNING.value, "run-a")
    paused_id = await _seed_run(runtime.session_factory, RunState.PAUSED.value, "run-b")
    finished_id = await _seed_run(runtime.session_factory, RunState.FINISHED.value, "run-c")

    assert await manager.reconcile_runs() == 2

    async with runtime.session_factory() as session:
        running = await session.get(TaskRun, running_id)
        paused = await session.get(TaskRun, paused_id)
        finished = await session.get(TaskRun, finished_id)
    assert running.status == RunState.CRASHED.value
    assert running.stop_reason == "interrupted by backend restart"
    assert paused.status == RunState.CRASHED.value
    assert finished.status == RunState.FINISHED.value


async def test_active_run_lock_is_atomic(runtime) -> None:
    """Two starts must never leave two active runs: the index rejects the second."""
    await migrate(runtime.engine)
    manager = RunManager(runtime.session_factory)
    async with runtime.session_factory() as session:
        task = Task(name="lock-task")
        session.add(task)
        await session.flush()
        task_id = task.id
        await session.commit()

    first = await manager.start(task_id)
    # Bypass the in-process pre-check to exercise the DB-level guarantee.
    async with runtime.session_factory() as session:
        session.add(TaskRun(task_id=task_id, status=RunState.RUNNING.value))
        with pytest.raises(IntegrityError):
            await session.commit()

    await manager.finish(first)
