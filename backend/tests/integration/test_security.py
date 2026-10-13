# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Security acceptance (Gate 13): Host/Origin/auth/subprotocol/frame boundaries."""

from __future__ import annotations

from starlette.websockets import WebSocketDisconnect


def _ws_headers(**extra: str) -> dict[str, str]:
    # A fresh dict each call: Starlette's websocket_connect mutates the passed dict.
    return {"host": "127.0.0.1:49152", "origin": "http://127.0.0.1:5173", **extra}


def test_ws_wrong_origin_rejected(client) -> None:
    try:
        with client.websocket_connect(
            "/ws",
            subprotocols=["catfinder.v1"],
            headers=_ws_headers(origin="http://evil.example"),
        ):
            pass
    except WebSocketDisconnect as exc:
        assert exc.code == 1008
        return
    raise AssertionError("expected a wrong Origin to be rejected")


def test_ws_missing_protocol_version_rejected(client) -> None:
    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_json({"type": "auth", "token": client.token})
        try:
            ws.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code == 1008
            return
    raise AssertionError("expected a missing protocol_version to be rejected")


def test_ws_oversized_frame_rejected(client) -> None:
    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_text("x" * (64 * 1024 + 1))
        try:
            ws.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code == 1009
            return
    raise AssertionError("expected an oversized frame to be rejected")


def test_ws_binary_frame_rejected(client) -> None:
    with client.websocket_connect(
        "/ws", subprotocols=["catfinder.v1"], headers=_ws_headers()
    ) as ws:
        ws.send_bytes(b"\x00\x01\x02")
        try:
            ws.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code == 1003
            return
    raise AssertionError("expected a binary frame to be rejected")
