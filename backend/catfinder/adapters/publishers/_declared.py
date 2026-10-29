# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared declared-blocked main-PDF stub helper (spec §7)."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate

BLOCK_REASON_CODE = "publisher_pdf_route_not_automated"
BLOCK_REASON = (
    "publisher main-PDF automation is not available (bot-protected or "
    "entitlement-gated); no network request was made; later sources/manual "
    "review remain available"
)


def declared_blocked_candidate(adapter_id: str) -> FetchCandidate:
    return FetchCandidate(
        source=adapter_id,
        adapter_id=adapter_id,
        route_id="declared_blocked_pdf",
        role="main",
        url=None,
        declared_blocked=True,
        requires_entitlement=True,
        block_reason_code=BLOCK_REASON_CODE,
        block_reason=BLOCK_REASON,
        discovered_from=[{"source": adapter_id, "declared_blocked": True}],
    )


class DeclaredBlockedSource:
    """A source whose main-PDF route is declaratively blocked (zero requests)."""

    def __init__(self, adapter_id: str) -> None:
        self.source = adapter_id
        self._adapter_id = adapter_id

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        return [declared_blocked_candidate(self._adapter_id)]
