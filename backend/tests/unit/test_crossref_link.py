# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Crossref link provider tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.db.models import Article
from catfinder.retrieval.crossref_link import CrossrefLinkSource


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


def _article(doi: str = "10.3390/s23031152") -> Article:
    return Article(doi=doi, title="T")


async def _collect(message: dict, monkeypatch, *, status: int = 200) -> list:
    monkeypatch.setattr("catfinder.retrieval.crossref_link.resolve_and_validate", _fake_resolve)
    source = CrossrefLinkSource()
    with respx.mock:
        respx.get(url__regex=r"https://api\.crossref\.org/works/.*").mock(
            return_value=httpx.Response(status, json={"message": message})
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(_article(), client)


def test_is_main_pdf() -> None:
    assert CrossrefLinkSource._is_main_pdf("https://www.mdpi.com/x/1152/pdf", "unspecified") is True
    assert CrossrefLinkSource._is_main_pdf("https://x.com/a.pdf", "application/pdf") is True
    assert CrossrefLinkSource._is_main_pdf("https://x.com/supp.zip", "application/zip") is False
    assert (
        CrossrefLinkSource._is_main_pdf("https://x.com/supplementary.pdf", "application/pdf")
        is False
    )
    assert CrossrefLinkSource._is_main_pdf("https://x.com/a.xml", "text/xml") is False


async def test_pdf_link_candidate(monkeypatch) -> None:
    result = await _collect(
        {
            "link": [
                {
                    "URL": "https://www.mdpi.com/1424-8220/23/3/1152/pdf",
                    "content-type": "unspecified",
                    "content-version": "vor",
                }
            ]
        },
        monkeypatch,
    )
    assert len(result) == 1
    assert result[0].route_id == "link_pdf"
    assert result[0].role == "main"
    assert result[0].url == "https://www.mdpi.com/1424-8220/23/3/1152/pdf"
    assert result[0].version_type == "published"


async def test_supplementary_skipped(monkeypatch) -> None:
    result = await _collect(
        {
            "link": [
                {"URL": "https://x.com/supp.zip", "content-type": "application/zip"},
                {"URL": "https://x.com/a.pdf", "content-type": "application/pdf"},
            ]
        },
        monkeypatch,
    )
    assert len(result) == 1
    assert result[0].url == "https://x.com/a.pdf"


async def test_no_doi_no_candidates() -> None:
    source = CrossrefLinkSource()
    async with httpx.AsyncClient() as client:
        assert await source.collect_main(Article(doi=None, title="T"), client) == []
