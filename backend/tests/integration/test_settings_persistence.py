# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-CONFIG-01: settings written by PATCH /settings persist and reload on restart."""

from __future__ import annotations

from catfinder.config import Config, TaskConfig, UserConfig, load_user_config
from catfinder.core.ipc import runtime_dir
from catfinder.main import _apply_persisted_settings
from tests.integration.conftest import auth_headers


def test_settings_persist_and_reload(client) -> None:
    response = client.patch(
        "/settings",
        headers=auth_headers(client),
        json={"contact_email": "new@example.com", "log_level": "debug", "prevent_sleep": False},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["log_level"] == "debug"
    assert body["prevent_sleep"] is False
    # Contact address is never returned in responses.
    assert "email" not in body and "contact_email" not in body

    # The settings were atomically persisted to the runtime config file.
    persisted = load_user_config(runtime_dir() / "config.yml")
    assert str(persisted.contact_email) == "new@example.com"
    assert persisted.log_level == "debug"
    assert persisted.prevent_sleep is False

    # Simulate a backend restart: the persisted settings are re-applied.
    base = Config(user=UserConfig(contact_email="old@example.com"), task=TaskConfig())
    merged = _apply_persisted_settings(base, {})
    assert str(merged.user.contact_email) == "new@example.com"
    assert merged.user.log_level == "debug"
    assert merged.user.prevent_sleep is False


def test_settings_do_not_return_secrets(client) -> None:
    response = client.patch(
        "/settings",
        headers=auth_headers(client),
        json={"openalex_api_key": "oa-secret-123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["credentials_configured"]["openalex_api_key"] is True
    # No secret value is echoed back.
    assert "oa-secret-123" not in str(body)
