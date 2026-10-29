# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""MDPI publisher adapter (ladder position 4b) — credential-free static landing."""

from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from catfinder.adapters.detect import publisher_category
from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.publisher_http import PublisherHttpSource
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get

_SKIP_MARKERS = (".xml", ".epub", "cover", "figure", "#")


class MdpiSource:
    source = "mdpi"
    adapter_id = "mdpi"

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if publisher_category(article) != "mdpi":
            return []
        landing = article.landing_page_url or (
            f"https://doi.org/{article.doi}" if article.doi else None
        )
        if not landing:
            return []
        try:
            response = await safe_get(client, landing, resolve=resolve_and_validate)
        except UnsafeUrlError:
            return []
        if response.status_code != 200:
            return []
        soup = BeautifulSoup(response.text, "lxml")
        raw = PublisherHttpSource._qualified_pdf(soup)
        if not raw or self._is_skipped(raw):
            return []
        pdf_url = urljoin(str(response.url), raw)
        return [
            FetchCandidate(
                source=self.source,
                adapter_id=self.adapter_id,
                route_id="landing_citation_pdf",
                role="main",
                url=pdf_url,
                format_hint="pdf",
                license_raw=article.license,
                discovered_from=[{"source": self.source, "landing": landing}],
            )
        ]

    @staticmethod
    def _is_skipped(url: str) -> bool:
        lowered = url.lower()
        return any(marker in lowered for marker in _SKIP_MARKERS)
