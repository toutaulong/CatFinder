# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Springer Nature OA adapter (ladder position 4a) — optional key, keyless-disabled."""

from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from catfinder.adapters.detect import publisher_category
from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.publisher_http import PublisherHttpSource
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get


class SpringerOaSource:
    source = "springer_oa"
    adapter_id = "springer_oa"

    def __init__(self, api_key: str | None) -> None:
        self._api_key = api_key

    def enabled(self) -> bool:
        return bool(self._api_key)

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if publisher_category(article) != "springer":
            return []
        if not self.enabled() or not article.doi or not self._api_key:
            return []
        response = await client.get(
            "https://api.springernature.com/openaccess/json",
            params={
                "api_key": self._api_key,
                "q": f"doi:{article.doi}",
                "p": "10",
                "s": "1",
            },
        )
        if response.status_code in (401, 403) or response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        records = data.get("records") or []
        for record in records:
            if not isinstance(record, dict):
                continue
            if str(record.get("doi", "")).lower() != article.doi.lower():
                continue
            if str(record.get("openAccess", "")).lower() != "true":
                continue
            landing = self._landing_url(record, article.doi)
            return await self._landing_pdf(landing, client, article)
        return []

    @staticmethod
    def _landing_url(record: dict[str, object], doi: str) -> str:
        urls = record.get("url")
        if isinstance(urls, list):
            for entry in urls:
                if isinstance(entry, dict):
                    value = entry.get("value")
                    if isinstance(value, str) and value:
                        return value
        if isinstance(urls, dict):
            value = urls.get("value")
            if isinstance(value, str) and value:
                return value
        return f"https://doi.org/{doi}"

    async def _landing_pdf(
        self, landing: str, client: httpx.AsyncClient, article: Article
    ) -> list[FetchCandidate]:
        try:
            response = await safe_get(client, landing, resolve=resolve_and_validate)
        except UnsafeUrlError:
            return []
        if response.status_code != 200:
            return []
        soup = BeautifulSoup(response.text, "lxml")
        raw = PublisherHttpSource._qualified_pdf(soup)
        if not raw:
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
                discovered_from=[
                    {
                        "source": self.source,
                        "endpoint": "https://api.springernature.com/openaccess/json",
                        "api_key": "<redacted>",
                    }
                ],
            )
        ]
