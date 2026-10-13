# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""JSON-lines and human-readable logging with secret redaction (spec §15)."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterable
from datetime import UTC, datetime

REDACT_KEYS: frozenset[str] = frozenset(
    {"core_api_key", "api_key", "secret", "password", "token", "email", "contact_email"}
)

REDACTED = "[REDACTED]"

_secrets: set[str] = set()


def register_secrets(values: Iterable[str]) -> None:
    """Register secret values to mask from log output."""
    _secrets.update(value for value in values if value)


def redact(text: str) -> str:
    """Mask every registered secret value present in text."""
    for secret in _secrets:
        if secret in text:
            text = text.replace(secret, REDACTED)
    return text


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per record with the spec §15 field set."""

    _extra_fields = (
        "run_id",
        "task",
        "source",
        "doi",
        "reason",
        "http_status",
        "duration_ms",
    )

    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname.lower(),
            "event": redact(record.getMessage()),
        }
        for field in self._extra_fields:
            value = getattr(record, field, None)
            if value is not None:
                data[field] = redact(value) if isinstance(value, str) else value
        return json.dumps(data, ensure_ascii=False, default=str)


def _human_formatter() -> logging.Formatter:
    return logging.Formatter("%(asctime)s %(levelname)-8s %(message)s")


def setup_logging(level: int = logging.INFO, human: bool = False) -> None:
    """Configure the root logger for JSON or human-readable output."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_human_formatter() if human else JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a child logger by module name."""
    return logging.getLogger(name)
