# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dataset projection store: append-only ``paper_NNNNNN`` member allocation (§10/§11)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine

from catfinder.db.models import utc_now
from catfinder.db.session import create_engine

# The dataset.db projection store owns these tables; no cross-file foreign keys (§11).
PROJECTION_STATEMENTS: tuple[str, ...] = (
    "CREATE TABLE IF NOT EXISTS dataset_members ("
    "id INTEGER PRIMARY KEY, "
    "article_id INTEGER NOT NULL, "
    "member_index INTEGER NOT NULL, "
    "added_at VARCHAR(24) NOT NULL, "
    "removed_at VARCHAR(24))",
    "CREATE TABLE IF NOT EXISTS dataset_articles ("
    "article_id INTEGER PRIMARY KEY, "
    "doi VARCHAR(255), "
    "title VARCHAR, "
    "task_name VARCHAR(255) NOT NULL, "
    "run_id INTEGER, "
    "folder_path VARCHAR, "
    "archive_version VARCHAR(16))",
)


def member_folder(index: int) -> str:
    """Return the 6-digit ``paper_NNNNNN`` folder name for a member index."""
    return f"paper_{index:06d}"


async def create_projection_db(db_path: Path) -> AsyncEngine:
    """Create (if needed) and return an engine for a dataset projection DB."""
    engine = create_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        for statement in PROJECTION_STATEMENTS:
            await conn.exec_driver_sql(statement)
    return engine


async def allocate_member(engine: AsyncEngine, article_id: int) -> int:
    """Return the next (or existing) member index; indices are never reused."""
    async with engine.begin() as conn:
        existing = await conn.exec_driver_sql(
            "SELECT member_index FROM dataset_members WHERE article_id = ?", (article_id,)
        )
        mapping = existing.mappings().first()
        if mapping is not None:
            return int(mapping["member_index"])
        max_result = await conn.exec_driver_sql(
            "SELECT COALESCE(MAX(member_index), 0) FROM dataset_members"
        )
        return int(max_result.scalar() or 0) + 1


async def add_member(engine: AsyncEngine, article_id: int, member_index: int) -> None:
    """Insert a member row (append-only)."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "INSERT INTO dataset_members (article_id, member_index, added_at) " "VALUES (?, ?, ?)",
            (article_id, member_index, utc_now()),
        )


async def remove_member(engine: AsyncEngine, article_id: int) -> None:
    """Mark a member removed; the index hole is kept and never reused."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "UPDATE dataset_members SET removed_at = ? WHERE article_id = ?",
            (utc_now(), article_id),
        )
