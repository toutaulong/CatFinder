# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Normalized fetch-candidate contract, URL dedup, and deterministic ordering (spec §7)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["main", "si"]

_VERSION_RANK: dict[str, int] = {
    "published": 0,
    "accepted": 1,
    "repository_manuscript": 2,
    "preprint": 3,
    "unknown": 4,
}

_PDF_MIME_HINTS = frozenset({"application/pdf", "pdf", "application/x-pdf"})


class FetchCandidate(BaseModel):
    """One normalized retrieval candidate emitted by a provider or adapter."""

    model_config = ConfigDict(extra="forbid")

    source: str
    adapter_id: str
    route_id: str
    role: Role = "main"
    url: str | None = None
    landing_page_url: str | None = None
    format_hint: str | None = None
    mime_hint: str | None = None
    version_type: str | None = None
    license_raw: str | None = None
    access_basis: str | None = None
    priority: int = 0
    requires_entitlement: bool = False
    declared_blocked: bool = False
    block_reason_code: str | None = None
    block_reason: str | None = None
    # Per-candidate request headers for API-keyed sources (e.g. X-ELS-APIKey).
    # Never persisted; stripped on cross-origin redirects by the URL-safety layer.
    request_headers: dict[str, str] | None = None
    discovered_from: list[dict[str, object]] = Field(default_factory=list)


def normalize_url(url: str) -> str | None:
    """Lowercase scheme/host, strip the fragment; keep path + query for equality."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme}://{host}{parsed.path or '/'}{query}"


def _provenance(candidate: FetchCandidate) -> dict[str, object]:
    return {
        "source": candidate.source,
        "adapter_id": candidate.adapter_id,
        "route_id": candidate.route_id,
        "url": candidate.url,
    }


def dedupe(candidates: list[FetchCandidate]) -> list[FetchCandidate]:
    """Deduplicate by normalized URL while retaining every ``discovered_from`` path."""
    index: dict[str, int] = {}
    result: list[FetchCandidate] = []
    for candidate in candidates:
        normalized = normalize_url(candidate.url) if candidate.url else None
        key = normalized or f"declared:{candidate.adapter_id}:{candidate.route_id}"
        if key not in index:
            index[key] = len(result)
            result.append(candidate.model_copy(deep=True))
        else:
            merged = result[index[key]]
            merged.discovered_from.append(_provenance(candidate))
    return result


def _is_direct_pdf(candidate: FetchCandidate) -> bool:
    if candidate.format_hint == "pdf":
        return True
    mime = (candidate.mime_hint or "").lower()
    if mime in _PDF_MIME_HINTS:
        return True
    return (candidate.url or "").lower().endswith(".pdf")


def order(candidates: list[FetchCandidate], source_order: Sequence[str]) -> list[FetchCandidate]:
    """Apply the §7 deterministic candidate ordering."""
    source_rank = {source: index for index, source in enumerate(source_order)}

    def key(candidate: FetchCandidate) -> tuple[object, ...]:
        url = normalize_url(candidate.url) if candidate.url else ""
        return (
            source_rank.get(candidate.source, len(source_order)),
            -candidate.priority,
            _VERSION_RANK.get(candidate.version_type or "unknown", 4),
            0 if _is_direct_pdf(candidate) else 1,
            0 if (candidate.url or "").startswith("https://") else 1,
            0 if (candidate.mime_hint or "").lower() in _PDF_MIME_HINTS else 1,
            url,
        )

    return sorted(candidates, key=key)
