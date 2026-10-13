# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Crossref adapter: bibliographic query, cursor paging, DOI recovery (spec §5)."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from catfinder.core.ratelimit import RateLimiter
from catfinder.discovery.doi import (
    accept_doi_recovery,
    canonicalize_doi,
    normalize_surname,
    title_similarity,
)
from catfinder.discovery.http import get_with_retry
from catfinder.discovery.queries import (
    DatePrecision,
    KeywordGroup,
    SourceRecord,
    translate,
)

BASE_URL = "https://api.crossref.org/works"

# Publication-date preference: the canonical print date wins.
_DATE_FIELDS = ("published-print", "published", "published-online", "issued", "posted")


def _strip_markup(value: str | None) -> str | None:
    if value is None:
        return None
    return " ".join(re.sub(r"<[^>]+>", " ", value).split()) or None


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else None


def _format_date(parts: list[int]) -> tuple[str, DatePrecision]:
    if len(parts) == 1:
        return str(parts[0]), "year"
    if len(parts) == 2:
        return f"{parts[0]:04d}-{parts[1]:02d}", "month"
    return f"{parts[0]:04d}-{parts[1]:02d}-{parts[2]:02d}", "day"


def _license_url(licenses: Any) -> str | None:
    if isinstance(licenses, list) and licenses:
        first = licenses[0]
        if isinstance(first, dict) and first.get("URL"):
            return str(first["URL"])
    return None


class CrossrefSource:
    """Discover works via query.bibliographic with cursor paging and DOI recovery."""

    source = "crossref"

    def __init__(
        self,
        client: httpx.AsyncClient,
        limiter: RateLimiter,
        contact_email: str,
    ) -> None:
        self._client = client
        self._limiter = limiter
        self._contact_email = contact_email

    def _headers(self) -> dict[str, str]:
        return {"User-Agent": f"CatFinder/1.0 (mailto:{self._contact_email})"}

    async def search(self, group: KeywordGroup) -> AsyncIterator[SourceRecord]:
        query = translate(group, self.source)
        # Crossref cannot combine publication-date sort with cursor paging, so
        # cursor paging is used without a sort key (no date watermark stop).
        cursor: str | None = "*"
        while True:
            params: dict[str, str] = {
                "query.bibliographic": query.rendered,
                "rows": "1000",
            }
            if query.filters.get("filter"):
                params["filter"] = query.filters["filter"]
            if cursor is not None:
                params["cursor"] = cursor
            response = await get_with_retry(
                self._client,
                self._limiter,
                self.source,
                BASE_URL,
                params=params,
                headers=self._headers(),
            )
            message = response.json().get("message") or {}
            for item in message.get("items", []):
                record = self._parse(item)
                if record is not None:
                    yield record
            cursor = message.get("next-cursor")
            if not cursor:
                break

    async def recover_doi(
        self, title: str, surname: str, year: int | None
    ) -> tuple[str | None, dict[str, Any]]:
        """Recover a DOI via query.bibliographic using the §5 acceptance rule."""
        params: dict[str, str] = {"query.bibliographic": title, "rows": "5"}
        response = await get_with_retry(
            self._client,
            self._limiter,
            self.source,
            BASE_URL,
            params=params,
            headers=self._headers(),
        )
        items = (response.json().get("message") or {}).get("items", [])

        normalized_surname = normalize_surname(surname)
        decision: dict[str, Any] = {"attempted": len(items), "accepted": False}
        for item in items:
            candidate_title = _first(item.get("title"))
            parts = self._item_date_parts(item)
            candidate_year = parts[0] if parts else None
            candidate_surname = self._first_author_surname(item)
            sim = title_similarity(title, candidate_title or "")
            surname_match = normalized_surname == normalize_surname(candidate_surname or "")
            year_diff = (
                abs(candidate_year - year)
                if candidate_year is not None and year is not None
                else None
            )
            if accept_doi_recovery(sim, surname_match, year_diff):
                doi = canonicalize_doi(item.get("DOI") or "")
                decision.update(
                    {
                        "accepted": True,
                        "doi": doi,
                        "sim": sim,
                        "candidate_title": candidate_title,
                    }
                )
                return doi, decision
        return None, decision

    def _parse(self, item: dict[str, Any]) -> SourceRecord | None:
        raw_doi = item.get("DOI")
        if not raw_doi:
            return None
        doi = canonicalize_doi(str(raw_doi))
        if doi is None:
            return None
        doi_text = str(raw_doi)

        title = _first(item.get("title"))
        parts = self._item_date_parts(item)
        publication_date, precision = _format_date(parts) if parts else (None, None)
        year = parts[0] if parts else None

        authors: list[str] = []
        for author in item.get("author", []):
            if author.get("name"):
                authors.append(str(author["name"]))
            elif author.get("family"):
                name = " ".join(str(p) for p in (author.get("given"), author.get("family")) if p)
                authors.append(name)
        first_author_surname = self._first_author_surname(item)

        return SourceRecord(
            source=self.source,
            source_id=doi_text,
            doi=doi,
            doi_display=doi_text,
            title=title,
            abstract=_strip_markup(item.get("abstract")),
            authors=authors,
            first_author_surname=first_author_surname,
            journal=_first(item.get("container-title")),
            issn=_first(item.get("ISSN")),
            publisher=item.get("publisher"),
            license=_license_url(item.get("license")),
            language=item.get("language"),
            type=item.get("type"),
            year=year,
            publication_date=publication_date,
            date_precision=precision,
            citation_count=item.get("is-referenced-by-count"),
            is_retracted=bool(item.get("update-to")),
            landing_page_url=item.get("URL"),
            provenance={"crossref_doi": doi_text},
        )

    def _item_date_parts(self, item: dict[str, Any]) -> list[int] | None:
        for field in _DATE_FIELDS:
            parts = (item.get(field) or {}).get("date-parts") or []
            if parts and parts[0] and all(isinstance(p, int) for p in parts[0]):
                return [int(p) for p in parts[0]]
        return None

    @staticmethod
    def _first_author_surname(item: dict[str, Any]) -> str | None:
        for author in item.get("author", []):
            if author.get("sequence") == "first":
                if author.get("family"):
                    return str(author["family"])
                if author.get("name"):
                    name_parts = str(author["name"]).split()
                    return name_parts[-1] if name_parts else None
        return None
