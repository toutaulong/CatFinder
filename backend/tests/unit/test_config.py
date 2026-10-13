# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for configuration loading, profiles, validation and redaction."""

import logging
from pathlib import Path

import pytest

from catfinder import logging as catlogger
from catfinder.config import (
    ENV_CONTACT_EMAIL,
    ENV_LOG_LEVEL,
    ENV_OPENALEX_API_KEY,
    ENV_VAR_NAMES,
    PLACEHOLDER_CONTACT_EMAIL,
    PROFILE_DATASET_EXTRACTION,
    PROFILE_LITERATURE_ARCHIVE,
    TaskConfig,
    UserConfig,
    apply_profile,
    load_config,
    validate_email,
)
from catfinder.errors import CatfinderError, ConfigError

_REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _disable_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("catfinder.config._check_mx", lambda domain: None)


def test_precedence() -> None:
    cfg = load_config(
        cli={"log_level": "debug"},
        env={ENV_CONTACT_EMAIL: "a@example.com", ENV_LOG_LEVEL: "info"},
    )
    assert cfg.user.log_level == "debug"
    assert str(cfg.user.contact_email) == "a@example.com"


def test_contact_email_placeholder() -> None:
    cfg = load_config()
    assert str(cfg.user.contact_email) == PLACEHOLDER_CONTACT_EMAIL


def test_profile_literature_archive() -> None:
    task = apply_profile(TaskConfig(profile=PROFILE_LITERATURE_ARCHIVE))
    assert task.dataset_export is False


def test_profile_dataset_extraction() -> None:
    task = apply_profile(TaskConfig(profile=PROFILE_DATASET_EXTRACTION))
    assert task.dataset_export is True
    assert task.storage_mode == "link"


def test_email_invalid_syntax() -> None:
    result = validate_email("not-an-email")
    assert result.syntax_ok is False
    assert result.is_valid() is False


def test_email_disposable_domain() -> None:
    result = validate_email("a@mailinator.com")
    assert result.disposable is True
    assert result.is_valid() is False
    with pytest.raises(ConfigError):
        load_config(env={ENV_CONTACT_EMAIL: "a@mailinator.com"})


def test_mx_missing_is_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("catfinder.config._check_mx", lambda domain: False)
    with caplog.at_level(logging.WARNING):
        load_config(env={ENV_CONTACT_EMAIL: "a@example.com"})
    assert any("MX" in record.message for record in caplog.records)


def test_logging_redaction() -> None:
    catlogger.register_secrets(["a@example.com", "secret-key-123"])
    assert catlogger.redact("contact a@example.com") == "contact [REDACTED]"
    assert catlogger.redact("key secret-key-123") == "key [REDACTED]"


def test_openalex_api_key_loads_from_env() -> None:
    cfg = load_config(env={ENV_CONTACT_EMAIL: "a@example.com", ENV_OPENALEX_API_KEY: "oa-secret-1"})
    assert cfg.user.openalex_api_key is not None
    assert cfg.user.openalex_api_key.get_secret_value() == "oa-secret-1"


def test_openalex_api_key_redacted() -> None:
    catlogger.register_secrets(["oa-secret-1"])
    assert catlogger.redact("key oa-secret-1") == "key [REDACTED]"


def test_no_per_source_enable_boolean() -> None:
    assert "openalex_enabled" not in UserConfig.model_fields


def test_error_shape() -> None:
    err = CatfinderError("boom", detail="x")
    assert err.to_dict() == {
        "code": "catfinder_error",
        "message": "boom",
        "detail": "x",
        "retryable": False,
    }


def test_env_names_match_example() -> None:
    names = {
        line.split("=", 1)[0].strip()
        for line in (_REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#") and "=" in line
    }
    assert names == set(ENV_VAR_NAMES)
