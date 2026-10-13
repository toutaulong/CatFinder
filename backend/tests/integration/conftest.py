# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared fixtures for the Iteration 6 API/WS integration tests."""

from __future__ import annotations

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from catfinder.app import create_app
from catfinder.config import Config, TaskConfig, UserConfig
from catfinder.core.event_broker import EventBroker
from catfinder.core.ipc import HandshakeInfo, generate_token
from catfinder.core.operations import Operations
from catfinder.core.runner import RunDispatcher
from catfinder.core.runtime import RuntimeContext
from catfinder.db.models import utc_now
from catfinder.db.session import create_engine, create_sessionmaker


@pytest.fixture
def runtime(tmp_path):
    os.environ["CATFINDER_RUNTIME_DIR"] = tempfile.mkdtemp()
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    session_factory = create_sessionmaker(engine)
    info = HandshakeInfo(port=49152, pid=1234, token=generate_token(), started_at=utc_now())
    user = UserConfig(contact_email="test@example.com", output_root=tmp_path)
    config = Config(user=user, task=TaskConfig())
    runtime = RuntimeContext(
        handshake=info,
        engine=engine,
        session_factory=session_factory,
        root=tmp_path,
        config=config,
        operations=Operations(session_factory),
        broker=EventBroker(session_factory),
    )
    runtime.dispatcher = RunDispatcher(runtime)
    yield runtime
    # Cancel background pipeline tasks, then dispose the engine so aiosqlite
    # worker threads are closed before their event loop is torn down (avoids
    # "Event loop is closed" cross-test leakage, notably on Python 3.13).
    import asyncio

    for task in list(runtime.dispatcher._tasks.values()):
        if not task.done():
            task.cancel()
    try:
        asyncio.run(runtime.engine.dispose())
    except Exception:
        pass


@pytest.fixture
def client(runtime):
    app = create_app(runtime)
    with TestClient(app, base_url="http://127.0.0.1:49152") as test_client:
        test_client.token = runtime.handshake.token  # type: ignore[attr-defined]
        yield test_client


def auth_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {client.token}"}  # type: ignore[attr-defined]
