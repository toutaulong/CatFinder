# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Golden-task manifest regression: regenerate manifests and compare byte-for-byte (§16)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.datasets.builder import build_dataset, dataset_layout
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, ArticleFile, File, Task
from catfinder.db.session import create_engine, create_sessionmaker

GOLDEN_DIR = Path(__file__).parent


async def seed_golden(session: AsyncSession) -> int:
    """Create the frozen golden task; returns its task id."""
    task = Task(
        name="golden",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    session.add(task)
    await session.flush()
    article = Article(
        task_id=task.id,
        doi="10.1234/golden",
        doi_display="10.1234/golden",
        title="Golden Paper",
        year=2024,
        journal="J Test",
        publisher="P",
        download_status="downloaded",
        si_status="found",
        review_status="none",
        folder_name="2024_Author_golden-paper_golden",
        discovered_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        retrieval_source="unpaywall",
        score=0.8,
        t_age=0.3,
        t_metric=0.2,
        t_cite=0.3,
    )
    session.add(article)
    await session.flush()
    data = b"%PDF-1.4\n" + b"x" * 12000 + b"\n%%EOF"
    sha256 = hashlib.sha256(data).hexdigest()
    session.add(File(sha256=sha256, size_bytes=len(data), format="pdf", mime="application/pdf"))
    await session.flush()
    session.add(
        ArticleFile(
            article_id=article.id,
            sha256=sha256,
            role="main",
            ordinal=0,
            source="unpaywall",
            source_url="https://example.com/a.pdf",
            original_filename="article.pdf",
            format="pdf",
            size_bytes=len(data),
            status="downloaded",
            validation_result="valid",
        )
    )
    await session.commit()
    return task.id


async def test_golden_manifest(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    async with factory() as session:
        task_id = await seed_golden(session)
        await build_dataset(
            "golden",
            [task_id],
            datasets_root=tmp_path / "datasets",
            session=session,
            run_id=7,
        )
    layout = dataset_layout(tmp_path / "datasets", "golden")
    assert layout.ready.exists()
    assert layout.manifest_csv.read_text(encoding="utf-8") == (
        GOLDEN_DIR / "manifest.csv"
    ).read_text(encoding="utf-8")
    assert layout.manifest_files_csv.read_text(encoding="utf-8") == (
        GOLDEN_DIR / "manifest_files.csv"
    ).read_text(encoding="utf-8")
    await engine.dispose()
