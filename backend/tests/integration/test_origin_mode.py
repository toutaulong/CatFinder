# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Backend packaged-origin mode: exact CORS + WS acceptance for http://tauri.localhost.

The runtime selects ONE exact allowed origin by mode (Vite vs packaged Tauri);
all other origins are rejected (default-deny).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from catfinder.app import create_app
from catfinder.core.runtime import TAURI_ORIGIN, VITE_ORIGIN


def _client_for_origin(runtime, origin: str) -> TestClient:
    runtime.origin = origin
    app = create_app(runtime)
    client = TestClient(app, base_url="http://127.0.0.1:49152")
    client.token = runtime.handshake.token  # type: ignore[attr-defined]
    return client


def test_tauri_origin_cors_preflight(runtime) -> None:
    client = _client_for_origin(runtime, TAURI_ORIGIN)
    with client:
        resp = client.options(
            "/health",
            headers={
                "Origin": TAURI_ORIGIN,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert resp.status_code == 200
        assert resp.headers["access-control-allow-origin"] == TAURI_ORIGIN


def test_tauri_origin_rejects_vite(runtime) -> None:
    client = _client_for_origin(runtime, TAURI_ORIGIN)
    with client:
        resp = client.options(
            "/health",
            headers={"Origin": VITE_ORIGIN, "Access-Control-Request-Method": "GET"},
        )
        assert resp.status_code == 400


def test_vite_origin_rejects_tauri(runtime) -> None:
    client = _client_for_origin(runtime, VITE_ORIGIN)
    with client:
        resp = client.options(
            "/health",
            headers={"Origin": TAURI_ORIGIN, "Access-Control-Request-Method": "GET"},
        )
        assert resp.status_code == 400


def test_tauri_origin_ws_handshake(runtime) -> None:
    client = _client_for_origin(runtime, TAURI_ORIGIN)
    with client:
        with client.websocket_connect(
            "/ws",
            subprotocols=["catfinder.v1"],
            headers={"host": "127.0.0.1:49152", "origin": TAURI_ORIGIN},
        ) as ws:
            ws.send_json({"type": "auth", "protocol_version": 1, "token": client.token})
            assert ws.receive_json()["type"] == "auth_ok"


def test_tauri_origin_ws_rejects_vite(runtime) -> None:
    from starlette.websockets import WebSocketDisconnect

    client = _client_for_origin(runtime, TAURI_ORIGIN)
    with client:
        try:
            with client.websocket_connect(
                "/ws",
                subprotocols=["catfinder.v1"],
                headers={"host": "127.0.0.1:49152", "origin": VITE_ORIGIN},
            ):
                pass
        except WebSocketDisconnect as exc:
            assert exc.code == 1008
            return
    raise AssertionError("expected the server to reject the wrong WebSocket origin")
