# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for normalized candidates, URL dedup, and deterministic ordering (spec §7)."""

from __future__ import annotations

from catfinder.retrieval.candidates import FetchCandidate, dedupe, normalize_url, order


def _c(**kwargs: object) -> FetchCandidate:
    defaults: dict[str, object] = {
        "source": "openalex",
        "adapter_id": "openalex",
        "route_id": "r",
        "role": "main",
    }
    defaults.update(kwargs)
    return FetchCandidate(**defaults)


def test_normalize_url() -> None:
    assert normalize_url("HTTPS://Example.COM/a/b.pdf#frag") == "https://example.com/a/b.pdf"
    assert normalize_url("https://example.com/p?x=1") == "https://example.com/p?x=1"
    assert normalize_url("ftp://x/a.pdf") is None
    assert normalize_url("https:///nohost") is None


def test_dedupe_retains_provenance() -> None:
    first = _c(url="https://example.com/a.pdf", source="openalex", route_id="oa")
    second = _c(url="https://example.com/a.pdf#page=2", source="core", route_id="core1")
    result = dedupe([first, second])
    assert len(result) == 1
    assert result[0].source == "openalex"
    assert len(result[0].discovered_from) == 1


def test_dedupe_keeps_declared_blocks_distinct() -> None:
    blocked = _c(url=None, declared_blocked=True, route_id="acs")
    result = dedupe([blocked])
    assert len(result) == 1


def test_order_rules() -> None:
    c1 = _c(url="https://example.com/a.pdf", format_hint="pdf", version_type="published")
    c2 = _c(
        source="core",
        url="https://example.com/b.pdf",
        format_hint="pdf",
        version_type="published",
    )
    c3 = _c(url="https://example.com/landing", version_type="preprint")
    c4 = _c(url="http://example.com/c.pdf", format_hint="pdf", version_type="published")
    ordered = order([c3, c2, c4, c1], ["openalex", "core"])
    assert [c.source for c in ordered] == ["openalex", "openalex", "openalex", "core"]
    assert ordered[0] is c1  # published + direct PDF + HTTPS
    assert ordered[1] is c4  # HTTPS before HTTP
    assert ordered[2] is c3  # preprint after published
    assert ordered[3] is c2  # core ranks after openalex


def test_order_prefers_higher_priority_within_source() -> None:
    repo = _c(url="https://example.com/repo.pdf", priority=10)
    publisher = _c(url="https://example.com/pub.pdf", priority=0)
    ordered = order([publisher, repo], ["openalex"])
    assert ordered[0] is repo
    assert ordered[1] is publisher
