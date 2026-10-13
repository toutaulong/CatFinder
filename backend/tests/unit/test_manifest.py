# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Manifest, storage index, members, modes, verify/reindex/catalogue roundtrips (spec §10/§11)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.datasets import manifest_csv, manifest_jsonl
from catfinder.datasets.members import (
    add_member,
    allocate_member,
    create_projection_db,
    member_folder,
    remove_member,
)
from catfinder.datasets.modes import StorageMode, assert_move_allowed, place
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, ArticleFile, File, Task
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.errors import ValidationError
from catfinder.services.catalogue import (
    ensure_catalogue_schema,
    open_catalogue,
    snapshot_to_task,
    upsert_journal,
)
from catfinder.services.reindex import reindex
from catfinder.services.verify import verify_task
from catfinder.storage.workspace_index import (
    create_workspace_db,
    lookup,
    open_workspace,
    record,
)


@pytest.fixture
async def session_factory(tmp_path: Path):
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    yield factory
    await engine.dispose()


async def _article(session: AsyncSession, doi: str, *, folder: str | None = None) -> Article:
    task = Task(
        name=f"t-{doi}",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    session.add(task)
    await session.flush()
    article = Article(task_id=task.id, doi=doi, title="T", folder_name=folder)
    session.add(article)
    await session.flush()
    return article


def _pdf() -> bytes:
    return b"%PDF-1.4\n" + b"x" * 200 + b"\n%%EOF"


async def test_jsonl_append_only(tmp_path: Path) -> None:
    path = tmp_path / "manifest.jsonl"
    await manifest_jsonl.append_transition(path, "discovered", 1, 5)
    await manifest_jsonl.append_transition(path, "downloaded", 1, 5)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["kind"] == "discovered"
    assert json.loads(lines[1])["kind"] == "downloaded"
    with pytest.raises(ValueError):
        await manifest_jsonl.append_transition(path, "bogus", 1, 5)


def test_csv_neutralize_and_quote() -> None:
    assert manifest_csv.neutralize("=1+2") == "'=1+2"
    assert manifest_csv.neutralize("+cmd") == "'+cmd"
    assert manifest_csv.neutralize("@x") == "'@x"
    assert manifest_csv.neutralize("-1") == "'-1"
    assert manifest_csv.neutralize("normal") == "normal"
    assert manifest_csv.csv_quote('a"b') == '"a""b"'


async def test_write_manifest_csv_atomic_and_neutralized(tmp_path: Path) -> None:
    rows = [{"paper_id": 1, "title": "=SUM(A1)", "doi": "10.1/a"}]
    await manifest_csv.write_manifest_csv(tmp_path, rows)
    content = (tmp_path / "manifest.csv").read_text(encoding="utf-8")
    assert "'=SUM(A1)" in content
    assert not (tmp_path / "manifest.csv.tmp").exists()


async def test_members_allocation_and_holes(tmp_path: Path) -> None:
    engine = await create_projection_db(tmp_path / "ds.db")
    first = await allocate_member(engine, 100)
    assert first == 1
    await add_member(engine, 100, first)
    second = await allocate_member(engine, 200)
    assert second == 2
    await add_member(engine, 200, second)
    assert await allocate_member(engine, 100) == 1  # existing member keeps its index
    await remove_member(engine, 100)
    assert await allocate_member(engine, 300) == 3  # hole kept, never renumbered
    assert member_folder(1) == "paper_000001"
    await engine.dispose()


async def test_workspace_index_roundtrip(tmp_path: Path) -> None:
    engine = open_workspace(tmp_path)
    await create_workspace_db(engine)
    await record(engine, "a" * 64, "rel/path.pdf", "10.1/a")
    entry = await lookup(engine, "a" * 64)
    assert entry is not None and entry.rel_path == "rel/path.pdf" and entry.doi == "10.1/a"
    assert await lookup(engine, "b" * 64) is None
    await engine.dispose()


async def test_verify_task_missing_mismatched_extra(session_factory, tmp_path: Path) -> None:
    task_root = tmp_path / "task"
    folder = task_root / "downloads" / "f1"
    folder.mkdir(parents=True, exist_ok=True)
    data = _pdf()
    (folder / "article.pdf").write_bytes(data)
    sha256 = hashlib.sha256(data).hexdigest()
    async with session_factory() as session:
        article = await _article(session, "10.1/v", folder="f1")
        session.add(File(sha256=sha256, size_bytes=len(data)))
        await session.flush()
        session.add(
            ArticleFile(
                article_id=article.id,
                sha256=sha256,
                role="main",
                ordinal=0,
                original_filename="article.pdf",
                size_bytes=len(data),
            )
        )
        await session.commit()
        assert (await verify_task(task_root, session)).ok is True

        (folder / "article.pdf").write_bytes(b"corrupted")
        assert (await verify_task(task_root, session)).mismatched

        (folder / "article.pdf").unlink()
        assert (await verify_task(task_root, session)).missing

        (folder / "stray.pdf").write_bytes(b"x")
        assert (await verify_task(task_root, session)).extra


async def test_reindex_from_filesystem(session_factory, tmp_path: Path) -> None:
    task_root = tmp_path / "task"
    folder = task_root / "downloads" / "f1"
    folder.mkdir(parents=True, exist_ok=True)
    data = _pdf()
    (folder / "article.pdf").write_bytes(data)
    (folder / "article.pdf.meta.json").write_text(
        json.dumps({"source": "unpaywall"}), encoding="utf-8"
    )
    async with session_factory() as session:
        article = await _article(session, "10.1/r", folder="f1")
        await session.commit()
        assert await reindex(task_root, session) == 1
        await session.commit()
        af = await session.scalar(select(ArticleFile).where(ArticleFile.article_id == article.id))
        assert af is not None and af.source == "unpaywall"


async def test_catalogue_upsert_and_snapshot(session_factory, tmp_path: Path) -> None:
    engine = open_catalogue(tmp_path / "catalogue.db")
    await ensure_catalogue_schema(engine)
    journal = {"name": "J Chem", "issn": "1234-5678", "metric_value": 3.2, "metric_year": 2024}
    with_id = await upsert_journal(engine, journal)
    assert with_id["id"] == 1
    async with session_factory() as session:
        task = Task(name="t", created_at="2026-01-01T00:00:00Z", updated_at="2026-01-01T00:00:00Z")
        session.add(task)
        await session.flush()
        snap = await snapshot_to_task(session, task.id, with_id)
        assert snap.name == "J Chem" and snap.metric_value == 3.2
    await engine.dispose()


async def test_storage_modes(tmp_path: Path) -> None:
    src = tmp_path / "src.pdf"
    src.write_bytes(b"data")
    copied = place(StorageMode.COPY, src, tmp_path / "dst.pdf")
    assert copied.ok and copied.mode == "copy"
    linked = place(StorageMode.LINK, src, tmp_path / "dst2.pdf")
    assert linked.ok
    with pytest.raises(ValidationError):
        assert_move_allowed(False)
    assert_move_allowed(True)


def test_dataset_layout_rejects_traversal(tmp_path: Path) -> None:
    """A dataset name must never escape the datasets root."""
    from catfinder.datasets.builder import dataset_layout

    for name in ("../outside", "/tmp/catfinder-review-escape", "a/b", ".."):
        with pytest.raises(ValidationError):
            dataset_layout(tmp_path / "datasets", name)


async def test_manifest_rows_isolated_to_selected_articles(session_factory) -> None:
    """A dataset for one task must not leak metadata/files of unrelated articles."""
    async with session_factory() as session:
        selected = await _article(session, "10.1/selected", folder="f1")
        other = await _article(session, "10.1/other", folder="f2")
        data = _pdf()
        sha256 = hashlib.sha256(data).hexdigest()
        session.add(File(sha256=sha256, size_bytes=len(data)))
        await session.flush()
        session.add(
            ArticleFile(
                article_id=selected.id,
                sha256=sha256,
                role="main",
                ordinal=0,
                original_filename="article.pdf",
                size_bytes=len(data),
                source_url="https://example.com/a.pdf",
            )
        )
        await session.commit()

        rows = await manifest_csv.collect_manifest_rows(session, article_ids=[selected.id])
        assert [r["paper_id"] for r in rows] == [selected.id]

        file_rows = await manifest_csv.collect_file_rows(session, [selected.id])
        assert [r["paper_id"] for r in file_rows] == [selected.id]
        assert file_rows[0]["sha256"] == sha256

        # The unrelated article/task must never appear in the selected dataset.
        other_rows = await manifest_csv.collect_manifest_rows(session, article_ids=[other.id])
        assert [r["paper_id"] for r in other_rows] == [other.id]
        assert all(r["paper_id"] != selected.id for r in other_rows)
