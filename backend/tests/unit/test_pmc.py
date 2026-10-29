# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""PMC OA provider tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.db.models import Article
from catfinder.retrieval.pmc import PmcSource


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


async def _collect(monkeypatch, data, *, status: int = 200) -> list:
    monkeypatch.setattr("catfinder.retrieval.pmc.resolve_and_validate", _fake_resolve)
    source = PmcSource("tester@example.com")
    with respx.mock:
        respx.get(url__regex=r"https://www\.ncbi\.nlm\.nih\.gov/pmc/utils/idconv/.*").mock(
            return_value=httpx.Response(status, json=data)
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(Article(doi="10.1016/j.example", title="T"), client)


def test_pmcid_parsing() -> None:
    assert PmcSource._pmcid({"records": [{"pmcid": "PMC123456", "doi": "x"}]}) == "PMC123456"
    assert PmcSource._pmcid({"records": [{"doi": "x"}]}) is None
    assert PmcSource._pmcid({"records": []}) is None
    assert PmcSource._pmcid("not-a-dict") is None


async def test_pmc_pdf_candidate(monkeypatch) -> None:
    result = await _collect(monkeypatch, {"records": [{"pmcid": "PMC123456"}]})
    assert len(result) == 1
    assert result[0].route_id == "pmc_oa_pdf"
    assert result[0].url == "https://pmc.ncbi.nlm.nih.gov/articles/PMC123456/pdf/"
    assert result[0].format_hint == "pdf"


async def test_no_pmcid_no_candidates(monkeypatch) -> None:
    assert await _collect(monkeypatch, {"records": []}) == []


async def test_404_no_candidates(monkeypatch) -> None:
    assert await _collect(monkeypatch, {}, status=404) == []
