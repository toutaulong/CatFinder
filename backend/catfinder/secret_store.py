# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""OS-keychain storage for the API keys (Windows Credential Locker, macOS
Keychain, Linux Secret Service) via the ``keyring`` library.

Keys are stored under the ``CatFinder`` service with the field name as the
account. When no keyring backend is available (e.g. headless Linux), every call
degrades to a no-op with a warning so the app keeps working without persisting
secrets anywhere.
"""

from __future__ import annotations

from collections.abc import Mapping

import keyring

from catfinder import logging as catlogger

logger = catlogger.get_logger(__name__)

SERVICE_NAME = "CatFinder"
KEY_NAMES: tuple[str, ...] = (
    "core_api_key",
    "openalex_api_key",
    "springer_nature_api_key",
    "elsevier_api_key",
)


def store_api_keys(keys: Mapping[str, str | None]) -> None:
    """Persist each key to the keychain; an empty/None value removes it."""
    for name in KEY_NAMES:
        value = keys.get(name)
        try:
            if value:
                keyring.set_password(SERVICE_NAME, name, value)
            else:
                try:
                    keyring.delete_password(SERVICE_NAME, name)
                except Exception:  # noqa: BLE001 — entry absent or no backend
                    pass
        except Exception:  # noqa: BLE001 — no keyring backend available
            logger.warning("keyring unavailable; API keys will not be persisted")
            return


def load_api_keys() -> dict[str, str | None]:
    """Read each key from the keychain; None when absent or no backend."""
    result: dict[str, str | None] = {}
    for name in KEY_NAMES:
        try:
            result[name] = keyring.get_password(SERVICE_NAME, name)
        except Exception:  # noqa: BLE001 — no keyring backend available
            result[name] = None
    return result
