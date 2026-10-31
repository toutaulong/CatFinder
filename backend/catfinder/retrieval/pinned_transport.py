# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""DNS-pinning HTTPX transport: dial only the validated address (spec §7)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from ipaddress import ip_address
from typing import Any

import httpcore
import httpx

ResolveHost = Callable[[str], Awaitable[list[str]]]


def _prefer_ipv4(ips: list[str]) -> list[str]:
    """Order resolved IPs IPv4-first (stable within each family).

    ``getaddrinfo`` commonly returns an AAAA record ahead of its A record
    (RFC 6724). On hosts with a broken or absent IPv6 route, dialing that first
    AAAA fails and — because we only ever dialed ``ips[0]`` — the whole request
    surfaced as a transport error even though the A record was reachable.
    Trying IPv4 first avoids that while still falling back to IPv6-only hosts.
    """
    return sorted(ips, key=lambda ip: 0 if ip_address(ip).version == 4 else 1)


class _PinnedBackend(httpcore.AnyIOBackend):
    """A network backend that resolves+validates, then dials the validated IP.

    The hostname is validated and resolved once, and the connection is opened
    to that IP (a numeric address, so no second DNS lookup occurs). This closes
    the DNS-rebinding window between validation and connect, while the pool
    still uses the original host for the Host header and TLS SNI/certificate.
    """

    def __init__(self, resolve_host: ResolveHost) -> None:
        self._resolve_host = resolve_host

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> Any:
        ips = await self._resolve_host(host)
        last_exc: Exception | None = None
        for ip in _prefer_ipv4(ips):
            try:
                return await super().connect_tcp(ip, port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                # A single resolved address can be unreachable (e.g. an IPv6
                # address on a v4-only network). Fall through to the next one.
                last_exc = exc
                continue
        assert last_exc is not None  # `ips` is never empty (resolver raises)
        raise last_exc


class PinnedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    """An ``AsyncHTTPTransport`` whose connection pool dials only validated IPs."""

    def __init__(self, resolve_host: ResolveHost, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._pool = httpcore.AsyncConnectionPool(
            network_backend=_PinnedBackend(resolve_host),
        )


def pinned_client(resolve_host: ResolveHost, **kwargs: Any) -> httpx.AsyncClient:
    """Return an ``httpx.AsyncClient`` that pins every dial target to a validated IP."""
    return httpx.AsyncClient(transport=PinnedAsyncHTTPTransport(resolve_host), **kwargs)
