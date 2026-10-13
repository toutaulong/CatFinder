# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Durable long-running maintenance operations (Iteration 6)."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catfinder.db.models import Operation, utc_now
from catfinder.errors import CatfinderError, NotFoundError

STATE_QUEUED = "queued"
STATE_RUNNING = "running"
STATE_SUCCEEDED = "succeeded"
STATE_FAILED = "failed"
STATE_CANCELLED = "cancelled"


class Operations:
    """Persisted operation store: create, poll, cancel, and restart reconciliation."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(
        self, op_type: str, target: str, *, progress: dict[str, object] | None = None
    ) -> Operation:
        operation = Operation(
            id=str(uuid.uuid4()),
            type=op_type,
            state=STATE_QUEUED,
            target=target,
            progress=progress,
            created_at=utc_now(),
        )
        async with self._session_factory() as session:
            session.add(operation)
            await session.commit()
        return operation

    async def get(self, operation_id: str) -> Operation:
        async with self._session_factory() as session:
            operation = await session.get(Operation, operation_id)
        if operation is None:
            raise NotFoundError(f"operation {operation_id}")
        return operation

    async def mark_running(self, operation_id: str) -> Operation:
        return await self._patch(operation_id, state=STATE_RUNNING, started_at=utc_now())

    async def mark_succeeded(self, operation_id: str, result: dict[str, object]) -> Operation:
        return await self._patch(
            operation_id,
            state=STATE_SUCCEEDED,
            result=result,
            finished_at=utc_now(),
        )

    async def mark_failed(self, operation_id: str, error: dict[str, object]) -> Operation:
        return await self._patch(
            operation_id,
            state=STATE_FAILED,
            error=error,
            finished_at=utc_now(),
        )

    async def cancel(self, operation_id: str) -> Operation:
        return await self._patch(
            operation_id,
            state=STATE_CANCELLED,
            finished_at=utc_now(),
        )

    async def update_progress(self, operation_id: str, progress: dict[str, object]) -> Operation:
        return await self._patch(operation_id, progress=progress)

    async def reconcile(self) -> int:
        """Mark every operation left ``running`` across a restart as failed."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(Operation).where(Operation.state == STATE_RUNNING)
            )
            running = list(result.scalars())
            for operation in running:
                operation.state = STATE_FAILED
                operation.finished_at = utc_now()
                operation.error = {
                    "code": "interrupted",
                    "message": "operation interrupted by backend restart",
                }
            await session.commit()
            return len(running)

    async def run(
        self, operation_id: str, coro: Callable[[], Awaitable[dict[str, object]]]
    ) -> None:
        """Run ``coro`` (returning a result dict), updating the operation state."""
        await self.mark_running(operation_id)
        try:
            result = await coro()
        except CatfinderError as exc:
            await self.mark_failed(operation_id, {"code": exc.code, "message": exc.message})
        except Exception:
            await self.mark_failed(
                operation_id, {"code": "internal_error", "message": "operation failed"}
            )
        else:
            await self.mark_succeeded(operation_id, result)

    async def _patch(self, operation_id: str, **fields: Any) -> Operation:
        async with self._session_factory() as session:
            operation = await session.get(Operation, operation_id)
            if operation is None:
                raise NotFoundError(f"operation {operation_id}")
            for key, value in fields.items():
                setattr(operation, key, value)
            await session.commit()
            return operation
