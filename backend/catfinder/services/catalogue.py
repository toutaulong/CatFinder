# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared catalogue.db journal-metric catalogue (spec §11)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from catfinder.db.models import Journal
from catfinder.db.session import create_engine
from catfinder.errors import PayloadTooLargeError, ValidationError

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 50_000

CATALOGUE_DDL = (
    "CREATE TABLE IF NOT EXISTS journals ("
    "id INTEGER PRIMARY KEY, "
    "name VARCHAR(255) NOT NULL UNIQUE, "
    "issn VARCHAR(32), "
    "publisher VARCHAR(255), "
    "metric_type VARCHAR(32), "
    "metric_value FLOAT, "
    "metric_year INTEGER, "
    "metric_source VARCHAR(32))"
)


def _str(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _float(data: dict[str, object], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _int(data: dict[str, object], key: str) -> int | None:
    value = data.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def open_catalogue(catalogue_db: Path) -> AsyncEngine:
    """Return an engine for a shared catalogue database."""
    return create_engine(f"sqlite+aiosqlite:///{catalogue_db}")


async def ensure_catalogue_schema(engine: AsyncEngine) -> None:
    """Create the catalogue journals table if absent."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql(CATALOGUE_DDL)


async def _upsert_journal_conn(conn: AsyncConnection, journal: dict[str, object]) -> int:
    """Insert or update a journal row on an open connection; return its id."""
    name = _str(journal, "name") or ""
    await conn.exec_driver_sql(
        "INSERT INTO journals "
        "(name, issn, publisher, metric_type, metric_value, metric_year, metric_source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET "
        "issn=excluded.issn, publisher=excluded.publisher, metric_type=excluded.metric_type, "
        "metric_value=excluded.metric_value, metric_year=excluded.metric_year, "
        "metric_source=excluded.metric_source",
        (
            name,
            _str(journal, "issn"),
            _str(journal, "publisher"),
            _str(journal, "metric_type"),
            _float(journal, "metric_value"),
            _int(journal, "metric_year"),
            _str(journal, "metric_source"),
        ),
    )
    result = await conn.exec_driver_sql("SELECT id FROM journals WHERE name = ?", (name,))
    mapping = result.mappings().first()
    return int(mapping["id"]) if mapping is not None else 0


async def upsert_journal(engine: AsyncEngine, journal: dict[str, object]) -> dict[str, object]:
    """Insert or update a catalogue journal by name; return the journal with its id."""
    async with engine.begin() as conn:
        journal_id = await _upsert_journal_conn(conn, journal)
    return {**journal, "id": journal_id}


def parse_import_csv(data: bytes) -> list[dict[str, object]]:
    """Parse and fully validate a bounded UTF-8/RFC 4180 user catalogue CSV."""
    if len(data) > MAX_CSV_BYTES:
        raise PayloadTooLargeError("CSV exceeds 5 MiB")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("CSV must be UTF-8") from exc
    rows: list[dict[str, object]] = []
    for row in csv.DictReader(io.StringIO(text)):
        rows.append(dict(row))
        if len(rows) > MAX_CSV_ROWS:
            raise PayloadTooLargeError("CSV exceeds 50000 rows")
    parsed: list[dict[str, object]] = []
    for row in rows:
        name = _str(row, "name") or _str(row, "journal") or ""
        if not name:
            raise ValidationError("CSV row is missing a journal name")
        try:
            metric_value = float(_str(row, "metric_value") or "0")
            metric_year = int(_str(row, "metric_year") or "0")
        except (TypeError, ValueError) as exc:
            raise ValidationError("CSV row has invalid metric_value or metric_year") from exc
        parsed.append(
            {
                "name": name,
                "issn": _str(row, "issn"),
                "publisher": _str(row, "publisher"),
                "metric_type": "user_csv",
                "metric_value": metric_value,
                "metric_year": metric_year,
                "metric_source": "user_csv",
            }
        )
    return parsed


async def import_csv(engine: AsyncEngine, data: bytes) -> dict[str, int]:
    """Atomically import a fully validated user catalogue CSV (one transaction)."""
    rows = parse_import_csv(data)
    async with engine.begin() as conn:
        for journal in rows:
            await _upsert_journal_conn(conn, journal)
    return {"imported": len(rows), "skipped": 0}


async def refresh_catalogue(
    engine: AsyncEngine, client: object, *, openalex_key: str | None = None
) -> int:
    """Refresh catalogue journal metrics from OpenAlex's sources endpoint."""
    import httpx

    assert isinstance(client, httpx.AsyncClient)
    headers: dict[str, str] = {}
    if openalex_key:
        headers["Authorization"] = f"Bearer {openalex_key}"
    url = "https://api.openalex.org/sources?per-page=200"
    total = 0
    while url:
        response = await client.get(url, headers=headers, timeout=20.0)
        response.raise_for_status()
        payload = response.json()
        for item in payload.get("results", []):
            name = item.get("display_name")
            if not isinstance(name, str) or not name:
                continue
            issn = item.get("issn_l")
            if not isinstance(issn, str):
                issns = item.get("issn")
                issn = issns[0] if isinstance(issns, list) and issns else None
            cited = item.get("cited_by_count")
            journal = {
                "name": name,
                "issn": issn,
                "publisher": item.get("host_organization_name"),
                "metric_type": "citation_count",
                "metric_value": float(cited) if isinstance(cited, (int, float)) else None,
                "metric_year": None,
                "metric_source": "openalex",
            }
            async with engine.begin() as conn:
                await _upsert_journal_conn(conn, journal)
            total += 1
        next_cursor = (payload.get("meta") or {}).get("next_cursor")
        if next_cursor:
            url = f"https://api.openalex.org/sources?per-page=200&cursor={next_cursor}"
        else:
            url = ""
    return total


async def snapshot_to_task(
    session: AsyncSession, task_id: int, journal: dict[str, object]
) -> Journal:
    """Copy a catalogue journal into the per-task ``journals`` snapshot."""
    row = Journal(
        task_id=task_id,
        name=_str(journal, "name") or "",
        issn=_str(journal, "issn"),
        publisher=_str(journal, "publisher"),
        metric_type=_str(journal, "metric_type"),
        metric_value=_float(journal, "metric_value"),
        metric_year=_int(journal, "metric_year"),
        metric_source=_str(journal, "metric_source"),
    )
    session.add(row)
    await session.flush()
    return row
