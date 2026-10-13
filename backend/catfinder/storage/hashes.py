# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Streaming SHA-256 hashing for retrieval-time content addressing (spec §9)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator


async def stream_sha256(chunks: AsyncIterator[bytes]) -> str:
    """Return the hex SHA-256 of an async byte stream without buffering it fully."""
    digest = hashlib.sha256()
    async for chunk in chunks:
        digest.update(chunk)
    return digest.hexdigest()
