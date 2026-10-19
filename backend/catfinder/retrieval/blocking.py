# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Attempt outcomes and declarative skips, distinct from article state (spec §7)."""

from __future__ import annotations

from pydantic import BaseModel

from catfinder.enums import FetchOutcome
from catfinder.retrieval import validate


class BlockInfo(BaseModel):
    """A single route attempt or declarative skip, recorded as ``fetch_outcome``."""

    outcome: FetchOutcome
    http_status: int | None = None
    retryable: bool = False
    retry_after: str | None = None
    block_reason_code: str | None = None
    block_reason: str | None = None


def classify_block(
    status: int | None,
    headers: dict[str, str] | None = None,
    body_hint: str | None = None,
) -> BlockInfo:
    """Classify an attempt outcome status-first, then by body shape on HTTP 200."""
    headers = headers or {}
    outcome = validate.classify_response(status)
    retryable = status is not None and (status == 429 or status >= 500)
    retry_after = headers.get("Retry-After") or headers.get("X-RateLimit-Retry-After")
    block_reason_code: str | None = None
    block_reason: str | None = None
    if status in (401, 403) and validate.looks_like_bot_challenge(headers, body_hint):
        outcome = FetchOutcome.CHALLENGE
        block_reason_code = "cf_challenge"
        block_reason = "publisher bot challenge (Cloudflare/CAPTCHA)"
    if status == 200 and body_hint is not None:
        body_outcome = validate.classify_html_body(body_hint)
        if body_outcome is not FetchOutcome.SUCCESS:
            outcome = body_outcome
    return BlockInfo(
        outcome=outcome,
        http_status=status,
        retryable=retryable,
        retry_after=retry_after,
        block_reason_code=block_reason_code,
        block_reason=block_reason,
    )


def declared_block(reason_code: str, reason_text: str) -> BlockInfo:
    """Build a zero-request declarative block (no HTTP status, zero bytes)."""
    return BlockInfo(
        outcome=FetchOutcome.DECLARED_BLOCKED,
        http_status=None,
        retryable=False,
        block_reason_code=reason_code,
        block_reason=reason_text,
    )
