# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the rate-limit table, spacing, backoff and circuit breaker."""

import time

import pytest

from catfinder.core.limits import (
    CANDIDATE_POOL_CAP,
    RATE_LIMITS,
    SourceRateLimit,
    candidate_pool_cap,
    effective_interval,
)
from catfinder.core.ratelimit import CircuitBreaker, RateLimiter


def test_rate_limits_table() -> None:
    assert set(RATE_LIMITS) == {
        "crossref",
        "openalex",
        "core",
        "europepmc",
        "doaj",
        "unpaywall",
        "publisher",
    }
    assert RATE_LIMITS["crossref"].max_concurrency == 4
    assert RATE_LIMITS["crossref"].min_interval_ms == 250
    assert RATE_LIMITS["publisher"].max_concurrency == 1
    assert RATE_LIMITS["publisher"].min_interval_ms == 5000


def test_effective_interval() -> None:
    assert effective_interval(1000, 250) == 1000
    assert effective_interval(0, 250) == 250


def test_candidate_pool_cap() -> None:
    assert candidate_pool_cap(None) == CANDIDATE_POOL_CAP
    assert candidate_pool_cap(50) == 1000  # 50 * 20 oversampling
    # Oversampling is clamped by the §12 guardrail.
    assert candidate_pool_cap(1_000_000) == CANDIDATE_POOL_CAP


async def test_min_interval_spacing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(RATE_LIMITS, "test", SourceRateLimit(max_concurrency=1, min_interval_ms=50))
    limiter = RateLimiter()
    await limiter.acquire("test")
    start = time.monotonic()
    await limiter.acquire("test")
    assert time.monotonic() - start >= 0.04


async def test_429_backoff_retry_after() -> None:
    limiter = RateLimiter()
    limiter.report("test", 429, retry_after=0.05)
    start = time.monotonic()
    await limiter.acquire("test")
    assert time.monotonic() - start >= 0.04


def test_backoff_has_jitter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("catfinder.core.ratelimit.random.uniform", lambda a, b: 0.25)
    limiter = RateLimiter()
    before = time.monotonic()
    limiter.report("test", 500, retry_after=0.1)
    backoff = limiter.backoff_until("test")
    assert backoff >= before + 0.1
    assert backoff <= before + 0.1 + 0.5 + 0.01


def test_circuit_breaker_trips_and_reports() -> None:
    breaker = CircuitBreaker(failure_threshold=3)
    for _ in range(3):
        breaker.record_failure("src")
    assert breaker.is_open("src")
    assert breaker.open_reason("src") is not None
