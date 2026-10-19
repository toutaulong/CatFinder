# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Offline replay tests for the discovery adapters (spec §5)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

from catfinder.core.ratelimit import RateLimiter
from catfinder.discovery.core import CoreSource
from catfinder.discovery.crossref import CrossrefSource
from catfinder.discovery.dedup import SOURCE_PRECEDENCE, merge
from catfinder.discovery.doaj import DoajSource
from catfinder.discovery.doi import accept_doi_recovery, canonicalize_doi
from catfinder.discovery.europepmc import EuropePmcSource, IncompleteEnvelopeError
from catfinder.discovery.openalex import OpenAlexSource
from catfinder.discovery.queries import KeywordGroup, SourceRecord, translate
from catfinder.enums import OaStatus

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _group() -> KeywordGroup:
    return KeywordGroup(
        operator="or",
        children=[
            KeywordGroup(field="title", terms=["carbon diffusion"]),
            KeywordGroup(field="abstract", terms=["carbon diffusion"]),
        ],
        year_from=2020,
        year_to=2022,
        oa_only=True,
    )


def _openalex_group() -> KeywordGroup:
    return KeywordGroup(
        operator="and",
        field="title_abstract",
        terms=["carbon diffusion"],
        year_from=2020,
        year_to=2022,
        oa_only=True,
    )


# --- per-source translation echo ---


def test_translation_echo_openalex() -> None:
    assert translate(_openalex_group(), "openalex").rendered == (
        'title_and_abstract.search:"carbon diffusion",'
        "publication_year:2020-2022,open_access.is_oa:true"
    )


def test_translation_echo_openalex_work_types() -> None:
    group = _openalex_group().model_copy(update={"work_types": ["article", "preprint"]})
    assert translate(group, "openalex").rendered == (
        'title_and_abstract.search:"carbon diffusion",'
        "publication_year:2020-2022,open_access.is_oa:true,type:article|preprint"
    )


def test_translation_echo_core() -> None:
    assert translate(_group(), "core").rendered == (
        '((title: "carbon diffusion" OR abstract: "carbon diffusion") '
        'AND yearPublished>="2020" AND yearPublished<="2022")'
    )


def test_translation_echo_doaj() -> None:
    assert translate(_group(), "doaj").rendered == (
        '((title: "carbon diffusion" OR abstract: "carbon diffusion") '
        'AND (bibjson.year.exact:"2020" OR bibjson.year.exact:"2021" OR bibjson.year.exact:"2022"))'
    )


def test_translation_echo_europepmc() -> None:
    assert translate(_group(), "europepmc").rendered == (
        '((TITLE: "carbon diffusion" OR ABSTRACT: "carbon diffusion") '
        "AND PUB_YEAR:[2020 TO 2022] AND OPEN_ACCESS:Y)"
    )


def test_translation_echo_crossref_degrades() -> None:
    query = translate(_group(), "crossref")
    assert query.rendered == "carbon diffusion carbon diffusion"
    assert query.filters["filter"] == "from-pub-date:2020-01-01,until-pub-date:2022-12-31"
    assert any("OA-only unsupported" in d for d in query.degraded)


# --- DOI canonicalization and recovery rule ---


def test_canonicalize_doi() -> None:
    assert canonicalize_doi("https://doi.org/10.1000/X") == "10.1000/x"
    assert canonicalize_doi("dx.doi.org/10.1000/xyz") == "10.1000/xyz"
    assert canonicalize_doi("  10.1000/abc.  ") == "10.1000/abc"
    assert canonicalize_doi("   ") is None


def test_accept_doi_recovery_rule() -> None:
    assert accept_doi_recovery(1.0, True, 0) is True  # positive
    assert accept_doi_recovery(1.0, False, 1) is True  # accept_year
    assert accept_doi_recovery(1.0, False, 31) is False  # reject_context
    assert accept_doi_recovery(0.88, True, 0) is False  # reject_title
    assert accept_doi_recovery(0.88, True, None) is False  # ambiguous


# --- union-merge by canonical DOI with provenance ---


def test_merge_by_doi_with_provenance() -> None:
    openalex = SourceRecord(
        source="openalex", source_id="W1", doi="10.1000/X", title="OA title", year=2021
    )
    crossref = SourceRecord(
        source="crossref",
        source_id="10.1000/X",
        doi="https://doi.org/10.1000/X",
        title="CR title",
        year=2022,
    )
    other = SourceRecord(source="doaj", source_id="J1", doi="10.9999/other")

    merged = merge([openalex, crossref, other], SOURCE_PRECEDENCE)
    assert len(merged) == 2
    by_doi = {m.doi: m for m in merged}
    assert by_doi["10.1000/x"].title == "OA title"
    assert by_doi["10.1000/x"].year == 2021
    assert by_doi["10.1000/x"].provenance["title"] == "openalex"
    assert by_doi["10.1000/x"].provenance["year"] == "openalex"


def test_merge_preserves_oa_pdf_and_landing() -> None:
    openalex = SourceRecord(
        source="openalex",
        source_id="W1",
        doi="10.1000/X",
        landing_page_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC1",
        pdf_url_used="https://dspace.mit.edu/x.pdf",
    )
    crossref = SourceRecord(
        source="crossref",
        source_id="10.1000/X",
        doi="10.1000/X",
        landing_page_url="https://www.sciencedirect.com/article",
    )
    merged = merge([openalex, crossref], SOURCE_PRECEDENCE)
    assert len(merged) == 1
    # The best-OA (OpenAlex) pdf/landing win over the publisher (Crossref) URL.
    assert merged[0].pdf_url_used == "https://dspace.mit.edu/x.pdf"
    assert merged[0].landing_page_url == "https://pmc.ncbi.nlm.nih.gov/articles/PMC1"


