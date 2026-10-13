# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Rate-limit table and guardrail constants (spec §4, §12)."""

from __future__ import annotations

from pydantic import BaseModel


class SourceRateLimit(BaseModel):
    """Per-source politeness limits (requests/sec per source)."""

    max_concurrency: int
    min_interval_ms: int


RATE_LIMITS: dict[str, SourceRateLimit] = {
    "crossref": SourceRateLimit(max_concurrency=4, min_interval_ms=250),
    "openalex": SourceRateLimit(max_concurrency=4, min_interval_ms=200),
    "core": SourceRateLimit(max_concurrency=2, min_interval_ms=2000),
    "europepmc": SourceRateLimit(max_concurrency=3, min_interval_ms=400),
    "doaj": SourceRateLimit(max_concurrency=2, min_interval_ms=1000),
    "unpaywall": SourceRateLimit(max_concurrency=3, min_interval_ms=300),
    "publisher": SourceRateLimit(max_concurrency=1, min_interval_ms=5000),
}


def effective_interval(global_delay_ms: int, min_interval_ms: int) -> int:
    """Return the per-source interval, at least the global delay (spec §4)."""
    return max(global_delay_ms, min_interval_ms)


CANDIDATE_POOL_CAP = 5000
MAX_FAILED_ATTEMPTS_FACTOR = 3
DISK_FLOOR_BYTES = 2 * 1024**3
UI_THROTTLE_EVENTS_PER_SEC = 5
