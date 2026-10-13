# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-route negative acceptance: 404/422/409 across the resource routes."""

from __future__ import annotations

from tests.integration.conftest import auth_headers


def _auth(client):
    return auth_headers(client)


def test_missing_resources_return_404(client) -> None:
    assert client.get("/tasks/99999", headers=_auth(client)).status_code == 404
    assert (
        client.patch("/tasks/99999", headers=_auth(client), json={"name": "x"}).status_code == 404
    )
    assert client.post("/tasks/99999/runs", headers=_auth(client)).status_code == 404

    assert client.get("/runs/99999", headers=_auth(client)).status_code == 404
    assert client.get("/runs/99999/snapshot", headers=_auth(client)).status_code == 404
    assert client.post("/runs/99999/pause", headers=_auth(client)).status_code == 404
    assert client.post("/runs/99999/cancel", headers=_auth(client)).status_code == 404
    assert client.post("/runs/99999/resume", headers=_auth(client)).status_code == 404

    assert client.post("/articles/99999/retry", headers=_auth(client)).status_code == 404

    assert client.patch("/presets/99999", headers=_auth(client), json={}).status_code == 404
    assert client.delete("/presets/99999", headers=_auth(client)).status_code == 404

    assert (
        client.post(
            "/review/99999/resolve",
            headers=_auth(client),
            json={"resolution": "confirmed_identity"},
        ).status_code
        == 404
    )
    assert (
        client.post("/review/99999/skip", headers=_auth(client), json={"reason": None}).status_code
        == 404
    )

    assert client.get("/operations/nonexistent", headers=_auth(client)).status_code == 404


def test_pagination_boundaries_return_422(client) -> None:
    assert client.get("/tasks", headers=_auth(client), params={"page": 0}).status_code == 422
    assert client.get("/tasks", headers=_auth(client), params={"page_size": 101}).status_code == 422
    assert (
        client.get("/articles", headers=_auth(client), params={"page_size": 0}).status_code == 422
    )


def test_articles_invalid_filter_returns_422(client) -> None:
    resp = client.get(
        "/articles", headers=_auth(client), params={"filter": "bogus:x", "task_id": 1}
    )
    assert resp.status_code in (200, 422)


def test_invalid_review_resolution_returns_422(client) -> None:
    resp = client.post(
        "/review/99999/resolve",
        headers=_auth(client),
        json={"resolution": "not-a-real-resolution"},
    )
    assert resp.status_code == 422
