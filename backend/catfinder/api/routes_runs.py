# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Run read/control and snapshot routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select

from catfinder.api.contracts import LogEntry, RunResponse, RunSnapshot
from catfinder.api.dependencies import SessionDep, get_runtime, require_auth
from catfinder.api.serializers import run_to_response
from catfinder.core.runs import RunManager, RunState
from catfinder.db.models import RunEvent, TaskRun
from catfinder.errors import NotFoundError

router = APIRouter(prefix="/runs", dependencies=[Depends(require_auth)])


async def _get_run(session: SessionDep, run_id: int) -> TaskRun:
    run = await session.get(TaskRun, run_id)
    if run is None:
        raise NotFoundError(f"run {run_id}")
    return run


@router.get("/{run_id}", response_model=RunResponse, operation_id="getRun")
async def get_run(run_id: int, session: SessionDep) -> RunResponse:
    return run_to_response(await _get_run(session, run_id))


@router.post("/{run_id}/pause", response_model=RunResponse, operation_id="pauseRun")
async def pause(run_id: int, request: Request) -> RunResponse:
    await RunManager(get_runtime(request).session_factory).pause(run_id)
    return await _reloaded(request, run_id)


@router.post("/{run_id}/cancel", response_model=RunResponse, operation_id="cancelRun")
async def cancel(run_id: int, request: Request) -> RunResponse:
    await RunManager(get_runtime(request).session_factory).cancel(run_id, "cancelled by user")
    return await _reloaded(request, run_id)


@router.post("/{run_id}/resume", response_model=RunResponse, operation_id="resumeRun")
async def resume(run_id: int, request: Request) -> RunResponse:
    runtime = get_runtime(request)
    manager = RunManager(runtime.session_factory)
    await manager.resume(run_id)  # validates + transitions to running
    # Spawn a fresh pipeline task only when the previous one has exited
    # (cancelled/crashed). For a paused run the live task resumes on its own at
    # the next checkpoint; spawning here would double-execute the pipeline.
    if runtime.dispatcher is not None:
        async with runtime.session_factory() as session:
            run = await session.get(TaskRun, run_id)
            task_id = run.task_id if run is not None else None
        if task_id is not None and not runtime.dispatcher.is_active(task_id):
            await runtime.dispatcher.resume(task_id, run_id)
    return await _reloaded(request, run_id)


@router.get("/{run_id}/snapshot", response_model=RunSnapshot, operation_id="getRunSnapshot")
async def snapshot(run_id: int, session: SessionDep) -> RunSnapshot:
    run = await _get_run(session, run_id)
    last_seq = (
        await session.scalar(select(func.max(RunEvent.seq)).where(RunEvent.run_id == run_id))
    ) or 0
    events = list(
        await session.scalars(
            select(RunEvent)
            .where(RunEvent.run_id == run_id, RunEvent.kind == "log_line")
            .order_by(RunEvent.seq.desc())
            .limit(200)
        )
    )
    log_entries = [
        LogEntry(level="info", message=_log_message(event), timestamp=event.created_at)
        for event in reversed(events)
    ]
    return RunSnapshot(
        run=run_to_response(run, stage=RunState(run.status).value),
        last_seq=int(last_seq),
        log_entries=log_entries,
    )


def _log_message(event: RunEvent) -> str:
    payload = event.payload or {}
    message = payload.get("message")
    return str(message) if message is not None else event.kind


async def _reloaded(request: Request, run_id: int) -> RunResponse:
    async with get_runtime(request).session_factory() as session:
        run = await session.get(TaskRun, run_id)
        if run is None:
            raise NotFoundError(f"run {run_id}")
        return run_to_response(run, stage=RunState(run.status).value)
