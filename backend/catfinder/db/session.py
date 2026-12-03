# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Async engine and session factory with the spec §11 PRAGMAs."""

from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

_PRAGMAS: tuple[str, ...] = (
    "PRAGMA foreign_keys=ON",
    "PRAGMA journal_mode=WAL",
    "PRAGMA busy_timeout=5000",
    "PRAGMA synchronous=NORMAL",
)


def create_engine(url: str | None = None) -> AsyncEngine:
    """Create an async engine whose connections run the §11 PRAGMAs."""
    if url is None:
        # Anchor the database to the runtime directory (not the process cwd), so
        # task.db always lives in a single, documented, user-deletable location.
        from catfinder.core.ipc import runtime_dir

        url = f"sqlite+aiosqlite:///{(runtime_dir() / 'task.db').as_posix()}"
    engine = create_async_engine(url)

    @event.listens_for(engine.sync_engine, "connect")
    def _apply_pragmas(dbapi_connection: object, connection_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        for pragma in _PRAGMAS:
            cursor.execute(pragma)
        cursor.close()

    return engine


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Return an async session factory for the engine."""
    return async_sessionmaker(engine, expire_on_commit=False)
