# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Unpaywall provider (ladder position 1) — iterate all oa_locations (spec §7)."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate

_VERSION_MAP = {
    "publishedVersion": "published",
    "acceptedVersion": "accepted",
    "submittedVersion": "preprint",
}


class UnpaywallSource:
    source = "unpaywall"
    adapter_id = "unpaywall"

    def __init__(self, contact_email: str) -> None:
        self._email = contact_email

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not article.doi:
            return []
        url = (
            "https://api.unpaywall.org/v2/"
            f"{quote(article.doi, safe='')}?email={quote(self._email, safe='')}"
        )
        response = await client.get(url)
        if response.status_code in (404, 429) or response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        if not isinstance(data, dict) or not data.get("is_oa"):
            return []
        locations = data.get("oa_locations") or []
        candidates: list[FetchCandidate] = []
        for location in locations:
            if not isinstance(location, dict):
                continue
            if location.get("url_for_pdf"):
                candidates.append(
                    self._candidate(
                        article, "oa_location_pdf", location["url_for_pdf"], location, direct=True
                    )
                )
            elif location.get("url"):
                candidates.append(
                    self._candidate(
                        article, "oa_location_landing", location["url"], location, direct=False
                    )
                )
        return candidates

    def _candidate(
        self,
        article: Article,
        route_id: str,
        url: str,
        location: dict[str, object],
        *,
        direct: bool,
    ) -> FetchCandidate:
        version = _VERSION_MAP.get(str(location.get("version", "")), "unknown")
        license_value = location.get("license")
        license_raw = license_value if isinstance(license_value, str) else None
        return FetchCandidate(
            source=self.source,
            adapter_id=self.adapter_id,
            route_id=route_id,
            role="main",
            url=url if direct else None,
            landing_page_url=None if direct else url,
            format_hint="pdf" if direct else None,
            version_type=version,
            license_raw=license_raw,
            discovered_from=[{"source": self.source, "host_type": location.get("host_type")}],
        )
