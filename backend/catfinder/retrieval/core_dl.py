# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""CORE provider (ladder position 2) — credential-gated; zero requests without a key."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate


class CoreSource:
    source = "core"
    adapter_id = "core"

    def __init__(self, api_key: str | None) -> None:
        self._api_key = api_key

    def enabled(self) -> bool:
        return bool(self._api_key)

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not self.enabled() or not article.doi or not self._api_key:
            return []
        response = await client.get(
            "https://api.core.ac.uk/v3/search/works",
            params={"q": f'doi:"{article.doi}"'},
            headers={"Authorization": f"Bearer {self._api_key}"},
        )
        if response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        results = data.get("results") if isinstance(data, dict) else None
        candidates: list[FetchCandidate] = []
        for item in results or []:
            if not isinstance(item, dict):
                continue
            download_url = item.get("downloadUrl")
            if isinstance(download_url, str) and download_url:
                candidates.append(
                    FetchCandidate(
                        source=self.source,
                        adapter_id=self.adapter_id,
                        route_id="download_url",
                        role="main",
                        url=download_url,
                        format_hint="pdf",
                        discovered_from=[{"source": self.source, "core_id": item.get("id")}],
                    )
                )
        return candidates
