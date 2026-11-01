# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Europe PMC provider tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.db.models import Article
from catfinder.retrieval.europepmc_fulltext import EuropePmcSource


async def _collect(data: dict, *, status: int = 200) -> list:
    source = EuropePmcSource()
    with respx.mock:
        respx.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search").mock(
            return_value=httpx.Response(status, json=data)
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(Article(doi="10.1/epmc", title="T"), client)


async def test_pdf_only_candidate() -> None:
    result = await _collect(
        {
            "resultList": {
                "result": [
                    {
                        "hasPDF": "Y",
                        "fullTextUrlList": {
                            "fullTextUrl": [
                                {"documentStyle": "pdf", "url": "https://example.com/a.pdf"},
                                {"documentStyle": "html", "url": "https://example.com/a.html"},
                            ]
                        },
                    }
                ]
            }
        }
    )
    assert len(result) == 1
    assert result[0].url == "https://example.com/a.pdf"
    assert result[0].version_type == "published"


async def test_manuscript_version() -> None:
    result = await _collect(
        {
            "resultList": {
                "result": [
                    {
                        "hasPDF": "N",
                        "authMan": "Y",
                        "fullTextUrlList": {
                            "fullTextUrl": [
                                {"documentStyle": "pdf", "url": "https://example.com/man.pdf"}
                            ]
                        },
                    }
                ]
            }
        }
    )
    assert result[0].version_type == "repository_manuscript"


async def test_doi_not_treated_as_url() -> None:
    result = await _collect(
        {
            "resultList": {
                "result": [
                    {
                        "doi": "10.1/x",
                        "fullTextUrlList": {"fullTextUrl": [{"documentStyle": "pdf", "url": ""}]},
                    }
                ]
            }
        }
    )
    assert result == []


async def test_mirror_host_gets_priority() -> None:
    result = await _collect(
        {
            "resultList": {
                "result": [
                    {
                        "hasPDF": "Y",
                        "fullTextUrlList": {
                            "fullTextUrl": [
                                {
                                    "documentStyle": "pdf",
                                    "url": "https://onlinelibrary.wiley.com/a.pdf",
                                },
                                {
                                    "documentStyle": "pdf",
                                    "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC1/pdf/",
                                },
                            ]
                        },
                    }
                ]
            }
        }
    )
    by_url = {c.url: c.priority for c in result}
    assert by_url["https://pmc.ncbi.nlm.nih.gov/articles/PMC1/pdf/"] == 10
    assert by_url["https://onlinelibrary.wiley.com/a.pdf"] == 0
