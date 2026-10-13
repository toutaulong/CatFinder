# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Europe PMC adapter: REST search, core result type, cursor paging (spec §5)."""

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
from catfinder.errors import CatfinderError

BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


class IncompleteEnvelopeError(CatfinderError):
    """An HTTP-200 response missing its result envelope; safe to retry."""

    code = "incomplete_envelope"
    retryable = True


class EuropePmcSource:
    """Discover articles via the core search result type with cursor paging."""

    source = "europepmc"

    def __init__(self, client: httpx.AsyncClient, limiter: RateLimiter) -> None:
        self._client = client
        self._limiter = limiter

    async def search(self, group: KeywordGroup) -> AsyncIterator[SourceRecord]:
        query = translate(group, self.source)
        cursor: str | None = "*"
        while True:
            params: dict[str, str] = {
                "query": query.rendered,
                "format": "json",
                "resultType": "core",
                "pageSize": "100",
            }
            if cursor is not None:
                params["cursorMark"] = cursor
            data = None
            for _ in range(3):
                response = await get_with_retry(
                    self._client, self._limiter, self.source, BASE_URL, params=params
                )
                data = response.json()
                if data.get("resultList") is not None:
                    break
            if data is None or data.get("resultList") is None:
                raise IncompleteEnvelopeError("Europe PMC returned an incomplete envelope")
            result_list = data["resultList"]
            for item in result_list.get("result", []):
                record = self._parse(item)
                if record is not None:
                    yield record
            cursor = data.get("nextCursorMark")
            if not cursor or not result_list.get("result"):
                break

    def _parse(self, item: dict[str, Any]) -> SourceRecord | None:
        source_id = item.get("id")
        if not source_id:
            return None

        raw_doi = item.get("doi")
        doi = canonicalize_doi(raw_doi) if isinstance(raw_doi, str) else None

        authors: list[str] = []
        author_list = (item.get("authorList") or {}).get("author") or []
        for author in author_list:
            if isinstance(author, dict):
                name = author.get("fullName") or author.get("lastName")
                if name:
                    authors.append(str(name))
        if not authors and item.get("authorString"):
            authors = [
                part.strip() for part in str(item["authorString"]).split(",") if part.strip()
            ]

        first_author_surname = None
        if author_list and isinstance(author_list[0], dict):
            first_author_surname = author_list[0].get("lastName")
        elif authors:
            name_parts = authors[0].split()
            first_author_surname = name_parts[-1] if name_parts else None

        pub_year = item.get("pubYear")
        first_pub = item.get("firstPublicationDate")
        publication_date: str | None
        precision: DatePrecision
        if isinstance(first_pub, str) and len(first_pub) >= 10:
            publication_date = first_pub[:10]
            precision = "day"
        else:
            publication_date = str(pub_year) if pub_year else None
            precision = "year"
        year = int(pub_year) if isinstance(pub_year, str) and pub_year.isdigit() else None

        landing_page_url = None
        pdf_url_used = None
        for url in (item.get("fullTextUrlList") or {}).get("fullTextUrl", []):
            if isinstance(url, dict) and url.get("url"):
                if landing_page_url is None:
                    landing_page_url = url["url"]
                if url.get("documentStyle") == "pdf":
                    pdf_url_used = url["url"]

        is_oa = item.get("isOpenAccess") == "Y" or None

        journal_info = item.get("journalInfo") or {}
        journal_obj = journal_info.get("journal") or {}
        journal = item.get("journalTitle") or journal_obj.get("title")
        issn = _first_issn(item.get("journalIssn")) or journal_obj.get("issn")

        return SourceRecord(
            source=self.source,
            source_id=str(source_id),
            doi=doi,
            doi_display=raw_doi if isinstance(raw_doi, str) else None,
            title=item.get("title"),
            abstract=item.get("abstractText"),
            authors=authors,
            first_author_surname=first_author_surname,
            journal=journal,
            issn=issn,
            language=item.get("language"),
            type=item.get("pubType"),
            year=year,
            publication_date=publication_date,
            date_precision=precision,
            citation_count=item.get("citedByCount"),
            is_oa=is_oa,
            landing_page_url=landing_page_url,
            pdf_url_used=pdf_url_used,
            provenance={"europepmc_id": str(source_id)},
        )


def _first_issn(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parts = [part.strip() for part in value.split(";") if part.strip()]
    return parts[0] if parts else None
