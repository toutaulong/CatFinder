# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for remote-URL/DNS/redirect/robots safety (spec §7)."""

from __future__ import annotations

import asyncio
from ipaddress import ip_address

import pytest

from catfinder.retrieval.url_safety import (
    UnsafeUrlError,
    is_prohibited_ip,
    resolve_and_validate,
    robots_disallows,
    strip_cross_origin_headers,
    validate_url,
)


class _FakeLoop:
    def __init__(self, results: list[tuple]) -> None:
        self._results = results

    async def getaddrinfo(self, host: str, port: int, type: int = 0) -> list[tuple]:
        return self._results


def test_validate_url_scheme_and_credentials() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_url("ftp://example.com/a.pdf")
    with pytest.raises(UnsafeUrlError):
        validate_url("https://user:pass@example.com/a.pdf")
    with pytest.raises(UnsafeUrlError):
        validate_url("https://localhost/a.pdf")
    check = validate_url("https://example.com/a.pdf")
    assert check.host == "example.com"
    assert check.scheme == "https"


def test_is_prohibited_ip() -> None:
    prohibited = (
        "127.0.0.1",
        "10.0.0.1",
        "192.168.1.1",
        "169.254.1.1",
        "224.0.0.1",
        "::1",
        "fe80::1",
        "2001:db8::1",
    )
    for text in prohibited:
        assert is_prohibited_ip(ip_address(text)) is True
    for text in ("8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"):
        assert is_prohibited_ip(ip_address(text)) is False


async def test_resolve_and_validate_rejects_private(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = _FakeLoop([(0, 1, 0, "", ("192.168.1.1", 443))])
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    with pytest.raises(UnsafeUrlError):
        await resolve_and_validate("https://example.com/file.pdf")


async def test_resolve_and_validate_public_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = _FakeLoop([(0, 1, 0, "", ("8.8.8.8", 443)), (0, 1, 0, "", ("8.8.8.8", 443))])
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    assert await resolve_and_validate("https://example.com/file.pdf") == ["8.8.8.8"]


def test_strip_cross_origin_headers() -> None:
    headers = {"Authorization": "Bearer x", "Cookie": "a=b", "Accept": "application/pdf"}
    same = strip_cross_origin_headers(headers, "https://a.com/x", "https://a.com/y")
    assert "Authorization" in same and "Cookie" in same
    cross = strip_cross_origin_headers(headers, "https://a.com/x", "https://b.com/y")
    assert "Authorization" not in cross and "Cookie" not in cross
    assert "Accept" in cross
    # An https→http redirect on the same host is still a downgrade: strip keys.
    downgraded = strip_cross_origin_headers(headers, "https://a.com/x", "http://a.com/y")
    assert "Authorization" not in downgraded and "Cookie" not in downgraded


def test_robots_disallows_most_specific() -> None:
    rules = (
        "User-agent: *\n"
        "Disallow: /\n\n"
        "User-agent: catfinder\n"
        "Disallow: /pdf\n"
        "Allow: /pdf/public\n"
    )
    assert robots_disallows(rules, "catfinder", "/pdf/secret.pdf") is True
    assert robots_disallows(rules, "catfinder", "/pdf/public/x.pdf") is False
    assert robots_disallows(rules, "otherbot", "/anything") is True


async def test_safe_get_rejects_redirect_to_private() -> None:
    """A public URL must not be able to redirect the backend to a private host."""
    import httpx
    import respx

    from catfinder.retrieval.url_safety import safe_get

    async def resolve(url: str) -> list[str]:
        if "127.0.0.1" in url or "internal" in url:
            raise UnsafeUrlError("resolved address is prohibited")
        return ["203.0.113.5"]

    with respx.mock:
        respx.get("https://good.example/a.pdf").mock(
            return_value=httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(UnsafeUrlError):
                await safe_get(client, "https://good.example/a.pdf", resolve=resolve)


async def test_safe_stream_rejects_redirect_to_private() -> None:
    """The streaming path must apply the same per-hop redirect policy."""
    import httpx
    import respx

    from catfinder.retrieval.url_safety import safe_stream

    async def resolve(url: str) -> list[str]:
        if "169.254.169.254" in url:
            raise UnsafeUrlError("resolved address is prohibited")
        return ["203.0.113.5"]

    with respx.mock:
        respx.get("https://good.example/a.pdf").mock(
            return_value=httpx.Response(
                302, headers={"location": "http://169.254.169.254/latest/meta-data/"}
            )
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(UnsafeUrlError):
                async with safe_stream(
                    client, "GET", "https://good.example/a.pdf", resolve=resolve
                ):
                    pass


async def test_safe_get_follows_public_redirect() -> None:
    """A public-to-public redirect still works and lands on the final URL."""
    import httpx
    import respx

    from catfinder.retrieval.url_safety import safe_get

    async def resolve(url: str) -> list[str]:
        return ["203.0.113.5"]

    with respx.mock:
        respx.get("https://good.example/a").mock(
            return_value=httpx.Response(302, headers={"location": "https://good.example/b.pdf"})
        )
        respx.get("https://good.example/b.pdf").mock(return_value=httpx.Response(200, text="ok"))
        async with httpx.AsyncClient() as client:
            response = await safe_get(client, "https://good.example/a", resolve=resolve)
            assert response.status_code == 200
            assert str(response.url) == "https://good.example/b.pdf"
