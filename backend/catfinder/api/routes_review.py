# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Review queue, resolve/skip, and dropped-file matching routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import func, select

from catfinder.api.contracts import (
    FileMatchResponse,
    MatchCandidate,
    PageMeta,
    ResolveRequest,
    ReviewItem,
    ReviewListResponse,
    ReviewResponse,
    SkipRequest,
)
from catfinder.api.dependencies import SessionDep, require_auth
from catfinder.api.serializers import article_to_response
from catfinder.db.models import Article, FetchAttempt
from catfinder.enums import ReviewStatus
from catfinder.errors import ValidationError
from catfinder.retrieval import review_handoff
from catfinder.services import review as review_service

router = APIRouter(prefix="/review", dependencies=[Depends(require_auth)])


@router.get("", response_model=ReviewListResponse, operation_id="listReview")
async def list_review(
    session: SessionDep,
    task_id: int = Query(..., gt=0),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
) -> ReviewListResponse:
    status = status or ReviewStatus.NEEDS_MANUAL.value
    try:
        status = ReviewStatus(status).value
    except ValueError as exc:
        raise ValidationError(f"unknown review status {status!r}") from exc
    where = (Article.task_id == task_id, Article.review_status == status)
    total = (await session.scalar(select(func.count(Article.id)).where(*where))) or 0
    articles = list(
        await session.scalars(
            select(Article)
            .where(*where)
            .order_by(Article.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    items: list[ReviewItem] = []
    for article in articles:
        routes = list(
            await session.scalars(
                select(FetchAttempt.route_id)
                .where(FetchAttempt.article_id == article.id)
                .distinct()
            )
        )
        items.append(
            ReviewItem(
                article=article_to_response(article),
                routes=[str(r) for r in routes if r],
                group=review_handoff._classify_group(article),
            )
        )
    return ReviewListResponse(
        items=items,
        meta=PageMeta(
            page=page,
            page_size=page_size,
            total_items=total,
            total_pages=(total + page_size - 1) // page_size if total else 0,
        ),
    )


@router.post("/{article_id}/resolve", response_model=ReviewResponse, operation_id="resolveReview")
async def resolve(article_id: int, body: ResolveRequest, session: SessionDep) -> ReviewResponse:
    row = await review_service.resolve(
        session, article_id, resolution=body.resolution, reason=body.reason
    )
    await session.commit()
    return ReviewResponse(
        article_id=article_id,
        review_status=ReviewStatus.RESOLVED.value,
        action="resolve",
        created_at=row.created_at,
    )


@router.post("/{article_id}/skip", response_model=ReviewResponse, operation_id="skipReview")
async def skip(article_id: int, body: SkipRequest, session: SessionDep) -> ReviewResponse:
    row = await review_service.skip(session, article_id, reason=body.reason)
    await session.commit()
    return ReviewResponse(
        article_id=article_id,
        review_status=ReviewStatus.SKIPPED.value,
        action="skip",
        created_at=row.created_at,
    )


@router.post("/match-file", response_model=FileMatchResponse, operation_id="matchReviewFile")
async def match_file(
    session: SessionDep,
    task_id: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
) -> FileMatchResponse:
    matched, candidates = await review_service.match_file(session, task_id, file.filename or "")
    return FileMatchResponse(
        matched=matched,
        candidates=[
            MatchCandidate(
                article_id=c["article_id"] if isinstance(c["article_id"], int) else 0,
                doi=c["doi"] if isinstance(c["doi"], str) else None,
                title=c["title"] if isinstance(c["title"], str) else None,
                similarity=(
                    float(c["similarity"]) if isinstance(c["similarity"], (int, float)) else None
                ),
            )
            for c in candidates
        ],
    )
