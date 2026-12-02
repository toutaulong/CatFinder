# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Configuration loading, precedence, validation and task profiles (spec §1, §4)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

import yaml
from email_validator import EmailNotValidError
from email_validator import validate_email as _validate_email
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr

from catfinder.errors import ConfigError

logger = logging.getLogger(__name__)

# Environment variable names (introduced by this plan, not by the spec).
ENV_CONTACT_EMAIL = "CATFINDER_CONTACT_EMAIL"
ENV_CORE_API_KEY = "CORE_API_KEY"
ENV_OPENALEX_API_KEY = "OPENALEX_API_KEY"
ENV_SPRINGER_NATURE_API_KEY = "SPRINGER_NATURE_API_KEY"
ENV_ELSEVIER_API_KEY = "ELSEVIER_API_KEY"
ENV_OUTPUT_ROOT = "CATFINDER_OUTPUT_ROOT"
ENV_LOG_LEVEL = "CATFINDER_LOG_LEVEL"
ENV_HUMAN_LOGS = "CATFINDER_HUMAN_LOGS"

ENV_VAR_NAMES: frozenset[str] = frozenset(
    {
        ENV_CONTACT_EMAIL,
        ENV_CORE_API_KEY,
        ENV_OPENALEX_API_KEY,
        ENV_SPRINGER_NATURE_API_KEY,
        ENV_ELSEVIER_API_KEY,
        ENV_OUTPUT_ROOT,
        ENV_LOG_LEVEL,
        ENV_HUMAN_LOGS,
    }
)

Profile = Literal["literature_archive", "dataset_for_extraction"]

PROFILE_LITERATURE_ARCHIVE: Profile = "literature_archive"
PROFILE_DATASET_EXTRACTION: Profile = "dataset_for_extraction"

DEFAULT_DISCOVERY_ORDER: list[str] = ["openalex", "crossref", "core", "europepmc", "doaj"]
DEFAULT_RETRIEVAL_ORDER: list[str] = [
    "unpaywall",
    "crossref",
    "core",
    "europepmc",
    "pmc",
    "springer_oa",
    "elsevier",
    "mdpi",
    "openaire",
    "preprints",
    "publisher_http",
]

DISPOSABLE_DOMAINS: frozenset[str] = frozenset(
    {
        "mailinator.com",
        "10minutemail.com",
        "guerrillamail.com",
        "throwawaymail.com",
        "temp-mail.org",
        "tempmail.com",
        "dispostable.com",
        "yopmail.com",
    }
)

PROFILES: dict[str, dict[str, object]] = {
    PROFILE_LITERATURE_ARCHIVE: {
        "dataset_export": False,
        "export_scope": "all",
        "storage_mode": "link",
    },
    PROFILE_DATASET_EXTRACTION: {
        "dataset_export": True,
        "export_scope": "downloaded",
        "storage_mode": "link",
    },
}

DEFAULTS: dict[str, object] = {
    "log_level": "info",
    "prevent_sleep": True,
    "delay_ms": 5000,
    "storage_mode": "link",
    "export_scope": "downloaded",
    "discovery_source_order": list(DEFAULT_DISCOVERY_ORDER),
    "retrieval_source_order": list(DEFAULT_RETRIEVAL_ORDER),
}


class EmailValidation(BaseModel):
    """Outcome of validating a contact email address."""

    syntax_ok: bool
    disposable: bool
    mx_verified: bool | None

    def is_valid(self) -> bool:
        """True when syntax is valid and the domain is not disposable."""
        return self.syntax_ok and not self.disposable


class UserConfig(BaseModel):
    """User-level settings held in config.yaml."""

    model_config = ConfigDict(extra="forbid")

    contact_email: EmailStr
    core_api_key: SecretStr | None = None
    openalex_api_key: SecretStr | None = None
    springer_nature_api_key: SecretStr | None = None
    elsevier_api_key: SecretStr | None = None
    output_root: Path | None = None
    log_level: str = "info"
    prevent_sleep: bool = True
    fullscreen: bool = True
    display_introduction: bool = False


class TaskConfig(BaseModel):
    """Per-task settings snapshot."""

    model_config = ConfigDict(extra="forbid")

    profile: Profile = PROFILE_LITERATURE_ARCHIVE
    keyword_groups: list[dict[str, object]] = Field(default_factory=list)
    discovery_source_order: list[str] = Field(default_factory=lambda: list(DEFAULT_DISCOVERY_ORDER))
    retrieval_source_order: list[str] = Field(default_factory=lambda: list(DEFAULT_RETRIEVAL_ORDER))
    weight_age: float | None = None
    weight_metric: float | None = None
    weight_citations: float | None = None
    delay_ms: int = 5000
    limit_count: int | None = None
    dataset_export: bool = False
    export_scope: str = "downloaded"
    storage_mode: Literal["link", "copy", "move"] = "link"
    notes: str | None = None


