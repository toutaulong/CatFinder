# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Unpaywall provider tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.db.models import Article
from catfinder.retrieval.unpaywall import UnpaywallSource


def _article(doi: str = "10.1/test") -> Article:
    return Article(doi=doi, title="T")


async def _collect(data: dict, *, status: int = 200) -> list:
    source = UnpaywallSource("tester@example.com")
    with respx.mock:
        respx.get(url__regex=r"https://api\.unpaywall\.org/v2/.*").mock(
            return_value=httpx.Response(status, json=data)
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(_article(), client)


async def test_closed_doi_no_candidates() -> None:
    assert await _collect({"is_oa": False, "oa_locations": []}) == []


async def test_direct_pdf_candidate() -> None:
    result = await _collect(
        {
            "is_oa": True,
            "oa_locations": [
                {
                    "url_for_pdf": "https://example.com/a.pdf",
                    "url": "https://example.com/landing",
                    "version": "publishedVersion",
                    "license": "cc-by",
                }
            ],
        }
    )
    assert len(result) == 1
    assert result[0].route_id == "oa_location_pdf"
    assert result[0].url == "https://example.com/a.pdf"
    assert result[0].version_type == "published"
    assert result[0].license_raw == "cc-by"


async def test_landing_only_no_candidate() -> None:
    result = await _collect(
        {
            "is_oa": True,
            "oa_locations": [{"url": "https://example.com/landing", "version": "acceptedVersion"}],
        }
    )
    # A landing-only location has no actionable PDF URL; it is resolved by the
    # publisher_http route (which extracts a PDF link from the page), so the
    # Unpaywall source itself emits no candidate.
    assert result == []


async def test_all_locations_iterated() -> None:
    result = await _collect(
        {
            "is_oa": True,
            "oa_locations": [
                {"url_for_pdf": "https://example.com/1.pdf"},
                {"url_for_pdf": "https://example.com/2.pdf"},
                {"url": "https://example.com/3"},
            ],
        }
    )
    assert len(result) == 2


async def test_404_no_candidates() -> None:
    assert await _collect({}, status=404) == []


async def test_repository_location_gets_priority() -> None:
    result = await _collect(
        {
            "is_oa": True,
            "oa_locations": [
                {"url_for_pdf": "https://publisher.example/a.pdf", "host_type": "publisher"},
                {"url_for_pdf": "https://repo.example/b.pdf", "host_type": "repository"},
            ],
        }
    )
    by_url = {c.url: c.priority for c in result}
    assert by_url["https://repo.example/b.pdf"] == 10
    assert by_url["https://publisher.example/a.pdf"] == 0
