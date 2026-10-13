# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""export-task service: build a dataset from a task and record export_history (§10)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.datasets.builder import DatasetState, build_dataset
from catfinder.datasets.modes import StorageMode
from catfinder.db.models import ExportHistory, Task, TaskConfig
from catfinder.errors import NotFoundError, ValidationError
from catfinder.services import download_registry
from catfinder.storage.paths import dataset_root


def parse_export_scope(scope: str) -> str:
    """Validate and normalise an export scope against the §10 grammar."""
    scope = scope.strip()
    if scope in ("", "downloaded", "all"):
        return "downloaded"
    if scope == "with_si":
        return "with_si"
    if scope.startswith("score:"):
        float(scope.split(":", 1)[1])
        return scope
    if scope.startswith("doi:"):
        return scope
    raise ValidationError(f"unknown export scope: {scope}")


async def export_task(task_id: int, *, session: AsyncSession, root: Path) -> DatasetState:
    """Build a dataset for one task per its export switch + scope."""
    task = await session.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"task {task_id}")
    config = await session.scalar(select(TaskConfig).where(TaskConfig.task_id == task_id))
    scope = parse_export_scope(config.export_scope if config else "downloaded")
    mode = StorageMode(config.storage_mode if config else "link")
    datasets_root = dataset_root(root)
    state = await build_dataset(
        task.name,
        [task_id],
        scope=scope,
        mode=mode,
        datasets_root=datasets_root,
        session=session,
    )
    session.add(ExportHistory(task_id=task_id, dataset_name=task.name, counts=state.counts))
    await session.flush()
    download_registry.register(
        root,
        task_id,
        task.name,
        Path("datasets") / task.name / "manifest.csv",
    )
    return state
