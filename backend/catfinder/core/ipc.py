# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""IPC handshake: retained loopback socket, 4-field port.json, ownership-safe delete (spec §3/§13)."""  # noqa: E501

from __future__ import annotations

import json
import os
import secrets
import signal
import socket
import sys
from pathlib import Path

from pydantic import BaseModel

from catfinder import logging as catlogger
from catfinder.db.models import utc_now

logger = catlogger.get_logger(__name__)


class HandshakeInfo(BaseModel):
    """The exact four fields of port.json v1."""

    port: int
    pid: int
    token: str
    started_at: str


def runtime_dir() -> Path:
    """Return the runtime directory (spec §3)."""
    override = os.environ.get("CATFINDER_RUNTIME_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    return base / "CatFinder" / "runtime"


def port_json_path() -> Path:
    """Return the path of the runtime port.json."""
    return runtime_dir() / "port.json"


def generate_token() -> str:
    """Return a fresh per-launch bearer token (>= 256 bits of entropy)."""
    return secrets.token_urlsafe(32)


def bind_loopback_socket() -> socket.socket:
    """Bind 127.0.0.1:0 and return the retained socket (never closed/rebound)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    return sock


def publish_port_json(info: HandshakeInfo) -> None:
    """Atomically write port.json (mode 0600 where supported)."""
    path = port_json_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(info.model_dump_json(), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def _read_port_json() -> dict[str, object] | None:
    path = port_json_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def delete_port_json_if_owned(info: HandshakeInfo) -> None:
    """Delete port.json only when its on-disk pid and token still identify this process."""
    data = _read_port_json()
    if data is None:
        return
    if data.get("pid") != info.pid or data.get("token") != info.token:
        return
    port_json_path().unlink(missing_ok=True)


def kill_stale_backend() -> None:
    """Terminate a backend left behind by an ungraceful previous exit, if any.

    The shell normally reaps the sidecar, but a crash/force-kill can orphan it.
    A stale backend holding ``task.db`` causes migration races on the next
    start, so it is terminated here (its own port.json still carries its pid).
    """
    data = _read_port_json()
    if not data:
        return
    stale_pid = data.get("pid")
    if not isinstance(stale_pid, int) or stale_pid == os.getpid():
        return
    try:
        os.kill(stale_pid, 0)  # raises OSError when the process no longer exists
    except OSError:
        return
    try:
        os.kill(stale_pid, signal.SIGTERM)
    except OSError:
        pass


def _check() -> int:
    """Run the handshake smoke check: write -> verify -> ownership-safe delete."""
    import tempfile

    os.environ["CATFINDER_RUNTIME_DIR"] = tempfile.mkdtemp()
    token = generate_token()
    info = HandshakeInfo(port=49152, pid=os.getpid(), token=token, started_at=utc_now())
    publish_port_json(info)
    path = port_json_path()
    if not path.exists():
        logger.error("ipc check failed: port.json not written")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    if set(data) != {"port", "pid", "token", "started_at"}:
        logger.error("ipc check failed: unexpected fields")
        return 1
    if data.get("token") != token:
        logger.error("ipc check failed: token mismatch")
        return 1
    # An unowned (stale/mismatched) pid+token must not delete this process's file.
    other = HandshakeInfo(
        port=49152, pid=os.getpid() + 1, token="stale", started_at=info.started_at
    )
    delete_port_json_if_owned(other)
    if not path.exists():
        logger.error("ipc check failed: unowned delete removed the file")
        return 1
    delete_port_json_if_owned(info)
    if path.exists():
        logger.error("ipc check failed: owned delete did not remove the file")
        return 1
    logger.info("ipc check OK")
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        raise SystemExit(_check())
    logger.warning("ipc.py is a module; use --check to verify the handshake")
    raise SystemExit(0)
