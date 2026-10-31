# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""DNS-pinning transport: dial targets are pinned to the validated IP (spec §7)."""

from __future__ import annotations

import httpcore
import pytest

from catfinder.retrieval import pinned_transport
from catfinder.retrieval.url_safety import UnsafeUrlError


async def test_pinned_backend_dials_validated_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    """The backend must dial the resolved IP, not re-resolve the hostname."""
    dialed: list[tuple[str, int]] = []

    async def fake_connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        dialed.append((host, port))
        return "stream"

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect_tcp)

    async def resolve_host(host: str) -> list[str]:
        return ["8.8.8.8"]

    backend = pinned_transport._PinnedBackend(resolve_host)
    result = await backend.connect_tcp("example.com", 443)

    assert result == "stream"
    assert dialed == [("8.8.8.8", 443)]


async def test_pinned_backend_rejects_prohibited_host() -> None:
    """A host resolving to a prohibited address must raise before any dial."""

    async def resolve_host(host: str) -> list[str]:
        raise UnsafeUrlError("resolved address is prohibited")

    backend = pinned_transport._PinnedBackend(resolve_host)
    with pytest.raises(UnsafeUrlError):
        await backend.connect_tcp("127.0.0.1", 443)


def test_prefer_ipv4_orders_ipv4_first_and_is_stable() -> None:
    ips = ["2001:db8::1", "192.0.2.1", "2001:db8::2", "192.0.2.2"]
    assert pinned_transport._prefer_ipv4(ips) == [
        "192.0.2.1",
        "192.0.2.2",
        "2001:db8::1",
        "2001:db8::2",
    ]


async def test_connect_tcp_falls_back_to_next_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    dialed: list[str] = []

    async def fake_connect_tcp(
        self, host: str, port: int, timeout=None, local_address=None, socket_options=None
    ) -> str:
        dialed.append(host)
        if host == "192.0.2.1":
            raise httpcore.ConnectError("connection refused")
        return "stream"

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect_tcp)

    async def resolve_host(host: str) -> list[str]:
        return ["192.0.2.1", "192.0.2.2"]

    backend = pinned_transport._PinnedBackend(resolve_host)
    result = await backend.connect_tcp("example.com", 443)

    assert result == "stream"
    assert dialed == ["192.0.2.1", "192.0.2.2"]


async def test_connect_tcp_prefers_ipv4_before_ipv6(monkeypatch: pytest.MonkeyPatch) -> None:
    dialed: list[str] = []

    async def fake_connect_tcp(
        self, host: str, port: int, timeout=None, local_address=None, socket_options=None
    ) -> str:
        dialed.append(host)
        return "stream"

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect_tcp)

    async def resolve_host(host: str) -> list[str]:
        return ["2001:db8::1", "192.0.2.1"]

    backend = pinned_transport._PinnedBackend(resolve_host)
    await backend.connect_tcp("example.com", 443)

    assert dialed == ["192.0.2.1"]


async def test_connect_tcp_raises_last_error_when_all_ips_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dialed: list[str] = []

    async def fake_connect_tcp(
        self, host: str, port: int, timeout=None, local_address=None, socket_options=None
    ) -> str:
        dialed.append(host)
        raise httpcore.ConnectError("refused")

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect_tcp)

    async def resolve_host(host: str) -> list[str]:
        return ["192.0.2.1", "192.0.2.2"]

    backend = pinned_transport._PinnedBackend(resolve_host)
    with pytest.raises(httpcore.ConnectError):
        await backend.connect_tcp("example.com", 443)

    assert dialed == ["192.0.2.1", "192.0.2.2"]
