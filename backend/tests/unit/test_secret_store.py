# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Unit tests for the keychain-backed API key store."""

from __future__ import annotations

import keyring

from catfinder import secret_store
from catfinder.secret_store import KEY_NAMES


class _FakeKeyring:
    """In-memory keyring backend for deterministic tests."""

    def __init__(self) -> None:
        self._data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        try:
            del self._data[(service, username)]
        except KeyError:
            raise keyring.errors.PasswordDeleteError() from None


def test_store_load_delete_round_trip(monkeypatch) -> None:
    backend = _FakeKeyring()
    monkeypatch.setattr(keyring, "get_password", backend.get_password)
    monkeypatch.setattr(keyring, "set_password", backend.set_password)
    monkeypatch.setattr(keyring, "delete_password", backend.delete_password)

    secret_store.store_api_keys({"core_api_key": "abc", "openalex_api_key": None})
    keys = secret_store.load_api_keys()
    assert keys["core_api_key"] == "abc"
    assert keys["openalex_api_key"] is None

    secret_store.store_api_keys({"core_api_key": None})
    assert secret_store.load_api_keys()["core_api_key"] is None


def test_load_api_keys_degrades_without_backend(monkeypatch) -> None:
    def _raise(*_args: object, **_kwargs: object) -> str:
        raise keyring.errors.NoKeyringError("no backend")

    monkeypatch.setattr(keyring, "get_password", _raise)
    assert secret_store.load_api_keys() == {name: None for name in KEY_NAMES}
