# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""SQLAlchemy 2.0 async ORM models for the spec §11 tables."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from catfinder.enums import (
    DownloadStatus,
    FileRole,
    ReviewStatus,
    SiStatus,
)


def utc_now() -> str:
    """Return the current UTC time as ISO-8601 text with a Z suffix."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Base(DeclarativeBase):
    """Declarative base for all CatFinder ORM models."""


class Task(Base):
    """A named task that owns a folder and a task.db."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)
    updated_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class TaskRun(Base):
    """One execution of a task."""

    __tablename__ = "task_runs"
    __table_args__ = (
        Index(
            "uq_task_runs_active",
            "task_id",
            unique=True,
            sqlite_where=text("status NOT IN ('cancelled', 'crashed', 'finished')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    started_at: Mapped[str] = mapped_column(String(24), default=utc_now)
    finished_at: Mapped[str | None] = mapped_column(String(24))
    stop_reason: Mapped[str | None] = mapped_column(String(255))
    discovered_count: Mapped[int] = mapped_column(Integer, default=0)
    scored_count: Mapped[int] = mapped_column(Integer, default=0)
    downloaded_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    blocked_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class TaskConfig(Base):
    """Snapshot of every task setting (spec §4 and §6)."""

    __tablename__ = "task_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    profile: Mapped[str] = mapped_column(String(32), nullable=False, default="literature_archive")
    keyword_groups: Mapped[list[dict[str, object]] | None] = mapped_column(JSON)
    discovery_source_order: Mapped[list[str] | None] = mapped_column(JSON)
    retrieval_source_order: Mapped[list[str] | None] = mapped_column(JSON)
    weight_age: Mapped[float | None] = mapped_column()
    weight_metric: Mapped[float | None] = mapped_column()
    weight_citations: Mapped[float | None] = mapped_column()
    delay_ms: Mapped[int] = mapped_column(Integer, default=0)
    limit_count: Mapped[int | None] = mapped_column(Integer)
    dataset_export: Mapped[bool] = mapped_column(default=False)
    export_scope: Mapped[str] = mapped_column(String(32), default="downloaded")
    storage_mode: Mapped[str] = mapped_column(String(8), default="link")
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    scoring_version: Mapped[str | None] = mapped_column(String(32))
    notes: Mapped[str | None] = mapped_column()


class Preset(Base):
    """A named reusable configuration. official presets are immutable and disabled."""

    __tablename__ = "presets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    is_official: Mapped[bool] = mapped_column(default=False)
    config: Mapped[dict[str, object] | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)
    updated_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class Article(Base):
    """A discovered article and its retrieval state (spec §11)."""

    __tablename__ = "articles"
    __table_args__ = (
        Index(
            "uq_articles_task_doi",
            "task_id",
            "doi",
            unique=True,
            sqlite_where=text("doi IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    doi: Mapped[str | None] = mapped_column(String(255))
    doi_display: Mapped[str | None] = mapped_column(String(255))
    doi_source: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str | None] = mapped_column()
    abstract: Mapped[str | None] = mapped_column()
    journal: Mapped[str | None] = mapped_column(String(255))
    journal_issn: Mapped[str | None] = mapped_column(String(32))
    publisher: Mapped[str | None] = mapped_column(String(255))
    license: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str | None] = mapped_column(String(16))
    type: Mapped[str | None] = mapped_column(String(32))
    year: Mapped[int | None] = mapped_column(Integer)
    publication_date: Mapped[str | None] = mapped_column(String(32))
    date_precision: Mapped[str | None] = mapped_column(String(8))
    authors: Mapped[list[dict[str, object]] | None] = mapped_column(JSON)
    citation_count: Mapped[int | None] = mapped_column(Integer)
    citation_count_as_of: Mapped[str | None] = mapped_column(String(24))
    citations_per_year: Mapped[float | None] = mapped_column()
    impact_metric_value: Mapped[float | None] = mapped_column()
    impact_metric_type: Mapped[str | None] = mapped_column(String(32))
    impact_metric_year: Mapped[int | None] = mapped_column(Integer)
    impact_metric_source: Mapped[str | None] = mapped_column(String(32))
    age_factor: Mapped[float | None] = mapped_column()
    score: Mapped[float | None] = mapped_column()
    scoring_version: Mapped[str | None] = mapped_column(String(32))
    t_age: Mapped[float | None] = mapped_column()
    t_metric: Mapped[float | None] = mapped_column()
    t_cite: Mapped[float | None] = mapped_column()
    data_missing: Mapped[int] = mapped_column(Integer, default=0)
    is_oa: Mapped[bool | None] = mapped_column()
    oa_status: Mapped[str | None] = mapped_column(String(16))
    version_type: Mapped[str | None] = mapped_column(String(16))
    is_retracted: Mapped[bool | None] = mapped_column()
    source_found: Mapped[str | None] = mapped_column(String(64))
    retrieval_source: Mapped[str | None] = mapped_column(String(64))
    landing_page_url: Mapped[str | None] = mapped_column()
    pdf_url_used: Mapped[str | None] = mapped_column()
    folder_path: Mapped[str | None] = mapped_column()
    folder_name: Mapped[str | None] = mapped_column(String(255))
    download_status: Mapped[str] = mapped_column(
        String(16), default=DownloadStatus.PENDING.value, nullable=False
    )
    si_status: Mapped[str] = mapped_column(
        String(16), default=SiStatus.NOT_ATTEMPTED.value, nullable=False
    )
    review_status: Mapped[str] = mapped_column(
        String(16), default=ReviewStatus.NONE.value, nullable=False
    )
    fail_reason: Mapped[str | None] = mapped_column(String(64))
    duplicate_of_article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"))
    discovered_at: Mapped[str | None] = mapped_column(String(24))
    downloaded_at: Mapped[str | None] = mapped_column(String(24))
    updated_at: Mapped[str | None] = mapped_column(String(24))


class File(Base):
    """A stored blob, deduplicated by SHA-256 (spec §11)."""

    __tablename__ = "files"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    mime: Mapped[str | None] = mapped_column(String(128))
    format: Mapped[str | None] = mapped_column(String(32))
    first_seen_path: Mapped[str | None] = mapped_column()
    first_seen_at: Mapped[str | None] = mapped_column(String(24))


class ArticleFile(Base):
    """A file attached to an article with role and ordinal (spec §11)."""

    __tablename__ = "article_files"
    __table_args__ = (
        UniqueConstraint("article_id", "role", "ordinal", name="uq_article_files_role_ordinal"),
        UniqueConstraint("article_id", "sha256", name="uq_article_files_sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    sha256: Mapped[str] = mapped_column(ForeignKey("files.sha256", ondelete="RESTRICT"))
    role: Mapped[str] = mapped_column(String(16), default=FileRole.MAIN.value, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str | None] = mapped_column(String(64))
    source_url: Mapped[str | None] = mapped_column()
    final_url: Mapped[str | None] = mapped_column()
    original_filename: Mapped[str | None] = mapped_column()
    format: Mapped[str | None] = mapped_column(String(32))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(String(32))
    validation_result: Mapped[str | None] = mapped_column(String(64))
    version_type: Mapped[str | None] = mapped_column(String(16))
    adapter_id: Mapped[str | None] = mapped_column(String(64))
    route_id: Mapped[str | None] = mapped_column(String(64))
    license_raw: Mapped[str | None] = mapped_column()
    downloaded_at: Mapped[str | None] = mapped_column(String(24))


class Journal(Base):
    """A per-task snapshot of journal metric data (spec §11)."""

    __tablename__ = "journals"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    issn: Mapped[str | None] = mapped_column(String(32))
    publisher: Mapped[str | None] = mapped_column(String(255))
    metric_type: Mapped[str | None] = mapped_column(String(32))
    metric_value: Mapped[float | None] = mapped_column()
    metric_year: Mapped[int | None] = mapped_column(Integer)
    metric_source: Mapped[str | None] = mapped_column(String(32))


class FetchCandidate(Base):
    """A candidate URL for a file fetch (spec §11)."""

    __tablename__ = "fetch_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    role: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str | None] = mapped_column(String(64))
    adapter_id: Mapped[str | None] = mapped_column(String(64))
    route_id: Mapped[str | None] = mapped_column(String(64))
    url: Mapped[str | None] = mapped_column()
    landing_page_url: Mapped[str | None] = mapped_column()
    format_hint: Mapped[str | None] = mapped_column(String(32))
    mime_hint: Mapped[str | None] = mapped_column(String(64))
    version_type: Mapped[str | None] = mapped_column(String(16))
    license_raw: Mapped[str | None] = mapped_column()
    access_basis: Mapped[str | None] = mapped_column(String(64))
    priority: Mapped[int] = mapped_column(Integer, default=0)
    requires_entitlement: Mapped[bool | None] = mapped_column()
    declared_blocked: Mapped[bool | None] = mapped_column()
    block_reason_code: Mapped[str | None] = mapped_column(String(64))
    block_reason: Mapped[str | None] = mapped_column()
    discovered_from: Mapped[list[dict[str, object]] | None] = mapped_column(JSON)
    status: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class FetchAttempt(Base):
    """A single fetch attempt and its outcome (spec §11)."""

    __tablename__ = "fetch_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("fetch_candidates.id"))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    role: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str | None] = mapped_column(String(64))
    adapter_id: Mapped[str | None] = mapped_column(String(64))
    route_id: Mapped[str | None] = mapped_column(String(64))
    url_tried: Mapped[str | None] = mapped_column()
    final_url: Mapped[str | None] = mapped_column()
    http_status: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str | None] = mapped_column(String(32))
    response_mime: Mapped[str | None] = mapped_column(String(64))
    content_length: Mapped[int | None] = mapped_column(Integer)
    bytes_received: Mapped[int | None] = mapped_column(Integer)
    redirect_count: Mapped[int | None] = mapped_column(Integer)
    retry_after: Mapped[str | None] = mapped_column(String(64))
    validation_result: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column()
    block_reason_code: Mapped[str | None] = mapped_column(String(64))
    block_reason: Mapped[str | None] = mapped_column()
    retryable: Mapped[bool | None] = mapped_column()
    attempt_no: Mapped[int] = mapped_column(Integer, default=1)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    attempted_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class ReviewAction(Base):
    """A manual review decision on an article (spec §11)."""

    __tablename__ = "review_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column()
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class SearchProgress(Base):
    """Stop/resume watermark per task, source and keyword group (spec §11)."""

    __tablename__ = "search_progress"
    __table_args__ = (
        UniqueConstraint("task_id", "source", "keyword_group_hash", name="uq_search_progress"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    keyword_group_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    newest_seen: Mapped[str | None] = mapped_column(String(32))
    oldest_seen: Mapped[str | None] = mapped_column(String(32))
    watermark: Mapped[str | None] = mapped_column(String(32))
    counter: Mapped[int] = mapped_column(Integer, default=0)
    stop_reason: Mapped[str | None] = mapped_column(String(64))


class MatchLog(Base):
    """Record of a field-level match during DOI recovery (spec §11)."""

    __tablename__ = "match_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    field: Mapped[str] = mapped_column(String(32), nullable=False)
    source_value: Mapped[str | None] = mapped_column()
    matched_value: Mapped[str | None] = mapped_column()
    similarity: Mapped[float | None] = mapped_column()
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)


class ExportHistory(Base):
    """Record of a dataset export (spec §11)."""

    __tablename__ = "export_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    dataset_name: Mapped[str] = mapped_column(String(255), nullable=False)
    run_id: Mapped[int | None] = mapped_column(Integer)
    exported_at: Mapped[str] = mapped_column(String(24), default=utc_now)
    counts: Mapped[dict[str, object] | None] = mapped_column(JSON)


class Operation(Base):
    """A durable long-running maintenance operation (Iteration 6)."""

    __tablename__ = "operations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    target: Mapped[str] = mapped_column(String(255), nullable=False)
    progress: Mapped[dict[str, object] | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)
    started_at: Mapped[str | None] = mapped_column(String(24))
    finished_at: Mapped[str | None] = mapped_column(String(24))
    error: Mapped[dict[str, object] | None] = mapped_column(JSON)
    result: Mapped[dict[str, object] | None] = mapped_column(JSON)


class RunEvent(Base):
    """A per-run sequenced application event (Iteration 6 WebSocket)."""

    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_run_events_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("task_runs.id"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict[str, object] | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(24), default=utc_now)
