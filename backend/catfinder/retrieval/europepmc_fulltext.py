# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Europe PMC provider (ladder position 3) — explicit OA PDF links only."""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate

_MANUSCRIPT_FIELDS = ("authMan", "epmcAuthMan", "nihAuthMan")

# Hosts that serve full text directly (no publisher bot wall); preferred over
# publisher-hosted PDF URLs, which are frequently Cloudflare-challenged.
_MIRROR_HOSTS = ("europepmc.org", "ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov")


def _is_mirror_host(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in _MIRROR_HOSTS)


class EuropePmcSource:
    source = "europepmc"
    adapter_id = "europepmc"

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not article.doi:
            return []
        response = await client.get(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
            params={"query": f'DOI:"{article.doi}"', "resultType": "core", "format": "json"},
        )
        if response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        results = (data.get("resultList") or {}).get("result") or []
        candidates: list[FetchCandidate] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            has_pdf = item.get("hasPDF") == "Y"
            for full_text in (item.get("fullTextUrlList") or {}).get("fullTextUrl") or []:
                if not isinstance(full_text, dict):
                    continue
                if str(full_text.get("documentStyle", "")).lower() != "pdf":
                    continue
                url = full_text.get("url")
                if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                    continue
                candidates.append(
                    FetchCandidate(
                        source=self.source,
                        adapter_id=self.adapter_id,
                        route_id="full_text_url_pdf",
                        role="main",
                        url=url,
                        format_hint="pdf",
                        version_type=self._version(item, has_pdf),
                        license_raw=self._license(item),
                        priority=10 if _is_mirror_host(url) else 0,
                        discovered_from=[
                            {
                                "source": self.source,
                                "site": full_text.get("site"),
                                "availability": full_text.get("availability"),
                                "availabilityCode": full_text.get("availabilityCode"),
                            }
                        ],
                    )
                )
        return candidates

    @staticmethod
    def _version(item: dict[str, object], has_pdf: bool) -> str:
        if any(item.get(field) == "Y" for field in _MANUSCRIPT_FIELDS):
            return "repository_manuscript"
        if has_pdf:
            return "published"
        return "unknown"

    @staticmethod
    def _license(item: dict[str, object]) -> str | None:
        value = item.get("license")
        return value if isinstance(value, str) else None
