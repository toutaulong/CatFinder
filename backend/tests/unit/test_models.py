# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for schema migration, PRAGMAs and model columns."""

from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from catfinder.db.ddl import migrate
from catfinder.db.models import Article, Base
from catfinder.db.session import create_engine

EXPECTED_TABLES = [
    "article_files",
    "articles",
    "export_history",
    "fetch_attempts",
    "fetch_candidates",
    "files",
    "journals",
    "match_log",
    "operations",
    "presets",
    "review_actions",
    "run_events",
    "search_progress",
    "task_config",
    "task_runs",
    "tasks",
]

ARTICLE_COLUMNS = [
    "id",
    "task_id",
    "doi",
    "doi_display",
    "doi_source",
    "title",
    "abstract",
    "journal",
    "journal_issn",
    "publisher",
    "license",
    "language",
    "type",
    "year",
    "publication_date",
    "date_precision",
    "authors",
    "citation_count",
    "citation_count_as_of",
    "citations_per_year",
    "impact_metric_value",
    "impact_metric_type",
    "impact_metric_year",
    "impact_metric_source",
    "age_factor",
    "score",
    "scoring_version",
    "t_age",
    "t_metric",
    "t_cite",
    "data_missing",
    "is_oa",
    "oa_status",
    "version_type",
    "is_retracted",
    "source_found",
    "retrieval_source",
    "landing_page_url",
    "pdf_url_used",
    "folder_path",
    "folder_name",
    "download_status",
    "si_status",
    "review_status",
    "fail_reason",
    "duplicate_of_article_id",
    "discovered_at",
    "downloaded_at",
    "updated_at",
]


@pytest.fixture
def engine(tmp_path: Path) -> AsyncEngine:
    return create_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")


async def _table_columns(conn: AsyncConnection) -> dict[str, set[str]]:
    result = await conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    )
    tables = [row[0] for row in result]
    columns: dict[str, set[str]] = {}
    for table in tables:
        rows = await conn.execute(text(f"PRAGMA table_info({table})"))
        columns[table] = {row[1] for row in rows}
    return columns


async def test_migrate(engine: AsyncEngine) -> None:
    assert await migrate(engine) == 7
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        )
        tables = [row[0] for row in result]
    assert tables == EXPECTED_TABLES
    assert await migrate(engine) == 7
    await engine.dispose()


async def test_create_all_matches_ddl(tmp_path: Path) -> None:
    migrated_engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'migrated.db'}")
    await migrate(migrated_engine)
    async with migrated_engine.connect() as conn:
        migrated = await _table_columns(conn)

    created_engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'created.db'}")
    async with created_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with created_engine.connect() as conn:
        created = await _table_columns(conn)

    assert migrated == created
    await migrated_engine.dispose()
    await created_engine.dispose()


async def test_pragmas(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        foreign_keys = (await conn.execute(text("PRAGMA foreign_keys"))).scalar()
        journal_mode = (await conn.execute(text("PRAGMA journal_mode"))).scalar()
        busy_timeout = (await conn.execute(text("PRAGMA busy_timeout"))).scalar()
        synchronous = (await conn.execute(text("PRAGMA synchronous"))).scalar()
    assert foreign_keys == 1
    assert journal_mode == "wal"
    assert busy_timeout == 5000
    assert synchronous == 1
    await engine.dispose()


def test_article_columns() -> None:
    columns = {column.name for column in inspect(Article).columns}
    assert columns == set(ARTICLE_COLUMNS)


async def test_migration_0005_reconciles_duplicate_active_rows(tmp_path: Path) -> None:
    """Migration 0005 must terminalise historical active rows before the index."""
    from catfinder.db.ddl import _MIGRATIONS_DIR, _split_statements

    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'v4.db'}")
    async with engine.begin() as conn:
        for name in (
            "0001_init.sql",
            "0002_retrieval.sql",
            "0003_doi_task_scoped.sql",
            "0004_presets.sql",
        ):
            sql = (_MIGRATIONS_DIR / name).read_text(encoding="utf-8")
            for stmt in _split_statements(sql):
                await conn.exec_driver_sql(stmt)
        await conn.exec_driver_sql("PRAGMA user_version = 4")
        await conn.exec_driver_sql(
            "INSERT INTO tasks (name, created_at, updated_at) VALUES ('t', 'x', 'x')"
        )
        for status in ("running", "paused"):
            await conn.exec_driver_sql(
                "INSERT INTO task_runs (task_id, status, started_at, discovered_count, "
                "scored_count, downloaded_count, failed_count, created_at) "
                f"VALUES (1, '{status}', 'x', 0, 0, 0, 0, 'x')"
            )

    assert await migrate(engine) == 7

    async with engine.connect() as conn:
        rows = (await conn.exec_driver_sql("SELECT status FROM task_runs ORDER BY id")).fetchall()
    assert [row[0] for row in rows] == ["crashed", "crashed"]
    await engine.dispose()
