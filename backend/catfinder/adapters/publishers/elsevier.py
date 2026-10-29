# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Elsevier ScienceDirect publisher adapter — self-degrading (entitlement-gated)."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get

_ENDPOINT = "https://api.elsevier.com/content/article/doi"
_BLOCK_CODE = "publisher_pdf_route_not_automated"


class ElsevierSource:
    """ScienceDirect full text (JATS XML); degrades to declared-blocked without a key/entitlement.

    The API key is free to register but full-text access requires institutional
    entitlement, so the adapter self-degrades: no key or a 401/403 from the API
    yields a ``declared_blocked`` candidate (zero further network) instead of a
    failed fetch.
    """

    source = "elsevier"
    adapter_id = "elsevier"

    def __init__(self, api_key: str | None) -> None:
        self._api_key = api_key

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not self._is_elsevier(article) or not article.doi:
            return []
        if not self._api_key:
            return [
                self._declared(
                    "requires an API key (free, but full text is gated by "
                    "institutional entitlement)"
                )
            ]
        url = f"{_ENDPOINT}/{quote(article.doi, safe='')}?httpAccept=text/xml"
        headers = {"X-ELS-APIKey": self._api_key, "Accept": "text/xml"}
        try:
            response = await safe_get(client, url, headers=headers, resolve=resolve_and_validate)
        except UnsafeUrlError:
            return [self._declared("unsafe URL")]
        if response.status_code in (401, 403):
            return [self._declared("full text gated by institutional entitlement")]
        if response.status_code != 200:
            return []
        return [
            FetchCandidate(
                source=self.source,
                adapter_id=self.adapter_id,
                route_id="science_direct_fulltext",
                role="main",
                url=url,
                format_hint="jats",
                mime_hint="application/xml",
                version_type="published",
                requires_entitlement=True,
                request_headers=headers,
                discovered_from=[
                    {"source": self.source, "endpoint": _ENDPOINT, "api_key": "<redacted>"}
                ],
            )
        ]

    @staticmethod
    def _declared(reason: str) -> FetchCandidate:
        return FetchCandidate(
            source="elsevier",
            adapter_id="elsevier",
            route_id="science_direct_fulltext",
            role="main",
            url=None,
            declared_blocked=True,
            requires_entitlement=True,
            block_reason_code=_BLOCK_CODE,
            block_reason=f"Elsevier full-text {reason}; no network request made",
            discovered_from=[{"source": "elsevier", "declared_blocked": True}],
        )

    @staticmethod
    def _is_elsevier(article: Article) -> bool:
        publisher = (article.publisher or "").lower()
        if "elsevier" in publisher:
            return True
        if (article.doi or "").lower().startswith("10.1016/"):
            return True
        host = (article.landing_page_url or "").lower()
        return "sciencedirect.com" in host or "elsevier.com" in host
