# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""SI stage 3: repositories (Figshare/Zenodo/Dryad/OSF)."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate

_REPOSITORIES = ("figshare.com", "zenodo.org", "datadryad.org", "osf.io")


class RepositoriesStage:
    async def collect(self, article: Article, client: httpx.AsyncClient) -> list[FetchCandidate]:
        # Repository SI discovery requires per-repository APIs; emitted only from
        # landing/reference links already carrying a repository host (no crawl).
        candidates: list[FetchCandidate] = []
        if article.landing_page_url and any(
            host in article.landing_page_url for host in _REPOSITORIES
        ):
            candidates.append(
                FetchCandidate(
                    source="external_repo",
                    adapter_id="external_repo",
                    route_id="external_repo",
                    role="si",
                    url=article.landing_page_url,
                    format_hint=None,
                )
            )
        return candidates
