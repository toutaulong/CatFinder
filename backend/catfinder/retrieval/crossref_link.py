# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Crossref provider (ladder position 2) — canonical full-text PDF links from ``link[]``."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get

# Link entries that are supporting material, not the article PDF.
_SI_MARKERS = (
    "supplementary",
    "supplemental",
    "supporting",
    "zip",
    "xlsx",
    "docx",
    "csv",
    "figure",
)

_VERSION_MAP = {
    "vor": "published",
    "am": "accepted",
    "tdm": "unknown",
}


class CrossrefLinkSource:
    """Emit canonical full-text PDF URLs deposited in Crossref ``link`` (main role)."""

    source = "crossref"
    adapter_id = "crossref"

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not article.doi:
            return []
        try:
            response = await safe_get(
                client,
                f"https://api.crossref.org/works/{quote(article.doi, safe='')}",
                resolve=resolve_and_validate,
            )
        except UnsafeUrlError:
            return []
        if response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        links = (data.get("message") or {}).get("link") or []
        candidates: list[FetchCandidate] = []
        for link in links:
            if not isinstance(link, dict):
                continue
            url = link.get("URL")
            if not isinstance(url, str) or not url:
                continue
            content_type = str(link.get("content-type", "")).lower()
            if not self._is_main_pdf(url, content_type):
                continue
            candidates.append(
                FetchCandidate(
                    source=self.source,
                    adapter_id=self.adapter_id,
                    route_id="link_pdf",
                    role="main",
                    url=url,
                    format_hint="pdf",
                    version_type=_VERSION_MAP.get(
                        str(link.get("content-version", "")).lower(), "unknown"
                    ),
                    discovered_from=[{"source": self.source, "content_type": content_type or None}],
                )
            )
        return candidates

    @staticmethod
    def _is_main_pdf(url: str, content_type: str) -> bool:
        """True for a main-article PDF link, excluding supporting-material entries."""
        lowered = url.lower()
        if any(marker in lowered for marker in _SI_MARKERS):
            return False
        if "pdf" in content_type:
            return True
        return lowered.endswith(".pdf") or "/pdf" in lowered
