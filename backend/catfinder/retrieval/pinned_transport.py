# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""DNS-pinning HTTPX transport: dial only the validated address (spec §7)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import httpcore
import httpx

ResolveHost = Callable[[str], Awaitable[list[str]]]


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
        return await super().connect_tcp(ips[0], port, timeout, local_address, socket_options)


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
