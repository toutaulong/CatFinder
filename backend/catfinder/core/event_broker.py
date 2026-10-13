# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""In-process run-event broker with per-run contiguous sequence and bounded replay."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catfinder.db.models import RunEvent

if TYPE_CHECKING:
    from catfinder.api.contracts import ArticleResponse

REPLAY_LIMIT = 10_000
QUEUE_SIZE = 1_000


@dataclass
class Subscription:
    """A live subscription: a bounded queue plus the atomic replay boundary."""

    run_id: int
    boundary: int
    queue: asyncio.Queue[RunEvent] = field(default_factory=asyncio.Queue)
    overflowed: asyncio.Event = field(default_factory=asyncio.Event)


class EventBroker:
    """Persist run events with a contiguous per-run sequence and fan out to subscribers."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._subscribers: dict[int, set[asyncio.Queue[RunEvent]]] = {}
        self._overflowed: dict[int, dict[asyncio.Queue[RunEvent], Subscription]] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    def _lock(self, run_id: int) -> asyncio.Lock:
        lock = self._locks.get(run_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[run_id] = lock
        return lock

    async def publish(
        self, run_id: int, kind: str, payload: dict[str, object] | None = None
    ) -> RunEvent:
        """Atomically allocate ``(run_id, seq)``, persist, and broadcast the event."""
        lock = self._lock(run_id)
        async with lock:
            async with self._session_factory() as session:
                max_seq = (
                    await session.scalar(
                        select(func.max(RunEvent.seq)).where(RunEvent.run_id == run_id)
                    )
                ) or 0
                event = RunEvent(run_id=run_id, seq=max_seq + 1, kind=kind, payload=payload)
                session.add(event)
                await session.commit()
                await session.refresh(event)
                await self._prune(session, run_id, event.seq)
            # Broadcast under the same lock so subscribe() cannot miss an event.
            for queue in list(self._subscribers.get(run_id, ())):
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    self._subscribers.get(run_id, set()).discard(queue)
                    await self._signal_overflow(run_id, queue)
        return event

    async def _prune(self, session: AsyncSession, run_id: int, seq: int) -> None:
        """Keep only the latest REPLAY_LIMIT events per run."""
        cutoff = seq - REPLAY_LIMIT
        if cutoff > 0:
            await session.execute(
                delete(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq <= cutoff)
            )
            await session.commit()

    async def _signal_overflow(self, run_id: int, queue: asyncio.Queue[RunEvent]) -> None:
        sub = self._overflowed.get(run_id, {}).get(queue)
        if sub is not None:
            sub.overflowed.set()

    async def current_seq(self, run_id: int) -> int:
        async with self._session_factory() as session:
            return (
                await session.scalar(
                    select(func.max(RunEvent.seq)).where(RunEvent.run_id == run_id)
                )
            ) or 0

    async def replay(
        self, run_id: int, from_seq: int, *, limit: int = REPLAY_LIMIT
    ) -> list[RunEvent]:
        async with self._session_factory() as session:
            return list(
                await session.scalars(
                    select(RunEvent)
                    .where(RunEvent.run_id == run_id, RunEvent.seq >= from_seq)
                    .order_by(RunEvent.seq)
                    .limit(limit)
                )
            )

    async def subscribe(self, run_id: int) -> Subscription:
        """Register for live events and capture the replay boundary atomically."""
        lock = self._lock(run_id)
        async with lock:
            queue: asyncio.Queue[RunEvent] = asyncio.Queue(maxsize=QUEUE_SIZE)
            self._subscribers.setdefault(run_id, set()).add(queue)
            subscription = Subscription(run_id=run_id, boundary=0, queue=queue)
            self._overflowed.setdefault(run_id, {})[queue] = subscription
            subscription.boundary = await self.current_seq(run_id)
            return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        subscribers = self._subscribers.get(subscription.run_id)
        if subscribers is not None:
            subscribers.discard(subscription.queue)
            if not subscribers:
                self._subscribers.pop(subscription.run_id, None)
        overflowed = self._overflowed.get(subscription.run_id)
        if overflowed is not None:
            overflowed.pop(subscription.queue, None)
            if not overflowed:
                self._overflowed.pop(subscription.run_id, None)


def project(event: RunEvent) -> dict[str, object]:
    """Project a RunEvent to its discriminated wire frame (envelope + typed payload)."""
    from catfinder.api.contracts import (
        ArticleUpdatedEvent,
        ArticleUpdatedPayload,
        ErrorDetail,
        ErrorEvent,
        ErrorPayload,
        LogEntry,
        LogLineEvent,
        QueueChangedEvent,
        QueueChangedPayload,
        RunCounters,
        RunEstimate,
        RunFinishedEvent,
        RunFinishedPayload,
        RunProgressEvent,
        RunProgressPayload,
        RunStorageSummary,
        SourceStatusEvent,
        SourceStatusResponse,
    )

    payload = event.payload or {}
    run_id = event.run_id
    seq = event.seq
    ts = event.created_at
    kind = event.kind

    frame: BaseModel
    if kind == "run_progress":
        frame = RunProgressEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=RunProgressPayload(
                state=str(payload.get("state", "running")),
                stage=_str_or_none(payload.get("stage")),
                counters=RunCounters(
                    discovered=_int_or_zero(payload.get("discovered")),
                    scored=_int_or_zero(payload.get("scored")),
                    downloaded=_int_or_zero(payload.get("downloaded")),
                    failed=_int_or_zero(payload.get("failed")),
                ),
                estimate=RunEstimate(label=str(payload.get("estimate", ""))),
                storage=RunStorageSummary(mode=str(payload.get("storage", "link"))),
            ),
        )
    elif kind == "article_updated":
        frame = ArticleUpdatedEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=ArticleUpdatedPayload(
                change=str(payload.get("change", "discovered")),
                article=_article_projection(payload.get("article")),
            ),
        )
    elif kind == "source_status":
        frame = SourceStatusEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=SourceStatusResponse(
                source_id=str(payload.get("source_id", "")),
                state=str(payload.get("state", "")),
                message=_str_or_none(payload.get("reason")),
            ),
        )
    elif kind == "log_line":
        frame = LogLineEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=LogEntry(
                level=str(payload.get("level", "info")),
                message=str(payload.get("message", "")),
                timestamp=ts,
            ),
        )
    elif kind == "queue_changed":
        frame = QueueChangedEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=QueueChangedPayload(
                remaining_count=_int_or_zero(payload.get("remaining_count", payload.get("count"))),
                delta=_int_or_zero(payload.get("delta")),
                article_id=_int_or_none(payload.get("article_id")),
                group=_str_or_none(payload.get("group")),
                reason_code=_str_or_none(payload.get("reason_code")),
            ),
        )
    elif kind == "run_finished":
        frame = RunFinishedEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=RunFinishedPayload(
                state=str(payload.get("state", "finished")),
                stop_reason_code=_str_or_none(payload.get("stop_reason_code")),
                stop_reason=_str_or_none(payload.get("stop_reason")),
                counters=RunCounters(
                    discovered=_int_or_zero(payload.get("discovered")),
                    scored=_int_or_zero(payload.get("scored")),
                    downloaded=_int_or_zero(payload.get("downloaded")),
                    failed=_int_or_zero(payload.get("failed")),
                ),
                finished_at=ts,
                resumable=bool(payload.get("resumable", False)),
            ),
        )
    elif kind == "error":
        frame = ErrorEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=ErrorPayload(
                error=ErrorDetail(
                    code=str(payload.get("code", "internal_error")),
                    message=str(payload.get("message", "")),
                ),
                scope=str(payload.get("scope", "run")),
                source_id=_str_or_none(payload.get("source_id")),
                article_id=_int_or_none(payload.get("article_id")),
                fatal=bool(payload.get("fatal", True)),
            ),
        )
    else:
        frame = ErrorEvent(
            run_id=run_id,
            seq=seq,
            ts=ts,
            payload=ErrorPayload(
                error=ErrorDetail(code="unknown_event", message="unknown event type"),
                scope="run",
                fatal=False,
            ),
        )
    return frame.model_dump(mode="json", exclude_none=True)


def _article_projection(raw: object) -> ArticleResponse:
    from catfinder.api.contracts import ArticleResponse

    if isinstance(raw, ArticleResponse):
        return raw
    if isinstance(raw, dict):
        return ArticleResponse.model_validate(raw)
    raise ValueError("article_updated payload missing article projection")


def _str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _int_or_zero(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
