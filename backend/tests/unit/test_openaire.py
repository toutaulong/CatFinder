# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""OpenAIRE provider tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.db.models import Article
from catfinder.retrieval.openaire import OpenaireSource


async def _collect(data: dict, *, status: int = 200) -> list:
    source = OpenaireSource()
    with respx.mock:
        respx.get("https://api.openaire.eu/search/publications").mock(
            return_value=httpx.Response(status, json=data)
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(Article(doi="10.1/open", title="T"), client)


async def test_fulltext_extracted() -> None:
    result = await _collect(
        {
            "response": {
                "total": 1,
                "results": {
                    "result": [
                        {
                            "pid": [{"$": "10.1/open", "@classid": "doi"}],
                            "fulltext": ["https://example.com/a.pdf"],
                        }
                    ]
                },
            }
        }
    )
    assert len(result) == 1
    assert result[0].url == "https://example.com/a.pdf"
    assert result[0].route_id == "fulltext"


async def test_doi_mismatch_skipped() -> None:
    result = await _collect(
        {
            "response": {
                "total": 1,
                "results": {
                    "result": [
                        {
                            "pid": [{"$": "10.1/OTHER", "@classid": "doi"}],
                            "fulltext": ["https://example.com/a.pdf"],
                        }
                    ]
                },
            }
        }
    )
    assert result == []


async def test_open_without_fulltext_no_candidate() -> None:
    result = await _collect(
        {
            "response": {
                "total": 1,
                "results": {
                    "result": [
                        {"pid": [{"$": "10.1/open", "@classid": "doi"}], "accessright": "OPEN"}
                    ]
                },
            }
        }
    )
    assert result == []


async def test_no_match_total_zero() -> None:
    result = await _collect({"response": {"total": 0, "results": None}})
    assert result == []
