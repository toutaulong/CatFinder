# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Default-deny auth: every application route including /health requires a bearer token."""

from __future__ import annotations

from tests.integration.conftest import auth_headers


def test_health_requires_token(client) -> None:
    assert client.get("/health").status_code == 401


def test_health_with_token(client) -> None:
    response = client.get("/health", headers=auth_headers(client))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["api_version"] == "1"
    assert body["started_at"]  # matches the launch handshake started_at
    assert response.headers["Cache-Control"] == "no-store"


def test_health_with_wrong_token(client) -> None:
    response = client.get("/health", headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "auth_invalid"


def test_invalid_host_rejected(client) -> None:
    response = client.get(
        "/health",
        headers={**auth_headers(client), "Host": "evil.example.com"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "host_invalid"


def test_unknown_route_is_default_denied(client) -> None:
    assert client.get("/tasks").status_code == 401
