# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Elsevier ScienceDirect adapter tests (offline respx)."""

from __future__ import annotations

import httpx
import respx

from catfinder.adapters.publishers.elsevier import ElsevierSource
from catfinder.db.models import Article


async def _fake_resolve(url: str) -> list[str]:
    return ["203.0.113.5"]


def _article() -> Article:
    return Article(doi="10.1016/j.example.2024.1", publisher="Elsevier BV", title="T")


async def _collect(monkeypatch, *, key: str | None = "k", status: int = 200, article=None) -> list:
    monkeypatch.setattr(
        "catfinder.adapters.publishers.elsevier.resolve_and_validate", _fake_resolve
    )
    source = ElsevierSource(key)
    with respx.mock:
        respx.get(url__regex=r"https://api\.elsevier\.com/content/article/doi/.*").mock(
            return_value=httpx.Response(status, content=b"<article/>")
        )
        async with httpx.AsyncClient() as client:
            return await source.collect_main(article or _article(), client)


def test_is_elsevier() -> None:
    assert ElsevierSource._is_elsevier(Article(publisher="Elsevier BV")) is True
    assert ElsevierSource._is_elsevier(Article(doi="10.1016/j.x")) is True
    assert (
        ElsevierSource._is_elsevier(Article(landing_page_url="https://www.sciencedirect.com/x"))
        is True
    )
    assert ElsevierSource._is_elsevier(Article(publisher="Wiley", doi="10.1002/x")) is False


async def test_not_elsevier_no_candidates(monkeypatch) -> None:
    result = await _collect(monkeypatch, article=Article(doi="10.1002/x", publisher="Wiley"))
    assert result == []


async def test_no_key_declared_blocked(monkeypatch) -> None:
    result = await _collect(monkeypatch, key=None)
    assert len(result) == 1
    assert result[0].declared_blocked is True
    assert result[0].requires_entitlement is True


async def test_403_declared_blocked(monkeypatch) -> None:
    result = await _collect(monkeypatch, status=403)
    assert len(result) == 1
    assert result[0].declared_blocked is True
    assert "entitlement" in (result[0].block_reason or "")


async def test_200_jats_candidate(monkeypatch) -> None:
    result = await _collect(monkeypatch, status=200)
    assert len(result) == 1
    assert result[0].format_hint == "jats"
    assert result[0].mime_hint == "application/xml"
    assert result[0].requires_entitlement is True
    assert result[0].request_headers == {"X-ELS-APIKey": "k", "Accept": "text/xml"}
    assert result[0].url.startswith("https://api.elsevier.com/content/article/doi/")
    assert "httpAccept=text/xml" in result[0].url
