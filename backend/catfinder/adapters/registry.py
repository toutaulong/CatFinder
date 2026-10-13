# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Adapter registry: lookup by (adapter_id, route_id, adapter_version)."""

from __future__ import annotations

from catfinder.adapters.base import AdapterRoute, assert_no_prohibited_fields


class AdapterRegistry:
    """A declarative registry of publisher-adapter routes."""

    def __init__(self) -> None:
        self._routes: dict[tuple[str, str, str], AdapterRoute] = {}

    def register(self, adapter_id: str, route: AdapterRoute) -> None:
        assert_no_prohibited_fields(route)
        self._routes[(adapter_id, route.route_id, route.adapter_version)] = route

    def lookup(
        self, adapter_id: str, route_id: str, adapter_version: str = "1"
    ) -> AdapterRoute | None:
        return self._routes.get((adapter_id, route_id, adapter_version))

    def adapter_ids(self) -> list[str]:
        return sorted({adapter_id for adapter_id, _, _ in self._routes})
