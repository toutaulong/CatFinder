# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Preprints provider tests (offline, no network)."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.preprints import PreprintsSource


async def _collect(doi: str) -> list:
    source = PreprintsSource()
    async with httpx.AsyncClient() as client:
        return await source.collect_main(Article(doi=doi, title="T"), client)


async def test_arxiv_dispatch_and_version_pinned() -> None:
    result = await _collect("10.48550/arXiv.2401.12345v2")
    assert len(result) == 1
    assert result[0].adapter_id == "arxiv"
    assert result[0].version_type == "preprint"
    assert result[0].url == "https://arxiv.org/pdf/2401.12345v2"


async def test_chemrxiv_dispatch() -> None:
    result = await _collect("10.26434/chemrxiv-2021-abc")
    assert result[0].adapter_id == "chemrxiv"
    assert result[0].route_id == "doi_resolve"
    assert result[0].url == "https://doi.org/10.26434/chemrxiv-2021-abc"


async def test_biorxiv_dispatch() -> None:
    result = await _collect("10.1101/2020.01.01.123456")
    assert result[0].adapter_id == "biorxiv"
    assert result[0].version_type == "preprint"


async def test_unknown_prefix_no_candidates() -> None:
    assert await _collect("10.9999/not-a-preprint") == []
