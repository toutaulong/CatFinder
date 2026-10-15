# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Task CRUD and run-start routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select

from catfinder.api.contracts import (
    PageMeta,
    RunListResponse,
    RunResponse,
    TaskConfigSnapshot,
    TaskCreate,
    TaskListResponse,
    TaskResponse,
    TaskUpdate,
)
from catfinder.api.dependencies import SessionDep, get_runtime, require_auth
from catfinder.api.serializers import run_to_response, task_to_response
from catfinder.db.models import Task, TaskConfig, TaskRun
from catfinder.errors import (
    ConflictError,
    NameConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)

router = APIRouter(prefix="/tasks", dependencies=[Depends(require_auth)])


def _check_task_name(name: str) -> None:
    """Reject task names that could be used as filesystem path segments."""
    from catfinder.storage.paths import PathSafetyError, assert_valid_task_name

    try:
        assert_valid_task_name(name)
    except PathSafetyError as exc:
        raise ValidationError(exc.message) from exc


def _config_row(task_id: int, snapshot: TaskConfigSnapshot) -> TaskConfig:
    return TaskConfig(
        task_id=task_id,
        profile=snapshot.profile,
        keyword_groups=snapshot.keyword_groups,
        discovery_source_order=snapshot.discovery_source_order,
        retrieval_source_order=snapshot.retrieval_source_order,
        weight_age=snapshot.weight_age,
        weight_metric=snapshot.weight_metric,
        weight_citations=snapshot.weight_citations,
        delay_ms=snapshot.delay_ms,
        limit_count=snapshot.limit_count,
        dataset_export=snapshot.dataset_export,
        export_scope=snapshot.export_scope,
        storage_mode=snapshot.storage_mode,
        notes=snapshot.notes,
    )


@router.post("", response_model=TaskResponse, status_code=201, operation_id="createTask")
async def create_task(body: TaskCreate, session: SessionDep) -> TaskResponse:
    _check_task_name(body.name)
    existing = await session.scalar(select(Task.id).where(Task.name == body.name))
    if existing is not None:
        raise NameConflictError(f"task {body.name!r} already exists")
    task = Task(name=body.name)
    session.add(task)
    await session.flush()
    config_row = _config_row(task.id, body.config)
    session.add(config_row)
    await session.commit()
    await session.refresh(task)
    return task_to_response(task, config_row)


@router.get("", response_model=TaskListResponse, operation_id="listTasks")
async def list_tasks(
    session: SessionDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
) -> TaskListResponse:
    total = await session.scalar(select(func.count(Task.id))) or 0
    tasks = list(
        await session.scalars(
            select(Task).order_by(Task.id).offset((page - 1) * page_size).limit(page_size)
        )
    )
    items = []
    for task in tasks:
        config = await session.scalar(select(TaskConfig).where(TaskConfig.task_id == task.id))
        items.append(task_to_response(task, config))
    return TaskListResponse(items=items, meta=_meta(page, page_size, total))


@router.get("/{task_id}", response_model=TaskResponse, operation_id="getTask")
async def get_task(task_id: int, session: SessionDep) -> TaskResponse:
    task = await session.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"task {task_id}")
    config = await session.scalar(select(TaskConfig).where(TaskConfig.task_id == task_id))
    return task_to_response(task, config)


@router.patch("/{task_id}", response_model=TaskResponse, operation_id="patchTask")
async def patch_task(task_id: int, body: TaskUpdate, session: SessionDep) -> TaskResponse:
    task = await session.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"task {task_id}")
    if body.name is not None:
        _check_task_name(body.name)
        duplicate = await session.scalar(
            select(Task.id).where(Task.name == body.name, Task.id != task_id)
        )
        if duplicate is not None:
            raise NameConflictError(f"task {body.name!r} already exists")
        task.name = body.name
    config = await session.scalar(select(TaskConfig).where(TaskConfig.task_id == task_id))
    snapshot = body.config
    if snapshot is not None:
        if config is None:
            config = _config_row(task_id, snapshot)
            session.add(config)
        else:
            for key in (
                "profile",
                "keyword_groups",
                "discovery_source_order",
                "retrieval_source_order",
                "weight_age",
                "weight_metric",
                "weight_citations",
                "delay_ms",
                "limit_count",
                "dataset_export",
                "export_scope",
                "storage_mode",
                "notes",
            ):
                setattr(config, key, getattr(snapshot, key))
    await session.commit()
    await session.refresh(task)
    return task_to_response(task, config)


@router.post(
    "/{task_id}/runs", response_model=RunResponse, status_code=201, operation_id="startRun"
)
async def start_run(task_id: int, request: Request) -> RunResponse:
    """Start the real pipeline from the task's saved configuration (no ad hoc body)."""
    runtime = get_runtime(request)
    dispatcher = runtime.dispatcher
    if dispatcher is None:
        raise ServiceUnavailableError("run dispatcher is not available")
    try:
        run_id = await dispatcher.start(task_id)
    except NotFoundError:
        raise
    except ValidationError as exc:
        raise ConflictError(str(exc)) from exc
    async with runtime.session_factory() as session:
        run = await session.get(TaskRun, run_id)
        if run is None:
            raise NotFoundError(f"run {run_id}")
        return run_to_response(run)


@router.get("/{task_id}/runs", response_model=RunListResponse, operation_id="listRuns")
async def list_runs(task_id: int, session: SessionDep) -> RunListResponse:
    task = await session.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"task {task_id}")
    runs = list(
        await session.scalars(
            select(TaskRun).where(TaskRun.task_id == task_id).order_by(TaskRun.id.desc())
        )
    )
    items = [run_to_response(run) for run in runs]
    return RunListResponse(items=items, meta=_meta(1, len(items), len(items)))


def _meta(page: int, page_size: int, total: int) -> PageMeta:
    return PageMeta(
        page=page,
        page_size=page_size,
        total_items=total,
        total_pages=(total + page_size - 1) // page_size if total else 0,
    )
