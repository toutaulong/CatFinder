# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""CORE provider tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.db.models import Article
from catfinder.retrieval.core_dl import CoreSource


def _article(doi: str = "10.1/core") -> Article:
    return Article(doi=doi, title="T")


async def test_no_key_disabled_zero_requests() -> None:
    source = CoreSource(None)
    assert source.enabled() is False
    with respx.mock:
        async with httpx.AsyncClient() as client:
            assert await source.collect_main(_article(), client) == []
        assert len(respx.calls) == 0


async def test_download_url_only() -> None:
    source = CoreSource("secret")
    with respx.mock:
        route = respx.get("https://api.core.ac.uk/v3/search/works").mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "downloadUrl": "https://core.ac.uk/download/1.pdf",
                            "reader": "https://core.ac.uk/reader/1",
                            "display": "https://core.ac.uk/display/1",
                        }
                    ]
                },
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(_article(), client)
    assert len(result) == 1
    assert result[0].route_id == "download_url"
    assert result[0].url == "https://core.ac.uk/download/1.pdf"
    assert route.called


async def test_reader_display_links_not_emitted() -> None:
    source = CoreSource("secret")
    with respx.mock:
        respx.get("https://api.core.ac.uk/v3/search/works").mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "reader": "https://core.ac.uk/reader/1",
                            "display": "https://core.ac.uk/display/1",
                        }
                    ]
                },
            )
        )
        async with httpx.AsyncClient() as client:
            assert await source.collect_main(_article(), client) == []


async def test_429_no_candidates() -> None:
    source = CoreSource("secret")
    with respx.mock:
        respx.get("https://api.core.ac.uk/v3/search/works").mock(
            return_value=httpx.Response(429, headers={"X-RateLimit-Retry-After": "30"})
        )
        async with httpx.AsyncClient() as client:
            assert await source.collect_main(_article(), client) == []