# --- OpenAlex cursor pagination and parser ---


@respx.mock
async def test_openalex_pagination_and_parse() -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["filter"] = request.url.params.get("filter", "")
        captured["path"] = request.url.path
        return httpx.Response(200, json=load("openalex_page1.json"))

    respx.get("https://api.openalex.org/works").mock(
        side_effect=[
            handler,
            httpx.Response(200, json=load("openalex_page2.json")),
        ]
    )
    source = OpenAlexSource(httpx.AsyncClient(), RateLimiter())
    records = [r async for r in source.search(KeywordGroup(terms=["carbon"]))]
    assert len(records) == 3
    assert len({r.source_id for r in records}) == 3  # no overlap across pages
    first = records[0]
    assert first.doi == "10.1000/example1"
    assert first.oa_status == OaStatus.DIAMOND  # diamond preserved, not mapped to gold
    assert first.first_author_surname == "Smith"
    assert first.pdf_url_used == "https://example.com/1.pdf"
    # Regression guard: OpenAlex is queried via the /works endpoint (not the
    # API root, which returns the directory and no results) and via ``filter``.
    assert captured["path"] == "/works"
    assert captured["filter"] == "default.search:carbon"


# --- Crossref cursor paging, User-Agent mailto and DOI recovery ---


@respx.mock
async def test_crossref_search_and_user_agent() -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["user_agent"] = request.headers.get("User-Agent", "")
        return httpx.Response(200, json=load("crossref_page1.json"))

    respx.get("https://api.crossref.org/works").mock(
        side_effect=[
            handler,
            httpx.Response(200, json={"message": {"items": [], "next-cursor": None}}),
        ]
    )
    source = CrossrefSource(httpx.AsyncClient(), RateLimiter(), "researcher@example.com")
    records = [r async for r in source.search(KeywordGroup(terms=["carbon"]))]
    assert len(records) == 2
    assert records[0].doi == "10.4149/km_2012_4_277"
    assert records[0].first_author_surname == "MADEJ"
    assert "mailto:researcher@example.com" in captured["user_agent"]


@respx.mock
async def test_crossref_recover_doi() -> None:
    respx.get("https://api.crossref.org/works").mock(
        return_value=httpx.Response(200, json=load("crossref_recovery.json"))
    )
    source = CrossrefSource(httpx.AsyncClient(), RateLimiter(), "researcher@example.com")
    doi, decision = await source.recover_doi(
        "Extremely slow carbon diffusion in carbon-supersaturated surface of ferrite",
        "Cermak",
        2021,
    )
    assert doi == "10.4149/km_2014_3_125"
    assert decision["accepted"] is True


# --- CORE: disabled without key, then parser ---


async def test_core_disabled_without_key() -> None:
    source = CoreSource(httpx.AsyncClient(), RateLimiter(), None)
    records = [r async for r in source.search(KeywordGroup(terms=["carbon"]))]
    assert records == []


@respx.mock
async def test_core_parse() -> None:
    respx.get("https://api.core.ac.uk/v3/search/works").mock(
        return_value=httpx.Response(200, json=load("core_page1.json"))
    )
    source = CoreSource(httpx.AsyncClient(), RateLimiter(), "core-key")
    records = [r async for r in source.search(KeywordGroup(terms=["carbon"]))]
    assert len(records) == 1
    assert records[0].doi == "10.4028/www.scientific.net/ddf.47.55"
    assert records[0].year == 1986
    assert records[0].date_precision == "year"
    assert records[0].first_author_surname == "Doe"


# --- DOAJ parser ---


@respx.mock
async def test_doaj_parse() -> None:
    respx.get(url__startswith="https://doaj.org/api/v4/search/articles/").mock(
        return_value=httpx.Response(200, json=load("doaj_page1.json"))
    )
    source = DoajSource(httpx.AsyncClient(), RateLimiter())
    records = [r async for r in source.search(KeywordGroup(terms=["carbon"]))]
    assert len(records) == 1
    assert records[0].doi == "10.3390/molecules25040785"
    assert records[0].year == 2020
    assert records[0].date_precision == "month"
    assert records[0].first_author_surname == "Cho"
    assert records[0].pdf_url_used == "https://www.mdpi.com/1420-3049/25/4/785"


# --- Europe PMC parser and envelope validation ---


@respx.mock
async def test_europepmc_parse() -> None:
    respx.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search").mock(
        side_effect=[
            httpx.Response(200, json=load("europepmc_page1.json")),
            httpx.Response(
                200,
                json={
                    "version": "6.11",
                    "hitCount": 1,
                    "nextCursorMark": None,
                    "resultList": {"result": []},
                },
            ),
        ]
    )
    source = EuropePmcSource(httpx.AsyncClient(), RateLimiter())
    records = [r async for r in source.search(KeywordGroup(terms=["carbon"]))]
    assert len(records) == 1
    assert records[0].doi == "10.1021/acs.accounts.2c00592"
    assert records[0].year == 2022
    assert records[0].date_precision == "day"
    assert records[0].first_author_surname == "Zhao"
    assert records[0].journal == "Accounts of chemical research"


@respx.mock
async def test_europepmc_incomplete_envelope_is_retryable() -> None:
    respx.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search").mock(
        return_value=httpx.Response(200, json=load("europepmc_empty.json"))
    )
    source = EuropePmcSource(httpx.AsyncClient(), RateLimiter())
    with pytest.raises(IncompleteEnvelopeError) as excinfo:
        async for _ in source.search(KeywordGroup(terms=["carbon"])):
            pass
    assert excinfo.value.retryable is True
