# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""DOAJ adapter: versioned v4 search, page paging, no key (spec §5)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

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

BASE_URL = "https://doaj.org/api/v4/search/articles/"
MAX_PAGE_SIZE = 100


def _surname(name: str) -> str | None:
    parts = name.split()
    return parts[-1] if parts else None


def _month_int(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        month = int(value)
    except ValueError:
        return None
    return month if 1 <= month <= 12 else None


class DoajSource:
    """Discover articles via the versioned public search endpoint."""

    source = "doaj"

    def __init__(self, client: httpx.AsyncClient, limiter: RateLimiter) -> None:
        self._client = client
        self._limiter = limiter

    async def search(self, group: KeywordGroup) -> AsyncIterator[SourceRecord]:
        query = translate(group, self.source)
        page = 1
        page_size = MAX_PAGE_SIZE
        while True:
            path = quote(query.rendered, safe=":")
            params: dict[str, str] = {"page": str(page), "pageSize": str(page_size)}
            response = await get_with_retry(
                self._client, self._limiter, self.source, f"{BASE_URL}{path}", params=params
            )
            data = response.json()
            results = data.get("results", [])
            for item in results:
                record = self._parse(item)
                if record is not None:
                    yield record
            total = data.get("total") or 0
            page += 1
            if not results or (page - 1) * page_size >= total:
                break

    def _parse(self, item: dict[str, Any]) -> SourceRecord | None:
        source_id = item.get("id")
        if not source_id:
            return None

        bibjson = item.get("bibjson") or {}
        doi_raw = None
        for identifier in bibjson.get("identifier", []):
            if isinstance(identifier, dict) and identifier.get("type") == "doi":
                doi_raw = identifier.get("id")
                break
        doi = canonicalize_doi(doi_raw) if isinstance(doi_raw, str) else None

        authors: list[str] = []
        for author in bibjson.get("author", []):
            if isinstance(author, dict) and author.get("name"):
                authors.append(str(author["name"]))

        year_value = bibjson.get("year")
        year = int(year_value) if isinstance(year_value, str) and year_value.isdigit() else None
        month = _month_int(bibjson.get("month"))
        precision: DatePrecision = "month" if month is not None else "year"
        publication_date = (
            f"{year:04d}-{month:02d}"
            if year is not None and month is not None
            else str(year) if year is not None else None
        )

        journal_info = bibjson.get("journal") or {}
        issns = journal_info.get("issns") or []
        languages = journal_info.get("language") or []

        landing_page_url = None
        pdf_url_used = None
        for link in bibjson.get("link", []):
            if isinstance(link, dict) and link.get("url"):
                if landing_page_url is None:
                    landing_page_url = link["url"]
                if link.get("content_type") == "pdf":
                    pdf_url_used = link["url"]

        return SourceRecord(
            source=self.source,
            source_id=str(source_id),
            doi=doi,
            doi_display=doi_raw if isinstance(doi_raw, str) else None,
            title=bibjson.get("title"),
            abstract=bibjson.get("abstract"),
            authors=authors,
            first_author_surname=_surname(authors[0]) if authors else None,
            journal=journal_info.get("title"),
            issn=issns[0] if issns else None,
            publisher=journal_info.get("publisher"),
            language=languages[0] if languages else None,
            year=year,
            publication_date=publication_date,
            date_precision=precision,
            landing_page_url=landing_page_url,
            pdf_url_used=pdf_url_used,
            provenance={"doaj_id": str(source_id)},
        )
