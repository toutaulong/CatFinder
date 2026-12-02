# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pydantic wire-schema authority for the REST and WebSocket API (spec §13).

These models are the single source of truth for request/response bodies; the
generated OpenAPI 3.1 and TypeScript types are derived from them.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class _SnakeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Common
# ---------------------------------------------------------------------------


class PageMeta(_SnakeModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class BuildInfo(_SnakeModel):
    version: str
    build: str
    commit: str
    api_version: str
    schema_version: int
    licence: str


class HealthResponse(_SnakeModel):
    status: Literal["ok"] = "ok"
    api_version: str
    started_at: str


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


class TaskConfigSnapshot(_SnakeModel):
    profile: str = "literature_archive"
    keyword_groups: list[dict[str, object]] = Field(default_factory=list)
    discovery_source_order: list[str] = Field(default_factory=list)
    retrieval_source_order: list[str] = Field(default_factory=list)
    weight_age: float | None = None
    weight_metric: float | None = None
    weight_citations: float | None = None
    delay_ms: int = 5000
    limit_count: int | None = None
    dataset_export: bool = False
    export_scope: str = "downloaded"
    storage_mode: Literal["link", "copy", "move"] = "link"
    notes: str | None = None


class TaskCreate(_SnakeModel):
    name: str = Field(min_length=1, max_length=255)
    config: TaskConfigSnapshot = Field(default_factory=TaskConfigSnapshot)


class TaskUpdate(_SnakeModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    config: TaskConfigSnapshot | None = None


class TaskResponse(_SnakeModel):
    id: int
    name: str
    created_at: str
    updated_at: str
    config: TaskConfigSnapshot


class TaskListResponse(_SnakeModel):
    items: list[TaskResponse]
    meta: PageMeta


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


class RunCounters(_SnakeModel):
    discovered: int = 0
    scored: int = 0
    downloaded: int = 0
    failed: int = 0
    blocked: int = 0


class RunResponse(_SnakeModel):
    id: int
    task_id: int
    status: str
    stage: str
    started_at: str | None
    finished_at: str | None
    stop_reason: str | None
    counters: RunCounters


class RunListResponse(_SnakeModel):
    items: list[RunResponse]
    meta: PageMeta


class LogEntry(_SnakeModel):
    level: str
    message: str
    timestamp: str


class RunSnapshot(_SnakeModel):
    run: RunResponse
    last_seq: int
    log_entries: list[LogEntry]


# ---------------------------------------------------------------------------
# Articles
# ---------------------------------------------------------------------------


class ArticleResponse(_SnakeModel):
    id: int
    task_id: int
    doi: str | None
    doi_display: str | None
    doi_source: str | None
    title: str | None
    abstract: str | None
    journal: str | None
    journal_issn: str | None
    publisher: str | None
    license: str | None
    language: str | None
    type: str | None
    year: int | None
    publication_date: str | None
    authors: list[dict[str, object]] | None
    citation_count: int | None
    citations_per_year: float | None
    impact_metric_value: float | None
    impact_metric_type: str | None
    impact_metric_year: int | None
    impact_metric_source: str | None
    score: float | None
    scoring_version: str | None
    t_age: float | None
    t_metric: float | None
    t_cite: float | None
    is_oa: bool | None
    oa_status: str | None
    version_type: str | None
    is_retracted: bool | None
    source_found: str | None
    retrieval_source: str | None
    landing_page_url: str | None
    download_status: str
    si_status: str
    review_status: str
    fail_reason: str | None
    discovered_at: str | None
    downloaded_at: str | None


class ArticleListResponse(_SnakeModel):
    items: list[ArticleResponse]
    meta: PageMeta


class AttachResponse(_SnakeModel):
    article_id: int
    role: str
    file_id: int | None
    file_name: str | None
    status: str


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------

Resolution = Literal["attached_file", "confirmed_identity", "acknowledged_unavailable"]


class ResolveRequest(_SnakeModel):
    resolution: Resolution
    reason: str | None = None


class SkipRequest(_SnakeModel):
    reason: str | None = None


class ReviewResponse(_SnakeModel):
    article_id: int
    review_status: str
    action: str
    created_at: str


class ReviewItem(_SnakeModel):
    article: ArticleResponse
    routes: list[str]
    group: str


class ReviewListResponse(_SnakeModel):
    items: list[ReviewItem]
    meta: PageMeta


class MatchCandidate(_SnakeModel):
    article_id: int
    doi: str | None
    title: str | None
    similarity: float | None


class FileMatchResponse(_SnakeModel):
    matched: bool
    candidates: list[MatchCandidate]


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


class SettingsResponse(_SnakeModel):
    log_level: str
    prevent_sleep: bool
    fullscreen: bool
    display_introduction: bool
    configured: bool
    output_root: str | None
    credentials_configured: dict[str, bool]


class SettingsPatch(_SnakeModel):
    contact_email: str | None = None
    output_root: str | None = None
    log_level: str | None = None
    prevent_sleep: bool | None = None
    fullscreen: bool | None = None
    display_introduction: bool | None = None
    # credential semantics: absent = preserve, non-empty = replace, explicit null = remove
    core_api_key: str | None = None
    openalex_api_key: str | None = None
    springer_nature_api_key: str | None = None
    elsevier_api_key: str | None = None


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------


class PresetResponse(_SnakeModel):
    id: int
    name: str
    is_official: bool
    disabled: bool
    config: dict[str, object] | None = None
    created_at: str
    updated_at: str


class PresetListResponse(_SnakeModel):
    items: list[PresetResponse]


class PresetCreate(_SnakeModel):
    name: str
    source_preset_id: int | None = None


class PresetPatch(_SnakeModel):
    name: str | None = None
    config: dict[str, object] | None = None


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------


class DatasetScope(_SnakeModel):
    kind: Literal["downloaded", "with_si", "score_threshold", "doi_list"]
    score_threshold: float | None = None
    dois: list[str] | None = None


class DatasetExportRequest(_SnakeModel):
    scope: DatasetScope
    source_task_ids: list[int] = Field(default_factory=list)
    mode: Literal["link", "copy", "move"] = "link"
    confirm_replace: bool = False


class DatasetResponse(_SnakeModel):
    name: str
    article_count: int | None
    created_at: str | None
    verified: bool | None


class DatasetListResponse(_SnakeModel):
    items: list[DatasetResponse]


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------


class OperationResponse(_SnakeModel):
    id: str
    type: str
    state: str
    target: str
    progress: dict[str, object] | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    error: dict[str, object] | None
    result: dict[str, object] | None


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------


class CatalogueRefreshRequest(_SnakeModel):
    openalex_key: str | None = None


class CatalogueImportResponse(_SnakeModel):
    imported: int
    skipped: int


# ---------------------------------------------------------------------------
# Sources / network
# ---------------------------------------------------------------------------


class NetworkTestRequest(_SnakeModel):
    source_ids: list[str]


class SourceTestResult(_SnakeModel):
    source_id: str
    state: str
    latency_ms: int | None
    message: str | None


class NetworkTestResponse(_SnakeModel):
    results: list[SourceTestResult]


class SourceStatusResponse(_SnakeModel):
    source_id: str
    state: str
    message: str | None


class SourcesStatusResponse(_SnakeModel):
    sources: list[SourceStatusResponse]


class RateLimitEntry(_SnakeModel):
    source_id: str
    min_interval_ms: int
    max_concurrency: int


class RateLimitsResponse(_SnakeModel):
    sources: list[RateLimitEntry]


# ---------------------------------------------------------------------------
# WebSocket frames
# ---------------------------------------------------------------------------


class WsAuthFrame(_SnakeModel):
    type: Literal["auth"]
    protocol_version: Literal[1]
    token: str


class WsSubscribeFrame(_SnakeModel):
    type: Literal["subscribe_run"]
    run_id: int
    after_seq: int


class WsAuthOkFrame(_SnakeModel):
    type: Literal["auth_ok"] = "auth_ok"
    protocol_version: Literal[1] = 1
    connection_id: str
    authenticated_at: str


class WsSubscribedFrame(_SnakeModel):
    type: Literal["subscribed"] = "subscribed"
    run_id: int
    requested_after_seq: int
    replay_from_seq: int | None
    replay_through_seq: int


class WsGapFrame(_SnakeModel):
    type: Literal["gap_detected"] = "gap_detected"
    run_id: int
    requested_after_seq: int
    earliest_available_seq: int
    current_seq: int


class WsControlErrorFrame(_SnakeModel):
    type: Literal["control_error"] = "control_error"
    code: str
    message: str
    retryable: bool


# --- Application-event payload models (approved protocol §8) ---


class RunEstimate(_SnakeModel):
    label: str = ""


class RunStorageSummary(_SnakeModel):
    mode: str


class RunProgressPayload(_SnakeModel):
    state: str
    stage: str | None = None
    counters: RunCounters
    estimate: RunEstimate
    storage: RunStorageSummary


class ArticleUpdatedPayload(_SnakeModel):
    change: str
    article: ArticleResponse


class QueueChangedPayload(_SnakeModel):
    remaining_count: int
    delta: int
    article_id: int | None = None
    group: str | None = None
    reason_code: str | None = None


class RunFinishedPayload(_SnakeModel):
    state: str
    stop_reason_code: str | None = None
    stop_reason: str | None = None
    counters: RunCounters
    finished_at: str
    resumable: bool


class ErrorDetail(_SnakeModel):
    code: str
    message: str
    detail: str | None = None


class ErrorPayload(_SnakeModel):
    error: ErrorDetail
    scope: str
    source_id: str | None = None
    article_id: int | None = None
    fatal: bool


# --- Uniform REST error envelope (spec §13) ---


class ErrorBody(_SnakeModel):
    code: str
    message: str
    detail: str | None = None
    retryable: bool = False


class ErrorResponse(_SnakeModel):
    error: ErrorBody


# --- Seven discriminated application events: envelope + typed payload ---


class RunProgressEvent(_SnakeModel):
    type: Literal["run_progress"] = "run_progress"
    run_id: int
    seq: int
    ts: str
    payload: RunProgressPayload


class ArticleUpdatedEvent(_SnakeModel):
    type: Literal["article_updated"] = "article_updated"
    run_id: int
    seq: int
    ts: str
    payload: ArticleUpdatedPayload


class SourceStatusEvent(_SnakeModel):
    type: Literal["source_status"] = "source_status"
    run_id: int
    seq: int
    ts: str
    payload: SourceStatusResponse


class LogLineEvent(_SnakeModel):
    type: Literal["log_line"] = "log_line"
    run_id: int
    seq: int
    ts: str
    payload: LogEntry


class QueueChangedEvent(_SnakeModel):
    type: Literal["queue_changed"] = "queue_changed"
    run_id: int
    seq: int
    ts: str
    payload: QueueChangedPayload


class RunFinishedEvent(_SnakeModel):
    type: Literal["run_finished"] = "run_finished"
    run_id: int
    seq: int
    ts: str
    payload: RunFinishedPayload


class ErrorEvent(_SnakeModel):
    type: Literal["error"] = "error"
    run_id: int
    seq: int
    ts: str
    payload: ErrorPayload


WsEventFrame = Annotated[
    (
        RunProgressEvent
        | ArticleUpdatedEvent
        | SourceStatusEvent
        | LogLineEvent
        | QueueChangedEvent
        | RunFinishedEvent
        | ErrorEvent
    ),
    Field(discriminator="type"),
]


WsServerFrame = Annotated[
    (
        WsAuthOkFrame
        | WsSubscribedFrame
        | WsGapFrame
        | WsControlErrorFrame
        | RunProgressEvent
        | ArticleUpdatedEvent
        | SourceStatusEvent
        | LogLineEvent
        | QueueChangedEvent
        | RunFinishedEvent
        | ErrorEvent
    ),
    Field(discriminator="type"),
]
