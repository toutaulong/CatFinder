# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Route-wide auth matrix (I6-IPC-03): every HTTP route is default-deny."""

from __future__ import annotations

from tests.integration.conftest import auth_headers

# (method, path) for every public HTTP operation; path params use placeholder ids.
ROUTES = [
    ("GET", "/articles"),
    ("POST", "/articles/1/attach"),
    ("POST", "/articles/1/retry"),
    ("POST", "/catalogue/import"),
    ("POST", "/catalogue/refresh"),
    ("GET", "/datasets"),
    ("POST", "/datasets/name/export"),
    ("POST", "/datasets/name/verify"),
    ("GET", "/diagnostics"),
    ("GET", "/diagnostics/text"),
    ("GET", "/exports/name"),
    ("GET", "/health"),
    ("POST", "/network/self-test"),
    ("GET", "/operations/op"),
    ("GET", "/presets"),
    ("POST", "/presets"),
    ("PATCH", "/presets/1"),
    ("DELETE", "/presets/1"),
    ("GET", "/review"),
    ("POST", "/review/match-file"),
    ("POST", "/review/1/resolve"),
    ("POST", "/review/1/skip"),
    ("GET", "/runs/1"),
    ("POST", "/runs/1/cancel"),
    ("POST", "/runs/1/pause"),
    ("POST", "/runs/1/resume"),
    ("GET", "/runs/1/snapshot"),
    ("GET", "/settings"),
    ("PATCH", "/settings"),
    ("GET", "/sources/rate-limits"),
    ("GET", "/sources/status"),
    ("GET", "/tasks"),
    ("POST", "/tasks"),
    ("GET", "/tasks/1"),
    ("PATCH", "/tasks/1"),
    ("POST", "/tasks/1/runs"),
]


def test_every_route_rejects_missing_bearer(client) -> None:
    for method, path in ROUTES:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} -> {resp.status_code}"


def test_every_route_rejects_wrong_bearer(client) -> None:
    for method, path in ROUTES:
        resp = client.request(method, path, headers={"Authorization": "Bearer wrong"})
        assert resp.status_code == 401, f"{method} {path} -> {resp.status_code}"


def test_every_route_accepts_valid_bearer_past_auth(client) -> None:
    # A valid bearer should never yield 401 (the handler may 4xx for other reasons).
    for method, path in ROUTES:
        resp = client.request(method, path, headers=auth_headers(client))
        assert resp.status_code != 401, f"{method} {path} -> 401 despite valid bearer"
