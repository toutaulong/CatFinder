# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""OpenAlex adapter: OQL at the API root, cursor paging, optional key (spec §5)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from catfinder.core.ratelimit import RateLimiter
from catfinder.discovery.doi import canonicalize_doi
from catfinder.discovery.http import get_with_retry
from catfinder.discovery.queries import (
    DatePrecision,
    KeywordGroup,
    SourceRecord,
    translate,
)
from catfinder.enums import OaStatus, VersionType

BASE_URL = "https://api.openalex.org/works"

_OA_STATUS_MAP: dict[str, OaStatus] = {
    "gold": OaStatus.GOLD,
    "green": OaStatus.GREEN,
    "hybrid": OaStatus.HYBRID,
    "bronze": OaStatus.BRONZE,
    "closed": OaStatus.CLOSED,
    # Diamond is gold OA with no APC; preserved as a distinct value (§2).
    "diamond": OaStatus.DIAMOND,
}

_VERSION_MAP: dict[str, VersionType] = {
    "publishedVersion": VersionType.PUBLISHED,
    "acceptedVersion": VersionType.ACCEPTED,
    "submittedVersion": VersionType.PREPRINT,
}


def _reconstruct_abstract(inverted: dict[str, list[int]] | None) -> str | None:
    if not inverted:
        return None
    positions: dict[int, str] = {}
    for word, word_positions in inverted.items():
        for position in word_positions:
            positions[position] = word
    return " ".join(positions[index] for index in sorted(positions))


def _date_precision(value: str | None) -> DatePrecision | None:
    if value is None:
        return None
    if len(value) == 4:
        return "year"
    if len(value) == 7:
        return "month"
    # A full YYYY-01-01 may be year-only normalization; do not assume day precision.
    if value.endswith("-01-01"):
        return "year"
    return "day"


def _surname(name: str) -> str | None:
    parts = name.split()
    return parts[-1] if parts else None


class OpenAlexSource:
    """Discover works via OQL with cursor pagination."""

    source = "openalex"

    def __init__(
        self,
        client: httpx.AsyncClient,
        limiter: RateLimiter,
        api_key: str | None = None,
    ) -> None:
        self._client = client
        self._limiter = limiter
        self._api_key = api_key

    async def search(self, group: KeywordGroup) -> AsyncIterator[SourceRecord]:
        query = translate(group, self.source)
        cursor: str | None = "*"
        while True:
            params: dict[str, str] = {
                "filter": query.rendered,
                "per_page": "100",
                "sort": "publication_date:desc",
            }
            if self._api_key is not None:
                params["api_key"] = self._api_key
            if cursor is not None:
                params["cursor"] = cursor
            response = await get_with_retry(
                self._client, self._limiter, self.source, BASE_URL, params=params
            )
            data = response.json()
            for work in data.get("results", []):
                record = self._parse(work)
                if record is not None:
                    yield record
            cursor = (data.get("meta") or {}).get("next_cursor")
            if not cursor:
                break

    def _parse(self, work: dict[str, Any]) -> SourceRecord | None:
        source_id = work.get("id") or (work.get("ids") or {}).get("openalex")
        if not source_id:
            return None

        raw_doi = work.get("doi") or (work.get("ids") or {}).get("doi")
        doi = canonicalize_doi(raw_doi) if raw_doi else None

        authors: list[str] = []
        for authorship in work.get("authorships", []):
            name = (authorship.get("author") or {}).get("display_name")
            if name:
                authors.append(str(name))
        first = next(
            (a for a in work.get("authorships", []) if a.get("author_position") == "first"),
            None,
        )
        first_name = (first.get("author") or {}).get("display_name") if first else None
        first_author_surname = _surname(first_name) if first_name else None

        location = work.get("primary_location") or {}
        best_oa = work.get("best_oa_location") or {}
        source_info = location.get("source") or {}

        oa_status = _OA_STATUS_MAP.get(
            work.get("open_access", {}).get("oa_status"), OaStatus.UNKNOWN
        )
        version_value = location.get("version")
        version_type = _VERSION_MAP.get(version_value) if isinstance(version_value, str) else None

        return SourceRecord(
            source=self.source,
            source_id=source_id,
            doi=doi,
            doi_display=raw_doi,
            title=work.get("title") or work.get("display_name"),
            abstract=_reconstruct_abstract(work.get("abstract_inverted_index")),
            authors=authors,
            first_author_surname=first_author_surname,
            journal=source_info.get("display_name"),
            issn=source_info.get("issn_l") or source_info.get("issn"),
            publisher=source_info.get("host_organization_name"),
            license=location.get("license"),
            language=work.get("language"),
            type=work.get("type"),
            year=work.get("publication_year"),
            publication_date=work.get("publication_date"),
            date_precision=_date_precision(work.get("publication_date")),
            citation_count=work.get("cited_by_count"),
            oa_status=oa_status,
            is_oa=work.get("open_access", {}).get("is_oa"),
            version_type=version_type,
            is_retracted=work.get("is_retracted"),
            # Prefer the best-OA location (repository/PMC) over the primary
            # (publisher) location so retrieval targets a downloadable copy
            # instead of a bot-protected ScienceDirect/ACS landing page.
            landing_page_url=best_oa.get("landing_page_url") or location.get("landing_page_url"),
            pdf_url_used=best_oa.get("pdf_url") or location.get("pdf_url"),
            provenance={"openalex_id": source_id},
        )
