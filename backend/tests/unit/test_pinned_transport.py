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
