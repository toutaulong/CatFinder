# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Preprints provider (ladder position 6) — ChemRxiv, arXiv, bioRxiv dispatch by DOI prefix."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate

_ARXIV_PREFIX = "10.48550/arxiv."
_CHEMRXIV_PREFIX = "10.26434/"
_BIORXIV_PREFIX = "10.1101/"


class PreprintsSource:
    source = "preprints"

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not article.doi:
            return []
        doi = article.doi
        if doi.lower().startswith(_ARXIV_PREFIX):
            return self._arxiv(doi)
        if doi.startswith(_CHEMRXIV_PREFIX):
            return self._chemrxiv(doi)
        if doi.startswith(_BIORXIV_PREFIX):
            return self._biorxiv(doi)
        return []

    @staticmethod
    def _candidate(adapter_id: str, route_id: str, url: str, *, direct: bool) -> FetchCandidate:
        return FetchCandidate(
            source="preprints",
            adapter_id=adapter_id,
            route_id=route_id,
            role="main",
            url=url if direct else None,
            landing_page_url=None if direct else url,
            format_hint="pdf" if direct else None,
            version_type="preprint",
            discovered_from=[{"source": "preprints", "adapter_id": adapter_id}],
        )

    def _arxiv(self, doi: str) -> list[FetchCandidate]:
        arxiv_id = doi[len(_ARXIV_PREFIX) :].lower()
        if not arxiv_id:
            return []
        return [self._candidate("arxiv", "pdf", f"https://arxiv.org/pdf/{arxiv_id}", direct=True)]

    def _chemrxiv(self, doi: str) -> list[FetchCandidate]:
        # Resolve the DOI (redirects to the ChemRxiv landing page) and let the
        # ladder's HTML→PDF extraction pull out the real download link.
        return [
            FetchCandidate(
                source="preprints",
                adapter_id="chemrxiv",
                route_id="doi_resolve",
                role="main",
                url=f"https://doi.org/{doi}",
                format_hint=None,
                version_type="preprint",
                discovered_from=[{"source": "preprints", "adapter_id": "chemrxiv"}],
            )
        ]

    def _biorxiv(self, doi: str) -> list[FetchCandidate]:
        return [
            self._candidate(
                "biorxiv",
                "versioned_pdf",
                f"https://www.biorxiv.org/content/{doi}.full.pdf",
                direct=True,
            )
        ]
