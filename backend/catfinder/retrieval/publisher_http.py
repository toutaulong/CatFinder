# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Generic direct-publisher static landing route (ladder position 7) — no crawl, no JS."""

from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from catfinder.adapters.detect import BLOCKED_PUBLISHERS, publisher_category
from catfinder.adapters.publishers._declared import declared_blocked_candidate
from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get


class PublisherHttpSource:
    source = "publisher_http"
    adapter_id = "generic_static_landing"

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        # Route before publisher HTTP: never hit a Cloudflare bot-walled
        # publisher; emit a declared-blocked candidate instead (zero network).
        category = publisher_category(article)
        if category in BLOCKED_PUBLISHERS:
            return [declared_blocked_candidate(category)]
        landing = article.landing_page_url
        if not landing:
            return []
        try:
            response = await safe_get(client, landing, resolve=resolve_and_validate)
        except UnsafeUrlError:
            return []
        if response.status_code != 200:
            return []
        soup = BeautifulSoup(response.text, "lxml")
        raw = self._qualified_pdf(soup)
        if not raw:
            return []
        pdf_url = urljoin(str(response.url), raw)
        return [
            FetchCandidate(
                source=self.source,
                adapter_id=self.adapter_id,
                route_id="explicit_pdf_link",
                role="main",
                url=pdf_url,
                format_hint="pdf",
                discovered_from=[{"source": self.source, "landing": landing}],
            )
        ]

    @staticmethod
    def _qualified_pdf(soup: BeautifulSoup) -> str | None:
        # Priority 1: citation_pdf_url meta tag.
        meta = soup.find("meta", attrs={"name": "citation_pdf_url"})
        if meta is not None and meta.get("content"):
            return str(meta["content"])
        # Priority 2: explicit PDF alternate link.
        link = soup.find("link", type="application/pdf", href=True)
        if link is not None:
            return str(link["href"])
        # Priority 3: explicit article Download control (never bibliography anchors).
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).lower()
            text = anchor.get_text(" ", strip=True).lower()
            if href.endswith(".pdf") and ("download" in text or "pdf" in text):
                return str(anchor["href"])
        return None
