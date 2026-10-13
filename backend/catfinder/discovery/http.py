# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared HTTP request helper with retry, backoff and breaker awareness (spec §4)."""

from __future__ import annotations

import httpx

from catfinder.core.ratelimit import RateLimiter

MAX_ATTEMPTS = 3


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


async def get_with_retry(
    client: httpx.AsyncClient,
    limiter: RateLimiter,
    source: str,
    url: str,
    *,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    max_attempts: int = MAX_ATTEMPTS,
) -> httpx.Response:
    """GET ``url``, retrying 429/5xx with backoff (honoring Retry-After + jitter).

    The shared ``RateLimiter`` applies the per-source backoff on each retry via
    ``acquire``, and its circuit breaker opens after repeated failures.
    """
    last_error: httpx.HTTPStatusError | None = None
    for _ in range(max_attempts):
        await limiter.acquire(source)
        response = await client.get(url, params=params, headers=headers)
        if response.status_code == 429 or response.status_code >= 500:
            limiter.report(source, response.status_code, _retry_after(response))
            last_error = httpx.HTTPStatusError(
                f"HTTP {response.status_code}", request=response.request, response=response
            )
            continue
        limiter.report(source, response.status_code)
        response.raise_for_status()
        return response
    assert last_error is not None
    raise last_error
