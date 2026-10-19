# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""ORM-to-wire projection helpers (never leak local paths, URLs or secrets)."""

from __future__ import annotations

from typing import Literal, cast

from catfinder.api.contracts import (
    ArticleResponse,
    OperationResponse,
    RunCounters,
    RunResponse,
    TaskConfigSnapshot,
    TaskResponse,
)
from catfinder.db.models import Article, Operation, Task, TaskConfig, TaskRun


def article_to_response(article: Article) -> ArticleResponse:
    """Project an Article; folder paths and raw candidate URLs are omitted."""
    return ArticleResponse(
        id=article.id,
        task_id=article.task_id,
        doi=article.doi,
        doi_display=article.doi_display,
        doi_source=article.doi_source,
        title=article.title,
        abstract=article.abstract,
        journal=article.journal,
        journal_issn=article.journal_issn,
        publisher=article.publisher,
        license=article.license,
        language=article.language,
        type=article.type,
        year=article.year,
        publication_date=article.publication_date,
        authors=article.authors,
        citation_count=article.citation_count,
        citations_per_year=article.citations_per_year,
        impact_metric_value=article.impact_metric_value,
        impact_metric_type=article.impact_metric_type,
        impact_metric_year=article.impact_metric_year,
        impact_metric_source=article.impact_metric_source,
        score=article.score,
        scoring_version=article.scoring_version,
        t_age=article.t_age,
        t_metric=article.t_metric,
        t_cite=article.t_cite,
        is_oa=article.is_oa,
        oa_status=article.oa_status,
        version_type=article.version_type,
        is_retracted=article.is_retracted,
        source_found=article.source_found,
        retrieval_source=article.retrieval_source,
        landing_page_url=article.landing_page_url,
        download_status=article.download_status,
        si_status=article.si_status,
        review_status=article.review_status,
        fail_reason=article.fail_reason,
        discovered_at=article.discovered_at,
        downloaded_at=article.downloaded_at,
    )


def config_to_snapshot(config: TaskConfig | None) -> TaskConfigSnapshot:
    if config is None:
        return TaskConfigSnapshot()
    return TaskConfigSnapshot(
        profile=config.profile,
        keyword_groups=config.keyword_groups or [],
        discovery_source_order=config.discovery_source_order or [],
        retrieval_source_order=config.retrieval_source_order or [],
        weight_age=config.weight_age,
        weight_metric=config.weight_metric,
        weight_citations=config.weight_citations,
        delay_ms=config.delay_ms,
        limit_count=config.limit_count,
        dataset_export=config.dataset_export,
        export_scope=config.export_scope,
        storage_mode=cast(Literal["link", "copy", "move"], config.storage_mode),
        notes=config.notes,
    )


def task_to_response(task: Task, config: TaskConfig | None) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        name=task.name,
        created_at=task.created_at,
        updated_at=task.updated_at,
        config=config_to_snapshot(config),
    )


def run_to_response(run: TaskRun, *, stage: str = "") -> RunResponse:
    return RunResponse(
        id=run.id,
        task_id=run.task_id,
        status=run.status,
        stage=stage,
        started_at=run.started_at,
        finished_at=run.finished_at,
        stop_reason=run.stop_reason,
        counters=RunCounters(
            discovered=run.discovered_count,
            scored=run.scored_count,
            downloaded=run.downloaded_count,
            failed=run.failed_count,
            blocked=run.blocked_count,
        ),
    )


def operation_to_response(operation: Operation) -> OperationResponse:
    return OperationResponse(
        id=operation.id,
        type=operation.type,
        state=operation.state,
        target=operation.target,
        progress=operation.progress,
        created_at=operation.created_at,
        started_at=operation.started_at,
        finished_at=operation.finished_at,
        error=operation.error,
        result=operation.result,
    )
