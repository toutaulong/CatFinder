# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Declarative publisher-adapter contracts (spec §7)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: str | None = None
    params: dict[str, str] = Field(default_factory=dict)
    auth: Literal["none", "api_key_query", "api_key_header"] = "none"


class AdapterRoute(BaseModel):
    """A single declarative route within a publisher adapter."""

    model_config = ConfigDict(extra="forbid")

    route_id: str
    role: Literal["main", "si"] = "main"
    api: ApiConfig = Field(default_factory=ApiConfig)
    declared_blocked: bool = False
    block_reason_code: str | None = None
    block_reason: str | None = None
    requires_entitlement: bool = False
    si_free_access: bool = False
    robots_note: str | None = None
    last_verified_at: str | None = None
    adapter_version: str = "1"


# Browser-impersonation / challenge-bypass / proxy / credential-sharing /
# fingerprint fields that must never appear in a declarative route.
PROHIBITED_FIELDS = frozenset(
    {
        "user_agent",
        "user-agent",
        "browser",
        "impersonate",
        "proxy",
        "fingerprint",
        "challenge_bypass",
        "bypass",
        "cookie",
        "cookie_jar",
        "captcha",
        "sec_ch_ua",
        "sec-ch-ua",
    }
)


def assert_no_prohibited_fields(route: AdapterRoute) -> None:
    """Raise ``ValueError`` if a route declares any banned field (CI gate)."""
    for name in PROHIBITED_FIELDS:
        if name in route.api.params:
            raise ValueError(f"adapter route {route.route_id} declares prohibited field: {name}")
        if name in (route.api.base or "").lower():
            raise ValueError(f"adapter route {route.route_id} declares prohibited field: {name}")
