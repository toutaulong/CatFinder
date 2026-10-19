# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""The single schema authority: a versioned migration runner (spec §11)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

SCHEMA_VERSION: int = 7

_MIGRATIONS: tuple[str, ...] = (
    "0001_init.sql",
    "0002_retrieval.sql",
    "0003_doi_task_scoped.sql",
    "0004_presets.sql",
    "0005_active_run.sql",
    "0006_task_scoped_search_progress.sql",
    "0007_run_blocked_count.sql",
)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _split_statements(sql: str) -> list[str]:
    return [stmt.strip() for stmt in sql.split(";") if stmt.strip()]


async def _current_version(conn: AsyncConnection) -> int:
    result = await conn.exec_driver_sql("PRAGMA user_version")
    row = result.first()
    return int(row[0]) if row is not None else 0


async def migrate(engine: AsyncEngine) -> int:
    """Apply pending migrations and return the resulting schema version."""
    async with engine.begin() as conn:
        current = await _current_version(conn)
        for name in _MIGRATIONS[current:]:
            sql = (_MIGRATIONS_DIR / name).read_text(encoding="utf-8")
            for statement in _split_statements(sql):
                await conn.exec_driver_sql(statement)
        if current < SCHEMA_VERSION:
            await conn.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")
        return SCHEMA_VERSION
