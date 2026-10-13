# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Generic publisher landing route tests (offline respx)."""

from __future__ import annotations

import httpx
import pytest
import respx

from catfinder.db.models import Article
from catfinder.retrieval import publisher_http
from catfinder.retrieval.publisher_http import PublisherHttpSource


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_resolve(url: str) -> list[str]:
        return ["203.0.113.5"]

    monkeypatch.setattr(publisher_http, "resolve_and_validate", fake_resolve)


async def _collect(html: str, *, status: int = 200) -> list:
    source = PublisherHttpSource()
    article = Article(doi="10.1/pub", title="T", landing_page_url="https://example.com/landing")
    with respx.mock:
        respx.get("https://example.com/landing").mock(
            return_value=httpx.Response(status, text=html)
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(article, client)


async def test_citation_pdf_url_priority() -> None:
    html = '<html><meta name="citation_pdf_url" content="https://example.com/a.pdf"></html>'
    result = await _collect(html)
    assert len(result) == 1
    assert result[0].url == "https://example.com/a.pdf"
    assert result[0].route_id == "explicit_pdf_link"


async def test_alternate_link() -> None:
    html = '<html><link rel="alternate" type="application/pdf" href="https://example.com/b.pdf"></html>'
    result = await _collect(html)
    assert result[0].url == "https://example.com/b.pdf"


async def test_reference_pdf_ignored() -> None:
    html = '<html><a href="https://example.com/reference.pdf">Reference</a></html>'
    assert await _collect(html) == []


async def test_no_landing_url() -> None:
    source = PublisherHttpSource()
    async with httpx.AsyncClient() as client:
        assert await source.collect_main(Article(doi="10.1/x", title="T"), client) == []


async def test_404_no_candidates() -> None:
    assert await _collect("<html>404</html>", status=404) == []


async def test_relative_citation_pdf_url_resolved() -> None:
    """A relative citation_pdf_url must be resolved against the landing URL."""
    html = '<html><meta name="citation_pdf_url" content="/a.pdf"></html>'
    result = await _collect(html)
    assert len(result) == 1
    assert result[0].url == "https://example.com/a.pdf"
