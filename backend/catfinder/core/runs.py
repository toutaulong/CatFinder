# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Run state machine, lock and counters (spec §12, §3)."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catfinder.db.models import TaskRun, utc_now
from catfinder.errors import ConflictError, NotFoundError, ValidationError


class RunState(StrEnum):
    """Lifecycle state of a task run (spec §12)."""

    RUNNING = "running"
    PAUSED = "paused"
    CANCELLED = "cancelled"
    CRASHED = "crashed"
    FINISHED = "finished"


TERMINAL_STATES: frozenset[RunState] = frozenset(
    {RunState.CANCELLED, RunState.CRASHED, RunState.FINISHED}
)

ALLOWED_TRANSITIONS: dict[RunState, set[RunState]] = {
    RunState.RUNNING: {RunState.PAUSED, RunState.CANCELLED, RunState.CRASHED, RunState.FINISHED},
    RunState.PAUSED: {RunState.RUNNING, RunState.CANCELLED, RunState.CRASHED, RunState.FINISHED},
    RunState.CANCELLED: set(),
    RunState.CRASHED: set(),
    RunState.FINISHED: set(),
}

_COUNTER_COLUMNS = {
    "discovered": "discovered_count",
    "scored": "scored_count",
    "downloaded": "downloaded_count",
    "failed": "failed_count",
    "blocked": "blocked_count",
}


def can_transition(from_: RunState, to: RunState) -> bool:
    """Return True if ``to`` is a valid next state from ``from_``."""
    return to in ALLOWED_TRANSITIONS[from_]


def can_resume(state: RunState) -> bool:
    """Return True if a run in ``state`` can resume as the same run (spec §12).

    Paused, cancelled and crashed runs resume; finished runs do not.
    """
    return state in {RunState.PAUSED, RunState.CANCELLED, RunState.CRASHED}


class RunLock:
    """One-active-run guard (spec §3)."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def acquire(self, task_id: int) -> bool:
        """Return True if the task has no active run (lock acquired)."""
        async with self._session_factory() as session:
            active_id = await session.scalar(
                select(TaskRun.id).where(
                    TaskRun.task_id == task_id,
                    TaskRun.status.not_in([state.value for state in TERMINAL_STATES]),
                )
            )
            return active_id is None


class RunManager:
    """Create and transition task_runs rows, and update counters."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        lock: RunLock | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._lock = lock or RunLock(session_factory)

    async def start(self, task_id: int) -> int:
        """Create a running task_runs row and return its id.

        The one-active-run invariant is enforced atomically by the
        ``uq_task_runs_active`` partial unique index; the pre-check below is a
        fast path that avoids a wasted insert, and any concurrent insert that
        slips past it is rejected by the index and surfaced as a conflict.
        """
        if not await self._lock.acquire(task_id):
            raise ValidationError(f"a run is already active for task {task_id}")
        try:
            async with self._session_factory() as session:
                run = TaskRun(task_id=task_id, status=RunState.RUNNING.value)
                session.add(run)
                await session.commit()
                await session.refresh(run)
                return run.id
        except IntegrityError as exc:
            raise ConflictError(f"a run is already active for task {task_id}") from exc

    async def finish(self, run_id: int) -> None:
        await self._transition(run_id, RunState.FINISHED)

    async def pause(self, run_id: int) -> None:
        await self._transition(run_id, RunState.PAUSED)

    async def cancel(self, run_id: int, stop_reason: str | None = None) -> None:
        await self._transition(run_id, RunState.CANCELLED, stop_reason)

    async def crash(self, run_id: int, stop_reason: str | None = None) -> None:
        # A run that is already terminal (e.g. cancelled by the user) must not
        # be transitioned again; a late crash attempt becomes a no-op so the
        # dispatcher never raises on an invalid transition.
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            if run is None:
                raise NotFoundError(f"run {run_id} not found")
            if RunState(run.status) in TERMINAL_STATES:
                return
        await self._transition(run_id, RunState.CRASHED, stop_reason)

    async def resume(self, run_id: int) -> None:
        """Resume a paused/cancelled/crashed run as the same run (finished refuses)."""
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            if run is None:
                raise NotFoundError(f"run {run_id} not found")
            state = RunState(run.status)
            if state is RunState.RUNNING:
                raise ConflictError("run is already running")
            if state is RunState.FINISHED:
                raise ConflictError("finished run cannot resume")
            run.status = RunState.RUNNING.value
            run.finished_at = None
            try:
                await session.commit()
            except IntegrityError as exc:
                raise ConflictError("a run is already active for this task") from exc

    async def reconcile_runs(self) -> int:
        """Mark interrupted (running/paused) runs as crashed after a restart.

        A backend death while a run was active leaves its row ``running`` or
        ``paused`` forever; reconcile them to ``crashed`` (resumable) so the
        one-active-run lock is released and the run can be resumed.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                update(TaskRun)
                .where(TaskRun.status.in_([RunState.RUNNING.value, RunState.PAUSED.value]))
                .values(
                    status=RunState.CRASHED.value,
                    stop_reason="interrupted by backend restart",
                    finished_at=utc_now(),
                )
            )
            await session.commit()
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def increment(self, run_id: int, field: str) -> None:
        if field not in _COUNTER_COLUMNS:
            raise ValidationError(f"unknown counter: {field}")
        column = _COUNTER_COLUMNS[field]
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            if run is None:
                raise NotFoundError(f"run {run_id} not found")
            setattr(run, column, getattr(run, column) + 1)
            await session.commit()

    async def _transition(self, run_id: int, to: RunState, stop_reason: str | None = None) -> None:
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            if run is None:
                raise NotFoundError(f"run {run_id} not found")
            from_ = RunState(run.status)
            if not can_transition(from_, to):
                raise ValidationError(f"invalid run transition: {from_.value} -> {to.value}")
            run.status = to.value
            if stop_reason is not None:
                run.stop_reason = stop_reason
            if to in TERMINAL_STATES:
                run.finished_at = utc_now()
            await session.commit()
