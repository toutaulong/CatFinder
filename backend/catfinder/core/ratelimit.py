# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-source rate limiter and circuit breaker (spec §4)."""

from __future__ import annotations

import asyncio
import random
import time

from catfinder import logging as catlogger
from catfinder.core.limits import RATE_LIMITS, effective_interval

logger = catlogger.get_logger(__name__)


class CircuitBreaker:
    """Disable a failing source for the rest of the run (spec §4)."""

    def __init__(self, failure_threshold: int = 3) -> None:
        self._threshold = failure_threshold
        self._consecutive_failures: dict[str, int] = {}
        self._open: set[str] = set()

    def record_failure(self, source: str) -> None:
        failures = self._consecutive_failures.get(source, 0) + 1
        self._consecutive_failures[source] = failures
        if failures >= self._threshold:
            self._open.add(source)

    def record_success(self, source: str) -> None:
        self._consecutive_failures[source] = 0

    def is_open(self, source: str) -> bool:
        return source in self._open

    def open_reason(self, source: str) -> str | None:
        if self.is_open(source):
            return (
                f"{source} disabled for the rest of the run "
                f"after {self._threshold}+ consecutive failures"
            )
        return None


class SourceThrottle:
    """Enforce the per-source min-interval and 429/5xx backoff with jitter."""

    def __init__(self, global_delay_ms: int = 0) -> None:
        self._global_delay_ms = global_delay_ms
        self._last_request: dict[str, float] = {}
        self._backoff_until: dict[str, float] = {}

    async def acquire(self, source: str) -> None:
        limit = RATE_LIMITS.get(source)
        min_interval_ms = limit.min_interval_ms if limit is not None else 0
        interval_s = effective_interval(self._global_delay_ms, min_interval_ms) / 1000.0
        now = time.monotonic()
        earliest = max(
            self._last_request.get(source, 0.0) + interval_s,
            self._backoff_until.get(source, 0.0),
        )
        delay = earliest - now
        if delay > 0:
            await asyncio.sleep(delay)
        self._last_request[source] = time.monotonic()

    def report(self, source: str, status: int, retry_after: float | None) -> None:
        if status == 429 or status >= 500:
            base = retry_after if retry_after is not None else 1.0
            self._backoff_until[source] = time.monotonic() + base + random.uniform(0.0, 0.5)

    def backoff_until(self, source: str) -> float:
        return self._backoff_until.get(source, 0.0)


class RateLimiter:
    """Compose the throttle and breaker; the single entry point for callers."""

    def __init__(self, global_delay_ms: int = 0, failure_threshold: int = 3) -> None:
        self._throttle = SourceThrottle(global_delay_ms)
        self._breaker = CircuitBreaker(failure_threshold)

    async def acquire(self, source: str) -> None:
        if self._breaker.is_open(source):
            return
        await self._throttle.acquire(source)

    def report(self, source: str, status: int, retry_after: float | None = None) -> None:
        if status == 429 or status >= 500:
            self._breaker.record_failure(source)
            self._throttle.report(source, status, retry_after)
        else:
            self._breaker.record_success(source)

    def is_open(self, source: str) -> bool:
        return self._breaker.is_open(source)

    def open_reason(self, source: str) -> str | None:
        return self._breaker.open_reason(source)

    def backoff_until(self, source: str) -> float:
        return self._throttle.backoff_until(source)
