# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Adapter registry + declarative-route tests (spec §7)."""

from __future__ import annotations

import httpx
import pytest
import respx

from catfinder.adapters.base import AdapterRoute, ApiConfig, assert_no_prohibited_fields
from catfinder.adapters.publishers.acs import AcsSource
from catfinder.adapters.publishers.elsevier import ElsevierSource
from catfinder.adapters.publishers.mdpi import MdpiSource
from catfinder.adapters.publishers.rsc import RscSource
from catfinder.adapters.publishers.springer_oa import SpringerOaSource
from catfinder.adapters.publishers.wiley import WileySource
from catfinder.adapters.registry import AdapterRegistry
from catfinder.db.models import Article


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    from catfinder.adapters.publishers import mdpi, springer_oa

    async def fake_resolve(url: str) -> list[str]:
        return ["203.0.113.5"]

    monkeypatch.setattr(mdpi, "resolve_and_validate", fake_resolve)
    monkeypatch.setattr(springer_oa, "resolve_and_validate", fake_resolve)


def test_registry_lookup_roundtrip() -> None:
    registry = AdapterRegistry()
    route = AdapterRoute(route_id="declared_blocked_pdf", declared_blocked=True)
    registry.register("acs", route)
    assert registry.lookup("acs", "declared_blocked_pdf") is route
    assert registry.lookup("acs", "missing") is None
    assert registry.adapter_ids() == ["acs"]


def test_prohibited_field_rejected() -> None:
    route = AdapterRoute(route_id="r", api=ApiConfig(params={"user_agent": "Chrome"}))
    with pytest.raises(ValueError):
        assert_no_prohibited_fields(route)


def test_registry_rejects_prohibited_field() -> None:
    registry = AdapterRegistry()
    route = AdapterRoute(route_id="r", api=ApiConfig(base="https://x?proxy=1"))
    with pytest.raises(ValueError):
        registry.register("p", route)


def test_clean_route_passes() -> None:
    route = AdapterRoute(
        route_id="landing_citation_pdf",
        api=ApiConfig(base="https://api.springernature.com/openaccess/json"),
        adapter_version="1",
    )
    assert_no_prohibited_fields(route)


async def test_declared_blocked_stubs_zero_network() -> None:
    for cls in (AcsSource, RscSource, ElsevierSource, WileySource):
        source = cls()
        with respx.mock:
            async with httpx.AsyncClient() as client:
                result = await source.collect_main(Article(doi="10.1/x", title="T"), client)
            assert len(respx.calls) == 0
        assert len(result) == 1
        assert result[0].declared_blocked is True
        assert result[0].url is None
        assert result[0].requires_entitlement is True
        assert result[0].block_reason_code == "publisher_pdf_route_not_automated"


