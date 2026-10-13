# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Authenticated /ws endpoint implementing the approved catfinder.v1 control/event protocol."""

from __future__ import annotations

import asyncio
import hmac
import json
import uuid
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from catfinder.core.event_broker import REPLAY_LIMIT, EventBroker, Subscription, project
from catfinder.core.runtime import RuntimeContext
from catfinder.db.models import TaskRun, utc_now

router = APIRouter()

SUBPROTOCOL = "catfinder.v1"
MAX_FRAME_BYTES = 64 * 1024

_AUTH_TIMEOUT = 5.0
_SUBSCRIBE_TIMEOUT = 10.0


class _FrameRejected(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    runtime: RuntimeContext = websocket.app.state.runtime
    if not _host_allowed(runtime, websocket.headers.get("host")):
        await websocket.close(code=1008)
        return
    if not _origin_allowed(runtime, websocket.headers.get("origin")):
        await websocket.close(code=1008)
        return
    if not _subprotocol_exact(websocket.headers.get("sec-websocket-protocol")):
        await websocket.close(code=1002)
        return
    await websocket.accept(subprotocol=SUBPROTOCOL)

    try:
        auth = await _receive(websocket, _AUTH_TIMEOUT)
    except _FrameRejected as exc:
        await websocket.close(code=exc.code)
        return
    if (
        auth is None
        or auth.get("type") != "auth"
        or auth.get("protocol_version") != 1
        or not isinstance(auth.get("token"), str)
        or not auth["token"]
    ):
        await websocket.close(code=1008)
        return
    if not hmac.compare_digest(auth["token"].encode(), runtime.handshake.token.encode()):
        await websocket.close(code=1008)
        return
    await websocket.send_json(
        {
            "type": "auth_ok",
            "protocol_version": 1,
            "connection_id": str(uuid.uuid4()),
            "authenticated_at": utc_now(),
        }
    )

    try:
        subscribe = await _receive(websocket, _SUBSCRIBE_TIMEOUT)
    except _FrameRejected as exc:
        await websocket.close(code=exc.code)
        return
    if subscribe is None or subscribe.get("type") != "subscribe_run":
        await websocket.close(code=1002)
        return
    run_id = subscribe.get("run_id")
    after_seq = subscribe.get("after_seq")
    if (
        not isinstance(run_id, int)
        or run_id <= 0
        or not isinstance(after_seq, int)
        or after_seq < 0
    ):
        await websocket.close(code=1002)
        return

    broker = runtime.broker
    if broker is None:
        await websocket.close(code=1011)
        return

    if not await _run_exists(runtime, run_id):
        await websocket.send_json(
            {
                "type": "control_error",
                "code": "subscription_invalid",
                "message": "run does not exist",
                "retryable": False,
            }
        )
        await websocket.close(code=1008)
        return

    subscription = await broker.subscribe(run_id)
    try:
        close_code = await _serve(websocket, broker, subscription, run_id, after_seq)
    except WebSocketDisconnect:
        close_code = None
    finally:
        broker.unsubscribe(subscription)
    if close_code is not None:
        try:
            await websocket.close(code=close_code)
        except RuntimeError:
            pass


async def _serve(
    websocket: WebSocket,
    broker: EventBroker,
    subscription: Subscription,
    run_id: int,
    after_seq: int,
) -> int | None:
    boundary = subscription.boundary
    from_seq = max(after_seq + 1, 1)

    if boundary - from_seq + 1 > REPLAY_LIMIT:
        await websocket.send_json(
            {
                "type": "gap_detected",
                "run_id": run_id,
                "requested_after_seq": after_seq,
                "earliest_available_seq": max(boundary - REPLAY_LIMIT + 1, 1),
                "current_seq": boundary,
            }
        )
        return None

    events = await broker.replay(run_id, from_seq)
    await websocket.send_json(
        {
            "type": "subscribed",
            "run_id": run_id,
            "requested_after_seq": after_seq,
            "replay_from_seq": from_seq if boundary >= from_seq else None,
            "replay_through_seq": boundary,
        }
    )
    replayed_finished = False
    for event in events:
        if event.seq <= boundary:
            await websocket.send_json(project(event))
            if event.kind == "run_finished":
                replayed_finished = True
    if replayed_finished:
        return 1000

    while True:
        get_task = asyncio.create_task(subscription.queue.get())
        overflow_task = asyncio.create_task(subscription.overflowed.wait())
        done, pending = await asyncio.wait(
            {get_task, overflow_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if subscription.overflowed.is_set():
            for task in pending:
                task.cancel()
            return 1008
        for task in pending:
            task.cancel()
        event = get_task.result()
        await websocket.send_json(project(event))
        if event.kind == "run_finished":
            return 1000


def _host_allowed(runtime: RuntimeContext, host: str | None) -> bool:
    return host == f"127.0.0.1:{runtime.handshake.port}"


def _origin_allowed(runtime: RuntimeContext, origin: str | None) -> bool:
    return origin == runtime.allowed_origin


def _subprotocol_exact(header: str | None) -> bool:
    if not header:
        return False
    return SUBPROTOCOL in {part.strip() for part in header.split(",")}


async def _run_exists(runtime: RuntimeContext, run_id: int) -> bool:
    async with runtime.session_factory() as session:
        return (await session.get(TaskRun, run_id)) is not None


async def _receive(websocket: WebSocket, timeout: float) -> dict[str, Any] | None:
    try:
        message = await asyncio.wait_for(websocket.receive(), timeout=timeout)
    except Exception:
        return None
    if message.get("type") != "websocket.receive":
        return None
    if "bytes" in message:
        raise _FrameRejected(1003)
    text = message.get("text")
    if text is None:
        return None
    if len(text.encode("utf-8")) > MAX_FRAME_BYTES:
        raise _FrameRejected(1009)
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None
