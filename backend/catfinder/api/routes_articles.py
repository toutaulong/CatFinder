# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Article list/projection, targeted retry, and multipart/URL attachment routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy import Select, func, select

from catfinder.api.contracts import (
    ArticleListResponse,
    AttachResponse,
    PageMeta,
    RunResponse,
)
from catfinder.api.dependencies import SessionDep, get_runtime, require_auth
from catfinder.api.serializers import article_to_response, run_to_response
from catfinder.db.models import Article, Task, TaskRun
from catfinder.enums import DownloadStatus, ReviewStatus, SiStatus
from catfinder.errors import (
    ConflictError,
    MediaTypeUnsupportedError,
    NotFoundError,
    PayloadTooLargeError,
    ServiceUnavailableError,
    ValidationError,
)
from catfinder.retrieval.pinned_transport import pinned_client
from catfinder.retrieval.url_safety import resolve_and_validate_host
from catfinder.services import review as review_service
from catfinder.storage.paths import task_root as task_root_path

router = APIRouter(prefix="/articles", dependencies=[Depends(require_auth)])

_SORT_FIELDS = {"id", "score", "year", "citation_count", "title"}
_FILTER_KEYS = {"doi", "download_status", "review_status", "si_status", "text"}
_STATUS_ENUMS = {
    "download_status": DownloadStatus,
    "review_status": ReviewStatus,
    "si_status": SiStatus,
}


@router.get("", response_model=ArticleListResponse, operation_id="listArticles")
async def list_articles(
    session: SessionDep,
    task_id: int = Query(..., gt=0),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    filter: str | None = Query(None),
    sort: str | None = Query(None),
) -> ArticleListResponse:
    query = select(Article).where(Article.task_id == task_id)
    query = _apply_filter(query, filter)
    query = _apply_sort(query, sort)
    total = (
        await session.scalar(select(func.count(Article.id)).where(Article.task_id == task_id))
    ) or 0
    articles = list(await session.scalars(query.offset((page - 1) * page_size).limit(page_size)))
    return ArticleListResponse(
        items=[article_to_response(a) for a in articles],
        meta=PageMeta(
            page=page,
            page_size=page_size,
            total_items=total,
            total_pages=(total + page_size - 1) // page_size if total else 0,
        ),
    )


@router.post(
    "/{article_id}/retry", response_model=RunResponse, status_code=202, operation_id="retryArticle"
)
async def retry(article_id: int, request: Request) -> RunResponse:
    """Queue an asynchronous targeted retry; returns 202 with a same-task run id."""
    runtime = get_runtime(request)
    dispatcher = runtime.dispatcher
    if dispatcher is None:
        raise ServiceUnavailableError("run dispatcher is not available")
    try:
        _task_id, run_id = await dispatcher.retry(article_id)
    except NotFoundError:
        raise
    except ValidationError as exc:
        raise ConflictError(str(exc)) from exc
    async with runtime.session_factory() as session:
        run = await session.get(TaskRun, run_id)
        if run is None:
            raise NotFoundError(f"run {run_id}")
        return run_to_response(run)


@router.post(
    "/{article_id}/attach",
    response_model=AttachResponse,
    status_code=201,
    operation_id="attachArticle",
)
async def attach(
    article_id: int,
    session: SessionDep,
    request: Request,
    file: Annotated[UploadFile | None, File()] = None,
    source_url: Annotated[str | None, Form()] = None,
    role: Annotated[str, Form()] = "",
) -> AttachResponse:
    runtime = get_runtime(request)
    article = await session.get(Article, article_id)
    if article is None:
        raise NotFoundError(f"article {article_id}")
    task = await session.get(Task, article.task_id)
    task_root = task_root_path(runtime.root, task.name if task else str(article.task_id))
    data = await file.read() if file is not None else None
    async with pinned_client(resolve_and_validate_host, timeout=30.0) as client:
        result = await review_service.attach(
            session,
            article_id,
            role=role,
            file_name=file.filename if file is not None else None,
            data=data,
            source_url=source_url,
            client=client if source_url else None,
            task_root=task_root,
        )
    if not result.ok:
        raise _attach_error(result.fail_reason)
    await session.commit()
    return AttachResponse(
        article_id=article_id,
        role=result.role or role,
        file_id=result.file_id,
        file_name=result.file_name,
        status="attached",
    )


def _attach_error(reason: str | None) -> Exception:
    if reason == "too_large":
        return PayloadTooLargeError("file exceeds the allowed size")
    if reason == "media_type_unsupported":
        return MediaTypeUnsupportedError("unsupported file type")
    if reason == "unsafe_url":
        return ValidationError("unsafe URL")
    return ValidationError(reason or "attach failed")


def _apply_filter(query: Select[tuple[Article]], raw: str | None) -> Select[tuple[Article]]:
    if not raw:
        return query
    for clause in raw.split(","):
        clause = clause.strip()
        if not clause:
            continue
        if ":" not in clause and "=" not in clause:
            raise ValidationError(f"invalid filter clause {clause!r}")
        key, _, value = clause.replace("=", ":", 1).partition(":")
        key = key.strip()
        value = value.strip()
        if key not in _FILTER_KEYS:
            raise ValidationError(f"unknown filter field {key!r}")
        if key in _STATUS_ENUMS:
            try:
                value = _STATUS_ENUMS[key](value).value
            except ValueError as exc:
                raise ValidationError(f"unknown {key} value {value!r}") from exc
            query = query.where(getattr(Article, key) == value)
        elif key == "doi":
            query = query.where(Article.doi == value)
        elif key == "text":
            like = f"%{value}%"
            query = query.where(
                Article.title.ilike(like) | Article.abstract.ilike(like) | Article.doi.ilike(like)
            )
    return query


def _apply_sort(query: Select[tuple[Article]], raw: str | None) -> Select[tuple[Article]]:
    if not raw:
        return query.order_by(Article.score.desc().nullslast(), Article.id)
    field = raw[1:] if raw.startswith("-") else raw
    if field not in _SORT_FIELDS:
        raise ValidationError(f"unknown sort field {field!r}")
    column = getattr(Article, field)
    return query.order_by(column.desc() if raw.startswith("-") else column.asc())
