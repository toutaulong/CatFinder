# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Operations service: create, lifecycle, and restart reconciliation."""

from __future__ import annotations

from catfinder.core.operations import Operations
from catfinder.db.ddl import migrate
from catfinder.db.session import create_engine, create_sessionmaker


async def test_create_and_get(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    ops = Operations(session_factory)

    op = await ops.create("dataset_export", "myds")
    assert op.state == "queued"

    fetched = await ops.get(op.id)
    assert fetched.target == "myds"
    await engine.dispose()


async def test_lifecycle_and_reconcile(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    ops = Operations(session_factory)

    op = await ops.create("dataset_verify", "myds")
    await ops.mark_running(op.id)
    assert (await ops.get(op.id)).state == "running"

    # Simulate a restart: reconcile marks running -> failed.
    reconciled = await ops.reconcile()
    assert reconciled == 1
    after = await ops.get(op.id)
    assert after.state == "failed"
    assert after.error is not None
    assert after.error["code"] == "interrupted"
    await engine.dispose()


async def test_run_success_and_failure(tmp_path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'db'}")
    await migrate(engine)
    session_factory = create_sessionmaker(engine)
    ops = Operations(session_factory)

    op = await ops.create("dataset_export", "ok")
    await ops.run(op.id, lambda: _result({"counts": {"total": 1}}))
    assert (await ops.get(op.id)).state == "succeeded"

    op2 = await ops.create("dataset_export", "boom")

    async def _boom() -> dict[str, object]:
        raise RuntimeError("boom")

    await ops.run(op2.id, _boom)
    failed = await ops.get(op2.id)
    assert failed.state == "failed"
    assert failed.error is not None
    assert failed.error["code"] == "internal_error"
    await engine.dispose()


async def _result(value: dict[str, object]) -> dict[str, object]:
    return value
