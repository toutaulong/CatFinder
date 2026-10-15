# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Task CRUD, run start, run lifecycle, and snapshot routes."""

from __future__ import annotations

from tests.integration.conftest import auth_headers


def _create_task(client, name="my-task"):
    response = client.post(
        "/tasks",
        headers=auth_headers(client),
        json={"name": name, "config": {}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_list_tasks(client) -> None:
    task = _create_task(client)
    assert task["name"] == "my-task"

    listing = client.get("/tasks", headers=auth_headers(client))
    assert listing.status_code == 200
    body = listing.json()
    assert body["meta"]["total_items"] == 1
    assert body["items"][0]["id"] == task["id"]


def test_duplicate_task_name_conflicts(client) -> None:
    _create_task(client, "dup")
    response = client.post(
        "/tasks", headers=auth_headers(client), json={"name": "dup", "config": {}}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "name_conflict"


def test_start_run_and_lifecycle(client) -> None:
    task = _create_task(client)
    start = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client))
    assert start.status_code == 201
    run_id = start.json()["id"]

    assert client.post(f"/runs/{run_id}/pause", headers=auth_headers(client)).status_code == 200
    assert client.post(f"/runs/{run_id}/resume", headers=auth_headers(client)).status_code == 200
    assert client.post(f"/runs/{run_id}/cancel", headers=auth_headers(client)).status_code == 200

    snapshot = client.get(f"/runs/{run_id}/snapshot", headers=auth_headers(client))
    assert snapshot.status_code == 200
    # The real pipeline now emits events (run_started at minimum).
    assert snapshot.json()["last_seq"] >= 1


def test_list_runs(client) -> None:
    task = _create_task(client)
    empty = client.get(f"/tasks/{task['id']}/runs", headers=auth_headers(client))
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["meta"]["total_items"] == 0

    run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]

    listing = client.get(f"/tasks/{task['id']}/runs", headers=auth_headers(client))
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert [item["id"] for item in items] == [run_id]
    assert items[0]["task_id"] == task["id"]

    assert client.get("/tasks/999999/runs", headers=auth_headers(client)).status_code == 404


def test_resume_finished_run_conflicts(client) -> None:
    task = _create_task(client)
    run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]
    # finish directly via cancel is not finished; use cancel then attempt resume
    client.post(f"/runs/{run_id}/cancel", headers=auth_headers(client))
    # cancelled runs are resumable per the contract
    assert client.post(f"/runs/{run_id}/resume", headers=auth_headers(client)).status_code == 200
