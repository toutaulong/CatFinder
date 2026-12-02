# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Secret canary: the per-launch bearer must never appear in any response or artifact."""

from __future__ import annotations

from tests.integration.conftest import auth_headers


def test_token_not_leaked_in_responses(client, runtime) -> None:
    token = runtime.handshake.token

    health = client.get("/health", headers=auth_headers(client))
    assert health.status_code == 200
    assert token not in health.text

    settings = client.get("/settings", headers=auth_headers(client))
    assert settings.status_code == 200
    assert token not in settings.text

    error = client.get("/tasks/99999", headers=auth_headers(client))
    assert error.status_code == 404
    assert token not in error.text

    diagnostics = client.get("/diagnostics", headers=auth_headers(client))
    assert diagnostics.status_code == 200
    assert token.encode() not in diagnostics.content

    diag_text = client.get("/diagnostics/text", headers=auth_headers(client))
    assert diag_text.status_code == 200
    assert token not in diag_text.text


def test_settings_redacts_credentials(client) -> None:
    settings = client.get("/settings", headers=auth_headers(client)).json()
    assert set(settings) == {
        "log_level",
        "prevent_sleep",
        "fullscreen",
        "display_introduction",
        "configured",
        "output_root",
        "credentials_configured",
    }
    assert all(isinstance(v, bool) for v in settings["credentials_configured"].values())
