# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""PubMed Central OA provider (ladder position 4c) — DOI → PMCID → NCBI OA PDF."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate
from catfinder.retrieval.url_safety import UnsafeUrlError, resolve_and_validate, safe_get

_IDCONV_URL = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
_PDF_URL = "https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/pdf/"


class PmcSource:
    """Resolve a DOI to its PMC OA copy and emit the NCBI OA PDF (no Cloudflare)."""

    source = "pmc"
    adapter_id = "pmc"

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
            f"{_IDCONV_URL}?ids={quote(article.doi, safe='')}"
            f"&format=json&tool=CatFinder&email={quote(self._email, safe='')}"
        )
        try:
            response = await safe_get(client, url, resolve=resolve_and_validate)
        except UnsafeUrlError:
            return []
        if response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        pmcid = self._pmcid(data)
        if not pmcid:
            return []
        return [
            FetchCandidate(
                source=self.source,
                adapter_id=self.adapter_id,
                route_id="pmc_oa_pdf",
                role="main",
                url=_PDF_URL.format(pmcid=pmcid),
                format_hint="pdf",
                version_type="published",
                discovered_from=[{"source": self.source, "pmcid": pmcid}],
            )
        ]

    @staticmethod
    def _pmcid(data: object) -> str | None:
        if not isinstance(data, dict):
            return None
        for record in data.get("records") or []:
            if not isinstance(record, dict):
                continue
            pmcid = record.get("pmcid")
            if isinstance(pmcid, str) and pmcid.startswith("PMC"):
                return pmcid
        return None
