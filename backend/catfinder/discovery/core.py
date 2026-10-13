# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""CORE adapter: deduplicated Works search with Bearer auth and offset paging (spec §5)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from catfinder import logging as catlogger
from catfinder.core.ratelimit import RateLimiter
from catfinder.discovery.doi import canonicalize_doi
from catfinder.discovery.http import get_with_retry
from catfinder.discovery.queries import (
    KeywordGroup,
    SourceRecord,
    translate,
)

logger = catlogger.get_logger(__name__)

BASE_URL = "https://api.core.ac.uk/v3/search/works"


def _surname(name: str) -> str | None:
    parts = name.split()
    return parts[-1] if parts else None


class CoreSource:
    """Discover deduplicated Works; disabled without a CORE API key (spec §4)."""

    source = "core"

    def __init__(
        self,
        client: httpx.AsyncClient,
        limiter: RateLimiter,
        api_key: str | None,
    ) -> None:
        self._client = client
        self._limiter = limiter
        self._api_key = api_key

    def _headers(self) -> dict[str, str]:
        assert self._api_key is not None
        return {"Authorization": f"Bearer {self._api_key}"}

    async def search(self, group: KeywordGroup) -> AsyncIterator[SourceRecord]:
        if self._api_key is None:
            logger.warning("CORE is disabled: CORE_API_KEY is not configured; skipping")
            return
        query = translate(group, self.source)
        offset = 0
        while True:
            params: dict[str, str] = {
                "q": query.rendered,
                "limit": "100",
                "offset": str(offset),
            }
            response = await get_with_retry(
                self._client,
                self._limiter,
                self.source,
                BASE_URL,
                params=params,
                headers=self._headers(),
            )
            data = response.json()
            results = data.get("results", [])
            for item in results:
                record = self._parse(item)
                if record is not None:
                    yield record
            total = data.get("totalHits") or 0
            offset += len(results)
            if not results or offset >= total:
                break

    def _parse(self, item: dict[str, Any]) -> SourceRecord | None:
        source_id = item.get("id")
        if source_id is None:
            return None

        raw_doi = item.get("doi")
        doi = canonicalize_doi(raw_doi) if isinstance(raw_doi, str) else None

        authors: list[str] = []
        for author in item.get("authors", []) or []:
            if isinstance(author, dict):
                name = author.get("name")
                if name:
                    authors.append(str(name))
            elif isinstance(author, str) and author:
                authors.append(author)

        year = item.get("yearPublished")
        published = item.get("publishedDate")
        publication_date = (
            published[:10] if isinstance(published, str) and len(published) >= 10 else published
        )

        journals = item.get("journals") or []
        journal = journals[0].get("title") if journals and isinstance(journals[0], dict) else None

        return SourceRecord(
            source=self.source,
            source_id=str(source_id),
            doi=doi,
            doi_display=raw_doi if isinstance(raw_doi, str) else None,
            title=item.get("title"),
            abstract=item.get("abstract") or None,
            authors=authors,
            first_author_surname=_surname(authors[0]) if authors else None,
            journal=journal,
            publisher=item.get("publisher"),
            language=item.get("language"),
            year=year if isinstance(year, int) else None,
            publication_date=publication_date,
            date_precision="year",
            citation_count=item.get("citationCount"),
            provenance={"core_id": str(source_id)},
        )
