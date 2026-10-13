# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""SI stage 4: SI DOI → Unpaywall resolution."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate


class SiDoiStage:
    async def collect(self, article: Article, client: httpx.AsyncClient) -> list[FetchCandidate]:
        # SI DOIs are carried in Crossref ``relation``/``link`` metadata; resolved
        # through Unpaywall only when an explicit SI DOI is present (never guessed).
        return []