class Config(BaseModel):
    """Merged configuration: user settings plus task settings."""

    user: UserConfig
    task: TaskConfig


def _check_mx(domain: str) -> bool | None:
    """Return whether the domain has an MX record, or None if undetermined."""
    try:
        import dns.resolver

        return len(dns.resolver.resolve(domain, "MX")) > 0
    except Exception:
        return None


def validate_email(address: str) -> EmailValidation:
    """Validate syntax, disposable-domain status and MX presence of an address."""
    try:
        normalized = _validate_email(address, check_deliverability=False)
        domain = normalized.domain.lower()
    except EmailNotValidError:
        return EmailValidation(syntax_ok=False, disposable=False, mx_verified=None)
    return EmailValidation(
        syntax_ok=True,
        disposable=domain in DISPOSABLE_DOMAINS,
        mx_verified=_check_mx(domain),
    )


def apply_profile(task: TaskConfig) -> TaskConfig:
    """Return a copy of the task with its profile presets applied."""
    values = PROFILES.get(task.profile, {})
    return task.model_copy(update=values)


def _read_yaml(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def load_user_config(path: Path) -> UserConfig:
    """Load user config from a YAML file."""
    return UserConfig.model_validate(_read_yaml(path))


def load_task_config(path: Path) -> TaskConfig:
    """Load task config from a YAML file and apply its profile."""
    return apply_profile(TaskConfig.model_validate(_read_yaml(path)))


def _cli_str(cli: Mapping[str, object], key: str) -> str | None:
    value = cli.get(key)
    return str(value) if value is not None else None


def _cli_bool(cli: Mapping[str, object], key: str, default: bool) -> bool:
    value = cli.get(key)
    return default if value is None else bool(value)


PLACEHOLDER_CONTACT_EMAIL = "unconfigured@example.com"


def load_config(
    cli: Mapping[str, object] | None = None,
    env: Mapping[str, str] | None = None,
) -> Config:
    """Merge config with precedence CLI > environment > defaults, then validate."""
    cli_values = cli or {}
    env_values = env or {}

    contact_email = _cli_str(cli_values, "contact_email")
    if contact_email is None:
        contact_email = env_values.get(ENV_CONTACT_EMAIL)
    if contact_email is None:
        # First-run bootstrap: the backend must start before the user has entered
        # a contact email; the first-run screen sets it via PATCH /settings (I6).
        contact_email = PLACEHOLDER_CONTACT_EMAIL
        logger.warning("contact_email not configured; using first-run placeholder")

    email_check = validate_email(contact_email)
    if not email_check.syntax_ok:
        raise ConfigError("contact_email has invalid syntax")
    if email_check.disposable:
        raise ConfigError("contact_email uses a disposable domain")
    if email_check.mx_verified is False:
        logger.warning("contact_email domain MX could not be verified - continuing")

    output_root_value = _cli_str(cli_values, "output_root")
    if output_root_value is None:
        output_root_value = env_values.get(ENV_OUTPUT_ROOT)
    output_root = Path(output_root_value) if output_root_value else None

    log_level = _cli_str(cli_values, "log_level")
    if log_level is None:
        log_level = env_values.get(ENV_LOG_LEVEL)
    if log_level is None:
        log_level = "info"

    core_api_key = _cli_str(cli_values, "core_api_key")
    if core_api_key is None:
        core_api_key = env_values.get(ENV_CORE_API_KEY)

    openalex_api_key = _cli_str(cli_values, "openalex_api_key")
    if openalex_api_key is None:
        openalex_api_key = env_values.get(ENV_OPENALEX_API_KEY)

    springer_nature_api_key = _cli_str(cli_values, "springer_nature_api_key")
    if springer_nature_api_key is None:
        springer_nature_api_key = env_values.get(ENV_SPRINGER_NATURE_API_KEY)

    elsevier_api_key = _cli_str(cli_values, "elsevier_api_key")
    if elsevier_api_key is None:
        elsevier_api_key = env_values.get(ENV_ELSEVIER_API_KEY)

    user = UserConfig(
        contact_email=contact_email,
        core_api_key=SecretStr(core_api_key) if core_api_key else None,
        openalex_api_key=SecretStr(openalex_api_key) if openalex_api_key else None,
        springer_nature_api_key=(
            SecretStr(springer_nature_api_key) if springer_nature_api_key else None
        ),
        elsevier_api_key=SecretStr(elsevier_api_key) if elsevier_api_key else None,
        output_root=output_root,
        log_level=log_level,
        prevent_sleep=_cli_bool(cli_values, "prevent_sleep", True),
    )

    task = apply_profile(TaskConfig())
    if cli_values.get("dataset_export") is not None:
        task = task.model_copy(update={"dataset_export": bool(cli_values["dataset_export"])})
    if cli_values.get("storage_mode") is not None:
        task = task.model_copy(update={"storage_mode": str(cli_values["storage_mode"])})

    return Config(user=user, task=task)