async def test_mdpi_landing_pdf() -> None:
    source = MdpiSource()
    article = Article(doi="10.3390/x", title="T", landing_page_url="https://www.mdpi.com/1/2/3")
    with respx.mock:
        respx.get("https://www.mdpi.com/1/2/3").mock(
            return_value=httpx.Response(
                200,
                text='<html><meta name="citation_pdf_url" content="https://www.mdpi.com/1/2/3/pdf"></html>',
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(article, client)
    assert len(result) == 1
    assert result[0].url == "https://www.mdpi.com/1/2/3/pdf"


async def test_springer_keyless_disabled() -> None:
    source = SpringerOaSource(None)
    assert source.enabled() is False
    with respx.mock:
        async with httpx.AsyncClient() as client:
            assert await source.collect_main(Article(doi="10.1007/x", title="T"), client) == []
        assert len(respx.calls) == 0


async def test_springer_exact_doi_pdf() -> None:
    source = SpringerOaSource("secret")
    with respx.mock:
        respx.get("https://api.springernature.com/openaccess/json").mock(
            return_value=httpx.Response(
                200,
                json={
                    "records": [
                        {
                            "doi": "10.1007/x",
                            "openAccess": "true",
                            "url": [{"value": "https://doi.org/10.1007/x"}],
                        }
                    ]
                },
            )
        )
        respx.get("https://doi.org/10.1007/x").mock(
            return_value=httpx.Response(
                200,
                text='<html><meta name="citation_pdf_url" content="https://link.springer.com/content/pdf/10.1007/x.pdf"></html>',
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(Article(doi="10.1007/x", title="T"), client)
    assert len(result) == 1
    assert result[0].url == "https://link.springer.com/content/pdf/10.1007/x.pdf"


async def test_mdpi_relative_citation_pdf_url() -> None:
    """A relative citation_pdf_url must resolve against the landing URL."""
    source = MdpiSource()
    article = Article(doi="10.3390/x", title="T", landing_page_url="https://www.mdpi.com/1/2/3")
    with respx.mock:
        respx.get("https://www.mdpi.com/1/2/3").mock(
            return_value=httpx.Response(
                200,
                text='<html><meta name="citation_pdf_url" content="/files/paper.pdf"></html>',
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(article, client)
    assert len(result) == 1
    assert result[0].url == "https://www.mdpi.com/files/paper.pdf"


async def test_mdpi_relative_link_pdf() -> None:
    """A relative <link type=application/pdf> must resolve against the landing URL."""
    source = MdpiSource()
    article = Article(doi="10.3390/x", title="T", landing_page_url="https://www.mdpi.com/1/2/3")
    with respx.mock:
        respx.get("https://www.mdpi.com/1/2/3").mock(
            return_value=httpx.Response(
                200, text='<html><link type="application/pdf" href="/files/paper.pdf"></html>'
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(article, client)
    assert len(result) == 1
    assert result[0].url == "https://www.mdpi.com/files/paper.pdf"


async def test_mdpi_landing_redirect_relative_pdf() -> None:
    """A landing-page redirect must be followed and its final URL used as the base."""
    source = MdpiSource()
    article = Article(doi="10.3390/x", title="T", landing_page_url="https://www.mdpi.com/old")
    with respx.mock:
        respx.get("https://www.mdpi.com/old").mock(
            return_value=httpx.Response(302, headers={"location": "https://www.mdpi.com/new"})
        )
        respx.get("https://www.mdpi.com/new").mock(
            return_value=httpx.Response(
                200, text='<html><meta name="citation_pdf_url" content="/files/paper.pdf"></html>'
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(article, client)
    assert len(result) == 1
    assert result[0].url == "https://www.mdpi.com/files/paper.pdf"


async def test_mdpi_unsafe_landing_returns_no_candidates() -> None:
    """An unsafe landing URL must yield no candidates, not raise."""
    source = MdpiSource()
    article = Article(doi="10.3390/x", title="T", landing_page_url="http://localhost/x")
    async with httpx.AsyncClient() as client:
        result = await source.collect_main(article, client)
    assert result == []


async def test_springer_relative_pdf_resolved() -> None:
    """Springer's landing fetch must resolve relative PDF URLs too."""
    source = SpringerOaSource("secret")
    with respx.mock:
        respx.get("https://api.springernature.com/openaccess/json").mock(
            return_value=httpx.Response(
                200,
                json={
                    "records": [
                        {
                            "doi": "10.1007/x",
                            "openAccess": "true",
                            "url": [{"value": "https://link.springer.com/x"}],
                        }
                    ]
                },
            )
        )
        respx.get("https://link.springer.com/x").mock(
            return_value=httpx.Response(
                200,
                text=(
                    '<html><meta name="citation_pdf_url" '
                    'content="/content/pdf/10.1007/x.pdf"></html>'
                ),
            )
        )
        async with httpx.AsyncClient() as client:
            result = await source.collect_main(Article(doi="10.1007/x", title="T"), client)
    assert len(result) == 1
    assert result[0].url == "https://link.springer.com/content/pdf/10.1007/x.pdf"
