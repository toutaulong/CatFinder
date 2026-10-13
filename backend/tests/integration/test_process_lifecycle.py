# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""port.json lifecycle: real start publishes the 4-field handshake, SIGTERM removes it."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

_BACKEND = Path(__file__).resolve().parents[2]


def _spawn(runtime_dir: Path) -> subprocess.Popen[bytes]:
    env = dict(os.environ)
    env["CATFINDER_RUNTIME_DIR"] = str(runtime_dir)
    env["PYTHONPATH"] = str(_BACKEND) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.Popen(
        [sys.executable, "-m", "catfinder.main", "--contact-email", "test@example.com"],
        cwd=str(runtime_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _wait_for_port_json(runtime_dir: Path) -> dict[str, object]:
    port_json = runtime_dir / "port.json"
    for _ in range(200):
        if port_json.exists():
            return json.loads(port_json.read_text(encoding="utf-8"))
        time.sleep(0.1)
    raise AssertionError("backend did not publish port.json within 20s")


def _stop(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=10)


def test_port_json_lifecycle(tmp_path) -> None:
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    proc = _spawn(runtime_dir)
    port_json = runtime_dir / "port.json"
    try:
        data = _wait_for_port_json(runtime_dir)
        assert set(data) == {"port", "pid", "token", "started_at"}
        port = data["port"]
        assert isinstance(port, int) and 1 <= port <= 65535

        # Loopback reachability + the per-launch token authenticates.
        resp = httpx.get(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": f"Bearer {data['token']}"},
            timeout=5.0,
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["cache-control"] == "no-store"
    finally:
        _stop(proc)

    assert not port_json.exists(), "port.json was not removed on clean shutdown"


def test_backend_binds_free_port_when_other_port_occupied(tmp_path) -> None:
    # Occupy a loopback port to prove the backend still acquires its own free port.
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    occupied_port = blocker.getsockname()[1]
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    proc = _spawn(runtime_dir)
    try:
        data = _wait_for_port_json(runtime_dir)
        assert data["port"] != occupied_port
        assert isinstance(data["port"], int)
    finally:
        _stop(proc)
        blocker.close()
