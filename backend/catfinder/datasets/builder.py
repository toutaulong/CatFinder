# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dataset assembly: project, allocate members, place files, write manifests + _READY (§10)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from catfinder.datasets import manifest_csv
from catfinder.datasets.members import (
    add_member,
    allocate_member,
    create_projection_db,
    member_folder,
)
from catfinder.datasets.modes import StorageMode, assert_move_allowed, place
from catfinder.db.models import Article, ArticleFile, Task, utc_now
from catfinder.enums import DownloadStatus, SiStatus
from catfinder.errors import ValidationError


@dataclass(frozen=True)
class DatasetLayout:
    root: Path
    dataset_json: Path
    dataset_db: Path
    manifest_csv: Path
    manifest_files_csv: Path
    manifest_jsonl: Path
    ready: Path


@dataclass(frozen=True)
class DatasetState:
    name: str
    counts: dict[str, int]
    source_tasks: list[int]
    archive_version: str
    complete: bool = False


def dataset_layout(datasets_root: Path, name: str) -> DatasetLayout:
    """Return the per-dataset layout under ``<datasets_root>/<name>`` (path-safe)."""
    from catfinder.storage.paths import (
        PathSafetyError,
        assert_valid_dataset_name,
        resolve_inside,
    )

    try:
        assert_valid_dataset_name(name)
        root = resolve_inside(datasets_root, datasets_root / name)
    except PathSafetyError as exc:
        raise ValidationError(f"invalid dataset name: {name!r}") from exc
    return DatasetLayout(
        root=root,
        dataset_json=root / "dataset.json",
        dataset_db=root / "dataset.db",
        manifest_csv=root / "manifest.csv",
        manifest_files_csv=root / "manifest_files.csv",
        manifest_jsonl=root / "manifest.jsonl",
        ready=root / "_READY",
    )


def apply_scope(articles: list[Article], scope: str = "downloaded") -> list[Article]:
    """Filter articles by the §10 export scope."""
    scope = scope.strip()
    if scope in ("", "downloaded", "all"):
        return [a for a in articles if a.download_status == DownloadStatus.DOWNLOADED.value]
    if scope == "with_si":
        return [
            a for a in articles if a.si_status in (SiStatus.FOUND.value, SiStatus.PARTIAL.value)
        ]
    if scope.startswith("score:"):
        threshold = float(scope.split(":", 1)[1])
        return [a for a in articles if a.score is not None and a.score >= threshold]
    if scope.startswith("doi:"):
        dois = {d.strip().lower() for d in scope.split(":", 1)[1].split(",") if d.strip()}
        return [a for a in articles if a.doi and a.doi.lower() in dois]
    return []


async def write_dataset_json(layout: DatasetLayout, state: DatasetState) -> None:
    """Write the dataset state file (before _READY)."""
    layout.root.mkdir(parents=True, exist_ok=True)
    payload = {
        "name": state.name,
        "state": state.counts,
        "source_tasks": state.source_tasks,
        "archive_version": state.archive_version,
        "complete": state.complete,
        "written_at": utc_now(),
    }
    tmp = layout.dataset_json.with_name(layout.dataset_json.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(layout.dataset_json)


async def write_ready(layout: DatasetLayout) -> None:
    """Write the _READY marker (always last)."""
    layout.ready.write_text("", encoding="utf-8")


async def _project_article(
    engine: AsyncEngine, article: Article, task_name: str, run_id: int | None, archive_version: str
) -> None:
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "INSERT OR REPLACE INTO dataset_articles "
            "(article_id, doi, title, task_name, run_id, folder_path, archive_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                article.id,
                article.doi,
                article.title,
                task_name,
                run_id,
                article.folder_path,
                archive_version,
            ),
        )


async def _place_files(
    session: AsyncSession,
    article: Article,
    member_index: int,
    layout: DatasetLayout,
    mode: StorageMode,
) -> None:
    files = list(
        await session.scalars(select(ArticleFile).where(ArticleFile.article_id == article.id))
    )
    dst_folder = layout.root / member_folder(member_index)
    for af in files:
        if not af.original_filename:
            continue
        src = Path(article.folder_path or "") / af.original_filename
        dst = dst_folder / af.original_filename
        if src.is_file():
            place(mode, src, dst)


async def build_dataset(
    name: str,
    source_task_ids: list[int],
    *,
    scope: str = "downloaded",
    mode: StorageMode = StorageMode.LINK,
    datasets_root: Path,
    session: AsyncSession,
    run_id: int | None = None,
    archive_version: str = "1",
) -> DatasetState:
    """Assemble a dataset from scoped articles; write dataset.json + manifests + _READY last."""
    layout = dataset_layout(datasets_root, name)
    layout.root.mkdir(parents=True, exist_ok=True)
    engine = await create_projection_db(layout.dataset_db)
    if mode is StorageMode.MOVE:
        assert_move_allowed(True)

    articles = list(
        await session.scalars(
            select(Article).where(Article.task_id.in_(source_task_ids)).order_by(Article.id)
        )
    )
    selected = apply_scope(articles, scope)
    selected_ids = [article.id for article in selected]
    task_names: dict[int, str] = {}
    for article in selected:
        index = await allocate_member(engine, article.id)
        await add_member(engine, article.id, index)
        if article.task_id not in task_names:
            task = await session.get(Task, article.task_id)
            task_names[article.task_id] = task.name if task else ""
        await _project_article(
            engine, article, task_names[article.task_id], run_id, archive_version
        )
        await _place_files(session, article, index, layout, mode)

    state = DatasetState(
        name=name,
        counts={"total": len(selected), "complete": len(selected)},
        source_tasks=list(source_task_ids),
        archive_version=archive_version,
        complete=True,
    )
    await manifest_csv.write_manifest_csv(
        layout.root,
        await manifest_csv.collect_manifest_rows(
            session,
            article_ids=selected_ids,
            run_id=run_id,
            archive_version=archive_version,
        ),
    )
    await manifest_csv.write_manifest_files_csv(
        layout.root, await manifest_csv.collect_file_rows(session, selected_ids)
    )
    await write_dataset_json(layout, state)
    await write_ready(layout)
    await engine.dispose()
    return state


async def rebuild_dataset(
    name: str,
    source_task_ids: list[int],
    *,
    scope: str = "downloaded",
    mode: StorageMode = StorageMode.LINK,
    datasets_root: Path,
    session: AsyncSession,
    run_id: int | None = None,
    archive_version: str = "1",
) -> DatasetState:
    """Rebuild a disposable dataset from the archive of record (downloads/ + task.db)."""
    return await build_dataset(
        name,
        source_task_ids,
        scope=scope,
        mode=mode,
        datasets_root=datasets_root,
        session=session,
        run_id=run_id,
        archive_version=archive_version,
    )
