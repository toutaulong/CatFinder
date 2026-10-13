# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""WebSocket auth and subscribe handshake."""

from __future__ import annotations

from tests.integration.conftest import auth_headers

_ORIGIN = "http://127.0.0.1:5173"


def _ws_headers() -> dict[str, str]:
    # A fresh dict each call: Starlette's websocket_connect mutates the passed dict.
    return {"host": "127.0.0.1:49152", "origin": _ORIGIN}


def _create_run(client) -> int:
    task = client.post(
        "/tasks", headers=auth_headers(client), json={"name": "ws-task", "config": {}}
    ).json()
    return client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]


def test_ws_auth_and_subscribe(client) -> None:
    run_id = _create_run(client)
    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_json({"type": "auth", "protocol_version": 1, "token": client.token})
        auth_ok = ws.receive_json()
        assert auth_ok["type"] == "auth_ok"
        assert auth_ok["protocol_version"] == 1
        assert auth_ok["connection_id"]
        assert auth_ok["authenticated_at"]

        ws.send_json({"type": "subscribe_run", "run_id": run_id, "after_seq": 0})
        subscribed = ws.receive_json()
        assert subscribed["type"] == "subscribed"
        assert subscribed["run_id"] == run_id
        assert subscribed["requested_after_seq"] == 0
        assert "replay_from_seq" in subscribed
        assert "replay_through_seq" in subscribed


def test_ws_wrong_token_closes(client) -> None:
    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_json({"type": "auth", "protocol_version": 1, "token": "wrong"})
        try:
            ws.receive_json()
        except Exception:
            return
    raise AssertionError("expected the server to close the connection")


def test_ws_missing_subprotocol_rejected(client) -> None:
    from starlette.websockets import WebSocketDisconnect

    try:
        with client.websocket_connect("/ws", headers=_ws_headers()):
            pass
    except WebSocketDisconnect as exc:
        assert exc.code == 1002
        return
    raise AssertionError("expected the server to close for a missing subprotocol")


def test_ws_substring_subprotocol_rejected(client) -> None:
    from starlette.websockets import WebSocketDisconnect

    try:
        with client.websocket_connect("/ws", subprotocols=["xcatfinder.v1"], headers=_ws_headers()):
            pass
    except WebSocketDisconnect as exc:
        assert exc.code == 1002
        return
    raise AssertionError("expected the server to reject a substring subprotocol")


def test_ws_nonexistent_run_control_error(client) -> None:
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_json({"type": "auth", "protocol_version": 1, "token": client.token})
        assert ws.receive_json()["type"] == "auth_ok"
        ws.send_json({"type": "subscribe_run", "run_id": 999999, "after_seq": 0})
        frame = ws.receive_json()
        assert frame["type"] == "control_error"
        assert frame["code"] == "subscription_invalid"
        try:
            ws.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code == 1008
            return
    raise AssertionError("expected the server to close after subscription_invalid")


def test_ws_binary_frame_rejected(client) -> None:
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_bytes(b"\x00\x01")
        try:
            ws.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code == 1003
            return
    raise AssertionError("expected close 1003 for a binary frame")


def test_ws_oversized_frame_rejected(client) -> None:
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_text("x" * (64 * 1024 + 1))
        try:
            ws.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code == 1009
            return
    raise AssertionError("expected close 1009 for an oversized frame")


class _FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict[str, object]] = []
        self.close_code: int | None = None

    async def send_json(self, data: dict[str, object]) -> None:
        self.sent.append(data)

    async def close(self, code: int | None = None) -> None:
        self.close_code = code


async def _seed_run(session_factory) -> int:
    from catfinder.db.models import Task, TaskRun

    async with session_factory() as session:
        task = Task(name="ws")
        session.add(task)
        await session.flush()
        run = TaskRun(task_id=task.id, status="running")
        session.add(run)
        await session.commit()
        return run.id


async def test_serve_final_normal_close(tmp_path) -> None:
    """A replayed run_finished closes the socket normally (code 1000)."""
    from catfinder.api.ws import _serve
    from catfinder.core.event_broker import EventBroker
    from catfinder.db.ddl import migrate
    from catfinder.db.session import create_engine, create_sessionmaker

    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)
    await broker.publish(run_id, "run_finished", {"state": "finished"})

    subscription = await broker.subscribe(run_id)
    ws = _FakeWebSocket()
    close_code = await _serve(ws, broker, subscription, run_id, after_seq=0)
    broker.unsubscribe(subscription)
    await engine.dispose()

    assert close_code == 1000
    assert any(frame["type"] == "run_finished" for frame in ws.sent)


async def test_serve_slow_consumer_overflow(tmp_path) -> None:
    """A full subscription queue triggers an overflow close (code 1008)."""
    from catfinder.api.ws import _serve
    from catfinder.core.event_broker import QUEUE_SIZE, EventBroker
    from catfinder.db.ddl import migrate
    from catfinder.db.session import create_engine, create_sessionmaker

    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    broker = EventBroker(session_factory)
    run_id = await _seed_run(session_factory)

    subscription = await broker.subscribe(run_id)
    for _ in range(QUEUE_SIZE):
        subscription.queue.put_nowait(None)  # type: ignore[arg-type]
    await broker.publish(run_id, "log_line", {"message": "overflow"})

    ws = _FakeWebSocket()
    close_code = await _serve(ws, broker, subscription, run_id, after_seq=0)
    broker.unsubscribe(subscription)
    await engine.dispose()

    assert close_code == 1008
