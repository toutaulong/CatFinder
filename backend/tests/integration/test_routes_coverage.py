# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Direct route coverage for the previously unverified API endpoints (Gate 3)."""

from __future__ import annotations

import time

from tests.integration.conftest import auth_headers


def _create_task(client, name="t"):
    resp = client.post("/tasks", headers=auth_headers(client), json={"name": name, "config": {}})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _poll_operation(client, op_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    op = None
    while time.monotonic() < deadline:
        op = client.get(f"/operations/{op_id}", headers=auth_headers(client)).json()
        if op["state"] in ("succeeded", "failed", "cancelled"):
            return op
        time.sleep(0.02)
    return op or {}


def test_get_sources_status(client) -> None:
    resp = client.get("/sources/status", headers=auth_headers(client))
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["sources"], list)


def test_list_datasets_empty(client) -> None:
    resp = client.get("/datasets", headers=auth_headers(client))
    assert resp.status_code == 200
    assert resp.json()["items"] == []


def test_export_dataset_returns_202_operation(client) -> None:
    resp = client.post(
        "/datasets/test-dataset/export",
        headers=auth_headers(client),
        json={
            "scope": {"kind": "downloaded"},
            "source_task_ids": [],
            "mode": "link",
            "confirm_replace": False,
        },
    )
    assert resp.status_code == 202, resp.text
    op = _poll_operation(client, resp.json()["id"])
    assert op["state"] in ("succeeded", "failed")


def test_verify_dataset_returns_202_operation(client) -> None:
    resp = client.post("/datasets/test-dataset/verify", headers=auth_headers(client))
    assert resp.status_code == 202, resp.text
    op = _poll_operation(client, resp.json()["id"])
    assert op["state"] in ("succeeded", "failed")


def test_export_dataset_rejects_reserved_name(client) -> None:
    resp = client.post(
        "/datasets/con/export",
        headers=auth_headers(client),
        json={"scope": {"kind": "downloaded"}, "source_task_ids": [], "mode": "link"},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_download_export_not_found(client) -> None:
    resp = client.get("/exports/missing", headers=auth_headers(client), params={"task_id": 1})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_get_diagnostics_streams_zip(client) -> None:
    resp = client.get("/diagnostics", headers=auth_headers(client))
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/zip")


def test_get_diagnostics_text_redacted(client) -> None:
    resp = client.get("/diagnostics/text", headers=auth_headers(client))
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/plain")
    assert "[Credentials & email]" in resp.text
    assert "[Recent runs]" in resp.text


def test_patch_task_name(client) -> None:
    task = _create_task(client, "rename-me")
    resp = client.patch(
        f"/tasks/{task['id']}", headers=auth_headers(client), json={"name": "renamed"}
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "renamed"


def test_patch_task_missing(client) -> None:
    resp = client.patch("/tasks/99999", headers=auth_headers(client), json={"name": "x"})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_patch_task_name_conflict(client) -> None:
    _create_task(client, "a")
    b = _create_task(client, "b")
    resp = client.patch(f"/tasks/{b['id']}", headers=auth_headers(client), json={"name": "a"})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "name_conflict"


def test_get_run(client) -> None:
    task = _create_task(client)
    run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]
    resp = client.get(f"/runs/{run_id}", headers=auth_headers(client))
    assert resp.status_code == 200
    assert resp.json()["id"] == run_id


def test_get_run_missing(client) -> None:
    resp = client.get("/runs/99999", headers=auth_headers(client))
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"
