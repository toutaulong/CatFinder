# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-PRESET-01: disabled official_PC; clone/edit/delete custom copies only."""

from __future__ import annotations

from tests.integration.conftest import auth_headers


def test_official_preset_is_present_and_disabled(client) -> None:
    response = client.get("/presets", headers=auth_headers(client))
    assert response.status_code == 200
    items = response.json()["items"]
    official = next(p for p in items if p["name"] == "official_PC")
    assert official["is_official"] is True
    assert official["disabled"] is True


def test_clone_edit_delete_custom_but_not_official(client) -> None:
    headers = auth_headers(client)

    official = next(
        p
        for p in client.get("/presets", headers=headers).json()["items"]
        if p["name"] == "official_PC"
    )

    # Clone into a distinctly identified custom preset.
    clone = client.post(
        "/presets",
        headers=headers,
        json={"name": "My PC preset", "source_preset_id": official["id"]},
    )
    assert clone.status_code == 201
    custom = clone.json()
    assert custom["is_official"] is False
    assert custom["disabled"] is False
    assert custom["name"] == "My PC preset"

    # Edit the custom preset.
    edited = client.patch(
        f"/presets/{custom['id']}",
        headers=headers,
        json={
            "config": {"keyword_groups": [{"name": "photocatalysis", "terms": ["photocatalysis"]}]}
        },
    )
    assert edited.status_code == 200
    assert edited.json()["config"] is not None

    # The official preset is immutable.
    blocked_edit = client.patch(
        f"/presets/{official['id']}", headers=headers, json={"name": "hijacked"}
    )
    assert blocked_edit.status_code == 409

    # A custom preset must not reuse the official name.
    blocked_clone = client.post("/presets", headers=headers, json={"name": "official_PC"})
    assert blocked_clone.status_code == 422

    # Delete the custom preset (but never the official).
    deleted = client.delete(f"/presets/{custom['id']}", headers=headers)
    assert deleted.status_code == 204
    blocked_delete = client.delete(f"/presets/{official['id']}", headers=headers)
    assert blocked_delete.status_code == 409
