# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Optional read-only workspace index (spec §9)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine

from catfinder.db.models import utc_now
from catfinder.db.session import create_engine

WORKSPACE_DDL = (
    "CREATE TABLE IF NOT EXISTS workspace_index ("
    "sha256 VARCHAR(64) PRIMARY KEY, "
    "rel_path VARCHAR NOT NULL, "
    "doi VARCHAR(255), "
    "first_seen_at VARCHAR(24) NOT NULL)"
)


@dataclass(frozen=True)
class WorkspaceEntry:
    sha256: str
    rel_path: str
    doi: str | None


def workspace_db_path(root: Path) -> Path:
    """Return the workspace index database path for a root."""
    return root / "workspace.db"


def open_workspace(root: Path) -> AsyncEngine:
    """Return an engine for ``<root>/workspace.db``."""
    return create_engine(f"sqlite+aiosqlite:///{workspace_db_path(root)}")


async def create_workspace_db(engine: AsyncEngine) -> None:
    """Create the workspace index table if absent."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql(WORKSPACE_DDL)


async def record(engine: AsyncEngine, sha256: str, rel_path: str, doi: str | None) -> None:
    """Record (or replace) a blob's relative path + DOI under its hash."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "INSERT OR REPLACE INTO workspace_index (sha256, rel_path, doi, first_seen_at) "
            "VALUES (?, ?, ?, ?)",
            (sha256, rel_path, doi, utc_now()),
        )


async def lookup(engine: AsyncEngine, sha256: str) -> WorkspaceEntry | None:
    """Return the recorded entry for a hash, or None."""
    async with engine.connect() as conn:
        result = await conn.exec_driver_sql(
            "SELECT sha256, rel_path, doi FROM workspace_index WHERE sha256 = ?",
            (sha256,),
        )
        mapping = result.mappings().first()
    if mapping is None:
        return None
    sha = mapping["sha256"]
    rel_path = mapping["rel_path"]
    doi = mapping["doi"]
    return WorkspaceEntry(
        sha256=str(sha),
        rel_path=str(rel_path),
        doi=str(doi) if doi is not None else None,
    )
