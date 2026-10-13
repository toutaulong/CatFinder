# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Source-state registry and bounded known-source network self-test."""

from __future__ import annotations

import time
from enum import StrEnum

import httpx

from catfinder.config import Config
from catfinder.errors import ValidationError

KNOWN_SOURCES = frozenset({"openalex", "crossref", "core", "europepmc", "doaj", "unpaywall"})

# Fixed, hardcoded probe endpoints; never derived from caller input.
_SOURCE_ENDPOINTS: dict[str, str] = {
    "openalex": "https://api.openalex.org/works",
    "crossref": "https://api.crossref.org/works",
    "core": "https://api.core.ac.uk/v3/search/works",
    "europepmc": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
    "doaj": "https://doaj.org/api/search/articles",
    "unpaywall": "https://api.unpaywall.org/v2/",
}


class SourceState(StrEnum):
    REACHABLE = "reachable"
    DISABLED = "disabled"
    WARNING = "warning"
    UNREACHABLE = "unreachable"


def registry() -> dict[str, SourceState]:
    """Return the known sources with a default state."""
    return {source: SourceState.REACHABLE for source in KNOWN_SOURCES}


def _credential_present(config: Config, source: str) -> bool:
    # CORE is credential-gated (absent key disables it). OpenAlex works without
    # a key at a lower budget, so it must not be reported as "disabled".
    if source == "core":
        return config.user.core_api_key is not None
    return True


async def self_test(
    client: httpx.AsyncClient, source_ids: list[str], config: Config
) -> list[dict[str, object]]:
    """Probe fixed endpoints for known sources only; report reachable/unreachable/disabled."""
    results: list[dict[str, object]] = []
    for source_id in source_ids:
        if source_id not in KNOWN_SOURCES:
            raise ValidationError(f"unknown source {source_id}")
        endpoint = _SOURCE_ENDPOINTS.get(source_id)
        if endpoint is None:
            results.append(
                {"source_id": source_id, "state": "disabled", "latency_ms": None, "message": None}
            )
            continue
        if not _credential_present(config, source_id):
            results.append(
                {
                    "source_id": source_id,
                    "state": "disabled",
                    "latency_ms": None,
                    "message": "credential not configured",
                }
            )
            continue
        start = time.monotonic()
        try:
            response = await client.head(endpoint, timeout=5.0)
            latency_ms = int((time.monotonic() - start) * 1000)
            state = "reachable" if response.status_code < 500 else "unreachable"
            results.append(
                {
                    "source_id": source_id,
                    "state": state,
                    "latency_ms": latency_ms,
                    "message": None,
                }
            )
        except httpx.HTTPError:
            results.append(
                {
                    "source_id": source_id,
                    "state": "unreachable",
                    "latency_ms": None,
                    "message": "network error",
                }
            )
    return results
