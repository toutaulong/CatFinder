# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-SETTINGS-API-01: Settings wire contract matches the approved record."""

from __future__ import annotations

from catfinder.api.contracts import SettingsPatch, SettingsResponse


def test_settings_response_is_non_disclosing() -> None:
    props = set(SettingsResponse.model_json_schema()["properties"])
    assert props == {
        "log_level",
        "prevent_sleep",
        "fullscreen",
        "display_introduction",
        "configured",
        "output_root",
        "credentials_configured",
    }
    # No contact email or secret value is ever returned.
    assert "contact_email" not in props
    assert "email" not in props


def test_settings_patch_uses_approved_names() -> None:
    props = set(SettingsPatch.model_json_schema()["properties"])
    assert props == {
        "contact_email",
        "output_root",
        "log_level",
        "prevent_sleep",
        "fullscreen",
        "display_introduction",
        "core_api_key",
        "openalex_api_key",
        "springer_nature_api_key",
        "elsevier_api_key",
    }


def test_settings_patch_credential_nullable_for_remove() -> None:
    schema = SettingsPatch.model_json_schema()["properties"]
    for field in (
        "core_api_key",
        "openalex_api_key",
        "springer_nature_api_key",
        "elsevier_api_key",
    ):
        types = schema[field].get("anyOf") or [{"type": schema[field].get("type")}]
        type_names = {t.get("type") for t in types if isinstance(t, dict)}
        assert "null" in type_names, f"{field} must accept explicit null for remove"
