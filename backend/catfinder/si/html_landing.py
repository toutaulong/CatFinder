# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""SI stage 2: landing-page keywords + extension filter."""

from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get

_KEYWORDS = ("supplement", "supporting", "additional material", "appendix", "si ")
_EXTENSIONS = ("pdf", "docx", "xlsx", "csv", "txt", "zip", "cif")


class HtmlLandingStage:
    async def collect(self, article: Article, client: httpx.AsyncClient) -> list[FetchCandidate]:
        if not article.landing_page_url:
            return []
        try:
            response = await safe_get(
                client, article.landing_page_url, resolve=resolve_and_validate
            )
        except UnsafeUrlError:
            return []
        if response.status_code != 200:
            return []
        base = str(response.url)
        soup = BeautifulSoup(response.text, "lxml")
        candidates: list[FetchCandidate] = []
        for anchor in soup.find_all("a", href=True):
            href = urljoin(base, str(anchor["href"]))
            text = anchor.get_text(" ", strip=True).lower()
            if not any(keyword in text for keyword in _KEYWORDS):
                continue
            extension = href.rsplit(".", 1)[-1].lower()
            if extension not in _EXTENSIONS:
                continue
            candidates.append(
                FetchCandidate(
                    source="html_landing",
                    adapter_id="html_landing",
                    route_id="html_landing",
                    role="si",
                    url=href,
                    format_hint=extension,
                )
            )
        return candidates
