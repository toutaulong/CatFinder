# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Task configuration must be the single execution contract (§4/§6/§10/§12)."""

from __future__ import annotations

import time

import httpx
import respx

from tests.integration.conftest import auth_headers


def _create_task(client, name: str, config: dict) -> dict:
    response = client.post(
        "/tasks", headers=auth_headers(client), json={"name": name, "config": config}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _openalex_mock(dois: list[str]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "meta": {"next_cursor": None},
            "results": [
                {
                    "id": f"https://openalex.org/W{i}",
                    "doi": f"https://doi.org/{doi}",
                    "title": f"Article {doi}",
                    "publication_year": 2021,
                    "publication_date": "2021-06-15",
                    "type": "article",
                    "primary_location": {"landing_page_url": "https://example.com/landing"},
                    "open_access": {"is_oa": True, "oa_status": "gold"},
                    "authorships": [
                        {"author_position": "first", "author": {"display_name": "Alice S"}}
                    ],
                    "cited_by_count": 3,
                    "is_retracted": False,
                }
                for i, doi in enumerate(dois, start=1)
            ],
        },
    )


def _await_terminal(client, run_id: int) -> str:
    status = ""
    for _ in range(200):
        body = client.get(f"/runs/{run_id}", headers=auth_headers(client)).json()
        status = body["status"]
        if status in ("finished", "crashed", "cancelled", "failed"):
            return status
        time.sleep(0.05)
    return status


def test_discovery_persists_pool_beyond_limit(client) -> None:
    """limit_count is the download target; discovery persists a larger pool."""
    with respx.mock:
        respx.get("https://api.openalex.org/works").mock(
            return_value=_openalex_mock(["10.1000/l1", "10.1000/l2"])
        )
        task = _create_task(
            client,
            "limit",
            {
                "keyword_groups": [{"operator": "and", "terms": ["carbon"]}],
                "discovery_source_order": ["openalex"],
                "retrieval_source_order": [],
                "limit_count": 1,
                "delay_ms": 0,
            },
        )
        run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]
        assert _await_terminal(client, run_id) == "finished"

    articles = client.get(
        "/articles", params={"task_id": task["id"]}, headers=auth_headers(client)
    ).json()
    assert len(articles["items"]) == 2


def test_dataset_export_creates_dataset(client, tmp_path) -> None:
    """dataset_export=True must invoke the automatic export after finalisation."""
    with respx.mock:
        respx.get("https://api.openalex.org/works").mock(
            return_value=_openalex_mock(["10.1000/exp1"])
        )
        task = _create_task(
            client,
            "export-task",
            {
                "keyword_groups": [{"operator": "and", "terms": ["carbon"]}],
                "discovery_source_order": ["openalex"],
                "retrieval_source_order": [],
                "dataset_export": True,
                "export_scope": "downloaded",
                "storage_mode": "link",
                "delay_ms": 0,
            },
        )
        run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]
        assert _await_terminal(client, run_id) == "finished"

    assert (tmp_path / "datasets" / "export-task" / "_READY").is_file()


def test_task_name_traversal_rejected(client) -> None:
    """A task name that is a path traversal must be rejected (no dataset escape)."""
    for name in ("../outside", "/tmp/catfinder-review-escape", "a/b", "datasets"):
        response = client.post(
            "/tasks", headers=auth_headers(client), json={"name": name, "config": {}}
        )
        assert response.status_code == 422, f"{name!r} should be rejected"


def test_default_retrieval_order_all_wired() -> None:
    """Every source ID in DEFAULT_RETRIEVAL_ORDER must produce a source instance."""
    from catfinder.config import DEFAULT_RETRIEVAL_ORDER, Config, TaskConfig, UserConfig
    from catfinder.core.pipeline import build_retrieval_source

    cfg = Config(user=UserConfig(contact_email="a@example.com"), task=TaskConfig())
    for name in DEFAULT_RETRIEVAL_ORDER:
        assert build_retrieval_source(name, cfg) is not None, f"unwired source: {name}"
    assert build_retrieval_source("bogus", cfg) is None


def test_run_counters_reflect_discovery_and_scoring(client) -> None:
    """The run must expose discovered/scored counters matching real work."""
    with respx.mock:
        respx.get("https://api.openalex.org/works").mock(
            return_value=_openalex_mock(["10.1000/c1", "10.1000/c2"])
        )
        task = _create_task(
            client,
            "counters",
            {
                "keyword_groups": [{"operator": "and", "terms": ["carbon"]}],
                "discovery_source_order": ["openalex"],
                "retrieval_source_order": [],
                "delay_ms": 0,
            },
        )
        run_id = client.post(f"/tasks/{task['id']}/runs", headers=auth_headers(client)).json()["id"]
        assert _await_terminal(client, run_id) == "finished"

    body = client.get(f"/runs/{run_id}", headers=auth_headers(client)).json()
    assert body["counters"]["discovered"] == 2
    assert body["counters"]["scored"] == 2
    assert body["status"] == "finished"
