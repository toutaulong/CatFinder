# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""SI stage 1: Crossref ``link`` entries (supplementary/SI content types)."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get

_SI_MARKERS = ("supplementary", "zip", "pdf", "xlsx", "docx", "supporting")


class CrossrefLinkStage:
    async def collect(self, article: Article, client: httpx.AsyncClient) -> list[FetchCandidate]:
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
            if any(marker in content_type for marker in _SI_MARKERS):
                candidates.append(
                    FetchCandidate(
                        source="crossref_link",
                        adapter_id="crossref_link",
                        route_id="crossref_link",
                        role="si",
                        url=url,
                        format_hint=self._hint(content_type),
                    )
                )
        return candidates

    @staticmethod
    def _hint(content_type: str) -> str | None:
        for fmt in ("zip", "pdf", "xlsx", "docx", "csv", "txt"):
            if fmt in content_type:
                return fmt
        return None
