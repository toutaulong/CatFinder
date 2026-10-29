# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Remote-URL, DNS, redirect, and robots safety (spec §7)."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from urllib.parse import urljoin, urlparse

import httpx

from catfinder.errors import ValidationError

MAX_REDIRECTS = 5

_SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "api-key",
        "x-api-key",
        "x-els-apikey",
        "cookie",
        "proxy-authorization",
        "set-cookie",
    }
)


class UnsafeUrlError(ValidationError):
    """A retrieval URL failed the §7 remote-URL/SSRF safety policy."""

    code = "unsafe_url"


@dataclass(frozen=True)
class UrlCheck:
    """Validated URL components (scheme, host, port, path)."""

    scheme: str
    host: str
    port: int | None
    path: str


_Net = IPv4Network | IPv6Network

# Prohibited destinations: "this" network, private, CGNAT, loopback, link-local,
# documentation, benchmark, multicast, reserved, and unspecified ranges.
_PROHIBITED_NETWORKS: tuple[_Net, ...] = (
    ip_network("0.0.0.0/8"),
    ip_network("10.0.0.0/8"),
    ip_network("100.64.0.0/10"),
    ip_network("127.0.0.0/8"),
    ip_network("169.254.0.0/16"),
    ip_network("172.16.0.0/12"),
    ip_network("192.0.0.0/24"),
    ip_network("192.0.2.0/24"),
    ip_network("192.168.0.0/16"),
    ip_network("198.18.0.0/15"),
    ip_network("198.51.100.0/24"),
    ip_network("203.0.113.0/24"),
    ip_network("224.0.0.0/4"),
    ip_network("240.0.0.0/4"),
    ip_network("::/128"),
    ip_network("::1/128"),
    ip_network("fc00::/7"),
    ip_network("fe80::/10"),
    ip_network("ff00::/8"),
    ip_network("2001:db8::/32"),
)


def is_prohibited_ip(ip: IPv4Address | IPv6Address) -> bool:
    """Return True when an IP address falls in a prohibited range."""
    return any(ip in network for network in _PROHIBITED_NETWORKS)


