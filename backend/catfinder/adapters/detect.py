# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Publisher detection from article metadata (DOI prefix, publisher, landing host)."""

from __future__ import annotations

from catfinder.db.models import Article

# (category, markers). Substring match against a lowercased haystack of the
# article's publisher / journal / landing URL / DOI.
_PUBLISHER_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("chemrxiv", ("chemrxiv", "10.26434/")),
    ("elsevier", ("elsevier", "sciencedirect", "10.1016/")),
    ("springer", ("springer", "springeropen", "biomedcentral", "10.1186/", "10.1007/")),
    ("mdpi", ("mdpi", "10.3390/")),
    ("acs", ("american chemical society", "pubs.acs.org", "10.1021/")),
    ("rsc", ("royal society of chemistry", "pubs.rsc.org", "10.1039/")),
    ("wiley", ("wiley", "onlinelibrary.wiley.com", "10.1002/")),
)

# Publishers whose main-PDF web URL is Cloudflare bot-blocked; these must never
# be hit by the generic landing route (route before publisher HTTP).
BLOCKED_PUBLISHERS: frozenset[str] = frozenset({"acs", "rsc", "wiley", "chemrxiv"})


def publisher_category(article: Article) -> str | None:
    """Return a publisher category, or ``None`` when unknown."""
    haystack = " ".join(
        value
        for value in (
            article.publisher or "",
            article.journal or "",
            article.landing_page_url or "",
            article.doi or "",
        )
        if value
    ).lower()
    for category, markers in _PUBLISHER_MARKERS:
        if any(marker in haystack for marker in markers):
            return category
    return None
