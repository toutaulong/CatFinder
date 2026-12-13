# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Background run dispatcher: build config from saved task state and run the pipeline."""

from __future__ import annotations

import asyncio
from typing import Literal, cast

from sqlalchemy import select

from catfinder import logging as catlogger
from catfinder.config import Config, TaskConfig
from catfinder.core.pipeline import Pipeline, RunCancelled
from catfinder.core.runs import RunManager
from catfinder.core.runtime import RuntimeContext
from catfinder.db.models import Article, Task
from catfinder.db.models import TaskConfig as TaskConfigRow
from catfinder.errors import NotFoundError

logger = catlogger.get_logger(__name__)


def _to_task_config(row: TaskConfigRow | None) -> TaskConfig:
    if row is None:
        return TaskConfig()
    return TaskConfig(
        profile=cast(Literal["literature_archive", "dataset_for_extraction"], row.profile),
        keyword_groups=row.keyword_groups or [],
        discovery_source_order=row.discovery_source_order or [],
        retrieval_source_order=row.retrieval_source_order or [],
        weight_age=row.weight_age,
        weight_metric=row.weight_metric,
        weight_citations=row.weight_citations,
        delay_ms=row.delay_ms,
        limit_count=row.limit_count,
        dataset_export=row.dataset_export,
        export_scope=row.export_scope,
        storage_mode=cast(Literal["link", "copy", "move"], row.storage_mode),
        notes=row.notes,
    )


class RunDispatcher:
    """Owns API-started runs and executes the real pipeline in the background."""

    def __init__(self, runtime: RuntimeContext) -> None:
        self._runtime = runtime
        self._manager = RunManager(runtime.session_factory)
        self._tasks: dict[int, asyncio.Task[object]] = {}

    async def build_config(self, task_id: int) -> Config:
        async with self._runtime.session_factory() as session:
            task = await session.get(Task, task_id)
            if task is None:
                raise NotFoundError(f"task {task_id}")
            row = await session.scalar(
                select(TaskConfigRow).where(TaskConfigRow.task_id == task_id)
            )
        if self._runtime.config is None:
            raise NotFoundError("runtime configuration is not available")
        return Config(user=self._runtime.config.user, task=_to_task_config(row))

    def _pipeline(
        self, task_id: int, cfg: Config, *, target_article_ids: list[int] | None = None
    ) -> Pipeline:
        return Pipeline(
            task_id,
            cfg,
            self._runtime.session_factory,
            self._manager,
            str(self._runtime.engine.url),
            self._runtime.broker,
            target_article_ids=target_article_ids,
        )

    async def start(self, task_id: int) -> int:
        """Create the run (with one-active-run lock) and start stages in the background."""
        cfg = await self.build_config(task_id)
        pipeline = self._pipeline(task_id, cfg)
        run_id = await self._manager.start(task_id)
        if self._runtime.broker is not None:
            await self._runtime.broker.publish(run_id, "run_progress", {"stage": "started"})
        self._tasks[task_id] = asyncio.create_task(self._run(pipeline, task_id, run_id))
        return run_id

    async def retry(self, article_id: int) -> tuple[int, int]:
        """Create a same-task run targeted at one article; return (task_id, run_id)."""
        async with self._runtime.session_factory() as session:
            article = await session.get(Article, article_id)
            if article is None:
                raise NotFoundError(f"article {article_id}")
            task_id = article.task_id
        cfg = await self.build_config(task_id)
        pipeline = self._pipeline(task_id, cfg, target_article_ids=[article_id])
        run_id = await self._manager.start(task_id)
        if self._runtime.broker is not None:
            await self._runtime.broker.publish(run_id, "run_progress", {"stage": "started"})
        self._tasks[task_id] = asyncio.create_task(self._run(pipeline, task_id, run_id))
        return task_id, run_id

    async def resume(self, task_id: int, run_id: int) -> None:
        """Re-run stages for a run the route has already transitioned to running."""
        cfg = await self.build_config(task_id)
        pipeline = self._pipeline(task_id, cfg)
        self._tasks[task_id] = asyncio.create_task(self._run(pipeline, task_id, run_id))

    def is_active(self, task_id: int) -> bool:
        """Return True when a pipeline task is still running for this task."""
        return task_id in self._tasks

    async def _run(self, pipeline: Pipeline, task_id: int, run_id: int) -> None:
        try:
            await pipeline.run_stages(run_id)
        except RunCancelled:
            logger.info("run %s cancelled", run_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("run %s failed: %s", run_id, exc)
            try:
                await self._manager.crash(run_id, str(exc)[:255])
            except Exception:  # noqa: BLE001
                # The run may already be terminal (e.g. cancelled); a failed
                # crash transition must not kill the dispatcher task silently.
                logger.info("run %s already terminal; crash transition skipped", run_id)
        finally:
            self._tasks.pop(task_id, None)
