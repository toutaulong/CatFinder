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


async def test_landing_only_no_invented_pdf() -> None:
    result = await _collect(
        {
            "is_oa": True,
            "oa_locations": [{"url": "https://example.com/landing", "version": "acceptedVersion"}],
        }
    )
    assert len(result) == 1
    assert result[0].route_id == "oa_location_landing"
    assert result[0].url is None
    assert result[0].landing_page_url == "https://example.com/landing"
    assert result[0].version_type == "accepted"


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
    assert len(result) == 3


async def test_404_no_candidates() -> None:
    assert await _collect({}, status=404) == []
