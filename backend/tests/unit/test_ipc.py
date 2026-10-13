# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-RUNTIME-01: exact four-field port.json contract and ownership-safe deletion."""

from __future__ import annotations

import json
import os

from catfinder.core.ipc import (
    HandshakeInfo,
    delete_port_json_if_owned,
    generate_token,
    port_json_path,
    publish_port_json,
)
from catfinder.db.models import utc_now


def test_port_json_has_exact_four_fields(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CATFINDER_RUNTIME_DIR", str(tmp_path))
    token = generate_token()
    info = HandshakeInfo(port=49152, pid=os.getpid(), token=token, started_at=utc_now())
    publish_port_json(info)

    data = json.loads(port_json_path().read_text(encoding="utf-8"))
    assert set(data) == {"port", "pid", "token", "started_at"}
    assert data["port"] == 49152
    assert data["token"] == token


def test_ownership_safe_deletion(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CATFINDER_RUNTIME_DIR", str(tmp_path))
    info = HandshakeInfo(port=49152, pid=os.getpid(), token=generate_token(), started_at=utc_now())
    publish_port_json(info)

    # A stale/mismatched owner must not delete this process's file.
    other = HandshakeInfo(
        port=49152, pid=os.getpid() + 1, token="stale", started_at=info.started_at
    )
    delete_port_json_if_owned(other)
    assert port_json_path().exists()

    # The actual owner deletes it.
    delete_port_json_if_owned(info)
    assert not port_json_path().exists()
