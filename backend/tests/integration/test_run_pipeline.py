# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-RUN-01: starting a run through the API invokes the real pipeline."""

from __future__ import annotations

import time

import httpx
import respx

from tests.integration.conftest import auth_headers


def _create_task(client, config):
    response = client.post(
        "/tasks", headers=auth_headers(client), json={"name": "t", "config": config}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _openalex_mock() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "meta": {"next_cursor": None},
            "results": [
                {
                    "id": "https://openalex.org/W1",
                    "doi": "https://doi.org/10.1000/run1",
                    "title": "Run Pipeline Article",
                    "publication_year": 2021,
                    "publication_date": "2021-06-15",
                    "type": "article",
                    "primary_location": {"landing_page_url": "https://example.com/1"},
                    "open_access": {"is_oa": True, "oa_status": "gold"},
                    "authorships": [
                        {"author_position": "first", "author": {"display_name": "Alice S"}}
                    ],
                    "cited_by_count": 3,
                    "is_retracted": False,
                }
            ],
        },
    )


def test_start_run_invokes_real_pipeline(client) -> None:
    with respx.mock:
        respx.get("https://api.openalex.org/works").mock(return_value=_openalex_mock())

        task = _create_task(
            client,
            config={
                "keyword_groups": [{"operator": "and", "terms": ["carbon"]}],
                "discovery_source_order": ["openalex"],
                "retrieval_source_order": [],
                "dataset_export": False,
                "delay_ms": 0,
                "export_scope": "downloaded",
                "storage_mode": "link",
            },
        )

        run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]

        status = ""
        for _ in range(100):
            body = client.get(f"/runs/{run_id}", headers=auth_headers(client)).json()
            status = body["status"]
            if status in ("finished", "crashed", "cancelled", "failed"):
                break
            time.sleep(0.05)

    assert status == "finished", f"run did not finish (status={status})"

    articles = client.get(
        "/articles", params={"task_id": task["id"]}, headers=auth_headers(client)
    ).json()
    assert len(articles["items"]) == 1
    assert articles["items"][0]["doi"] == "10.1000/run1"


def test_snapshot_includes_log_line_entries(client) -> None:
    """I6 regression: the snapshot must project the pipeline's log_line events."""
    with respx.mock:
        respx.get("https://api.openalex.org/works").mock(return_value=_openalex_mock())

        task = _create_task(
            client,
            config={
                "keyword_groups": [{"operator": "and", "terms": ["carbon"]}],
                "discovery_source_order": ["openalex"],
                "retrieval_source_order": [],
                "dataset_export": False,
                "delay_ms": 0,
                "export_scope": "downloaded",
                "storage_mode": "link",
            },
        )
        run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]

        status = ""
        for _ in range(100):
            body = client.get(f"/runs/{run_id}", headers=auth_headers(client)).json()
            status = body["status"]
            if status in ("finished", "crashed", "cancelled", "failed"):
                break
            time.sleep(0.05)

    assert status == "finished", f"run did not finish (status={status})"
    snapshot = client.get(f"/runs/{run_id}/snapshot", headers=auth_headers(client)).json()
    assert snapshot["log_entries"], "snapshot must include the emitted log_line entries"
    assert any("complete" in e["message"] for e in snapshot["log_entries"])