def validate_url(url: str) -> UrlCheck:
    """Validate scheme, credentials, and hostname (no DNS yet)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeUrlError(f"unsupported scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("URL embeds username/password credentials")
    host = parsed.hostname
    if not host:
        raise UnsafeUrlError("URL has no host")
    bare = host.rstrip(".").lower()
    if bare == "localhost" or bare.endswith(".localhost"):
        raise UnsafeUrlError("URL host is a localhost name")
    return UrlCheck(scheme=parsed.scheme, host=host, port=parsed.port, path=parsed.path or "/")


_DNS_TIMEOUT_S = 10.0


async def _resolve_host_to_ips(host: str) -> list[str]:
    """Resolve ``host`` and validate every returned address; return unique IP strings."""
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(host, None, type=socket.SOCK_STREAM),
            timeout=_DNS_TIMEOUT_S,
        )
    except TimeoutError as exc:
        raise UnsafeUrlError(f"DNS resolution timed out for {host}") from exc
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"hostname did not resolve: {host}") from exc
    addresses: list[str] = []
    for info in infos:
        ip_text = str(info[4][0])
        if is_prohibited_ip(ip_address(ip_text)):
            raise UnsafeUrlError(f"resolved address {ip_text} is prohibited")
        if ip_text not in addresses:
            addresses.append(ip_text)
    if not addresses:
        raise UnsafeUrlError("hostname did not resolve to any address")
    return addresses


async def resolve_and_validate(url: str) -> list[str]:
    """Resolve the host and validate every returned address; return unique IP strings."""
    check = validate_url(url)
    return await _resolve_host_to_ips(check.host)


async def resolve_and_validate_host(host: str) -> list[str]:
    """Validate a bare hostname (localhost check) and resolve it to safe IPs."""
    bare = host.rstrip(".").lower()
    if bare == "localhost" or bare.endswith(".localhost"):
        raise UnsafeUrlError("URL host is a localhost name")
    return await _resolve_host_to_ips(host)


_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})


async def _next_hop(current: str, response: httpx.Response) -> str | None:
    """Return the validated next-hop URL for a redirect, or ``None`` to stop."""
    if response.status_code not in _REDIRECT_CODES:
        return None
    location = response.headers.get("location")
    if not location:
        return None
    return str(urljoin(current, location))


@asynccontextmanager
async def safe_stream(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    max_redirects: int = MAX_REDIRECTS,
    resolve: Callable[[str], Awaitable[list[str]]] = resolve_and_validate,
) -> AsyncIterator[httpx.Response]:
    """Stream ``url`` with per-hop SSRF validation and manual redirects.

    Automatic redirects are disabled so that a public URL can never silently
    redirect the backend to a loopback/link-local/private/metadata destination.
    Every hop is re-validated (scheme/host/DNS) before connecting, and
    sensitive headers are dropped when a redirect crosses origins.
    """
    current = url
    req_headers = dict(headers or {})
    for _hop in range(max_redirects + 1):
        validate_url(current)
        await resolve(current)
        async with client.stream(
            method, current, follow_redirects=False, headers=req_headers
        ) as response:
            nxt = await _next_hop(current, response)
            if nxt is None:
                yield response
                return
            req_headers = strip_cross_origin_headers(req_headers, current, nxt)
            current = nxt
    raise UnsafeUrlError("too many redirects")


async def safe_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    max_redirects: int = MAX_REDIRECTS,
    resolve: Callable[[str], Awaitable[list[str]]] = resolve_and_validate,
) -> httpx.Response:
    """GET ``url`` with per-hop SSRF validation and manual redirects."""
    current = url
    req_headers = dict(headers or {})
    for _hop in range(max_redirects + 1):
        validate_url(current)
        await resolve(current)
        response = await client.get(current, follow_redirects=False, headers=req_headers)
        nxt = await _next_hop(current, response)
        if nxt is None:
            return response
        req_headers = strip_cross_origin_headers(req_headers, current, nxt)
        current = nxt
    raise UnsafeUrlError("too many redirects")


def _origin_of(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    return (parsed.scheme or "", (parsed.hostname or "").rstrip(".").lower())


def strip_cross_origin_headers(
    headers: dict[str, str], from_url: str, to_url: str
) -> dict[str, str]:
    """Drop sensitive headers when a redirect changes origin (host *or* scheme)."""
    if _origin_of(from_url) == _origin_of(to_url):
        return dict(headers)
    return {k: v for k, v in headers.items() if k.lower() not in _SENSITIVE_HEADERS}


def robots_disallows(rules: str, user_agent: str, path: str) -> bool:
    """Parse robots.txt and return whether ``path`` is disallowed (most-specific rule)."""
    ua = user_agent.lower()
    groups: list[tuple[list[str], list[tuple[str, bool]]]] = []
    agents: list[str] = []
    group_rules: list[tuple[str, bool]] = []

    def flush() -> None:
        if agents:
            groups.append((agents.copy(), group_rules.copy()))
            agents.clear()
            group_rules.clear()

    for raw_line in rules.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        field, _, value = line.partition(":")
        field = field.strip().lower()
        value = value.strip()
        if field == "user-agent":
            flush()
            agents.append(value.lower())
        elif field == "disallow":
            group_rules.append((value, True))
        elif field == "allow":
            group_rules.append((value, False))
    flush()

    chosen: list[tuple[str, bool]] = []
    for group_agents, group_rules in groups:
        if ua in group_agents:
            chosen = group_rules
            break
    else:
        for group_agents, group_rules in groups:
            if "*" in group_agents:
                chosen = group_rules
                break

    best: tuple[str, bool] = ("", False)
    for rule, is_disallow in chosen:
        if rule and path.startswith(rule) and len(rule) > len(best[0]):
            best = (rule, is_disallow)
    return best[1] if best[0] else False
