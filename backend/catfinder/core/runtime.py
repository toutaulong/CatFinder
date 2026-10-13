# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Typed runtime application context injected into the FastAPI app (Iteration 6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from catfinder.core.ipc import HandshakeInfo

VITE_ORIGIN = "http://127.0.0.1:5173"
TAURI_ORIGIN = "http://tauri.localhost"


@dataclass
class RuntimeContext:
    """Everything the app and its routes need, supplied at ``create_app`` time."""

    handshake: HandshakeInfo
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    root: Path = field(default_factory=Path)
    config: Any = field(default=None)
    broker: Any = field(default=None)
    operations: Any = field(default=None)
    sources: Any = field(default=None)
    log_tail: Any = field(default=None)
    dispatcher: Any = field(default=None)
    origin: str = VITE_ORIGIN

    @property
    def authority(self) -> str:
        return f"127.0.0.1:{self.handshake.port}"

    @property
    def allowed_origin(self) -> str:
        return self.origin
