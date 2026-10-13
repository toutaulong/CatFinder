# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wiley publisher adapter — declared-blocked main-PDF stub (zero network)."""

from __future__ import annotations

from catfinder.adapters.publishers._declared import DeclaredBlockedSource


class WileySource(DeclaredBlockedSource):
    def __init__(self) -> None:
        super().__init__("wiley")
