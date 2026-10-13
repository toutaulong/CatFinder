# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""CORS preflight and Host authority boundaries (I6-IPC-04, I6-IPC-05)."""

from __future__ import annotations

from tests.integration.conftest import auth_headers

_VITE_ORIGIN = "http://127.0.0.1:5173"


def test_cors_preflight_allows_exact_origin(client) -> None:
    resp = client.options(
        "/health",
        headers={
            "Origin": _VITE_ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == _VITE_ORIGIN


def test_cors_preflight_rejects_foreign_origin(client) -> None:
    resp = client.options(
        "/health",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 400


def test_cors_does_not_reflect_credentials(client) -> None:
    resp = client.options(
        "/health",
        headers={
            "Origin": _VITE_ORIGIN,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-credentials", "").lower() != "true"


def test_valid_authority_accepted(client) -> None:
    resp = client.get("/health", headers=auth_headers(client))
    assert resp.status_code == 200


def test_forged_authority_rejected(client) -> None:
    resp = client.get("/health", headers={**auth_headers(client), "Host": "evil.example.com"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "host_invalid"


def test_wrong_port_authority_rejected(client) -> None:
    resp = client.get("/health", headers={**auth_headers(client), "Host": "127.0.0.1:1"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "host_invalid"
