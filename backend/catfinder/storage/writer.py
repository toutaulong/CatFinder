# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bounded streaming writer with ``.part`` files and atomic rename (spec §9)."""

from __future__ import annotations

import hashlib
import os
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import File
from catfinder.errors import ValidationError

MAIN_MAX_BYTES = 100 * 1024 * 1024  # 100 MiB main
SI_MAX_BYTES = 200 * 1024 * 1024  # 200 MiB SI


class ByteCeilingError(ValidationError):
    """The stream exceeded its configured byte ceiling before completion."""

    code = "byte_ceiling_exceeded"


def incoming_path(downloads_root: Path) -> Path:
    """Return a unique staging path inside ``downloads_root`` for a pending download.

    Downloads are staged here and only moved into their article folder after the
    bytes are validated, so a failed or blocked article never leaves an empty
    directory behind. ``downloads_root`` must live on the same volume as the
    final article folders so the move is an atomic rename.
    """
    return downloads_root / f".incoming-{uuid4().hex}"


async def write_bounded(
    chunks: AsyncIterator[bytes],
    target: Path,
    *,
    max_bytes: int,
) -> tuple[str, int]:
    """Stream ``chunks`` to ``target`` via a ``.part`` file, then atomically rename.

    Returns ``(sha256_hex, bytes_written)``. Aborts immediately and removes the
    ``.part`` file when the byte ceiling is exceeded or any error occurs.
    """
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    total = 0
    try:
        with part.open("wb") as handle:
            async for chunk in chunks:
                total += len(chunk)
                if total > max_bytes:
                    raise ByteCeilingError(f"byte ceiling exceeded: {total} > {max_bytes}")
                digest.update(chunk)
                handle.write(chunk)
        os.replace(part, target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return digest.hexdigest(), total


async def register_blob(
    session: AsyncSession,
    sha256: str,
    *,
    size_bytes: int,
    mime: str | None = None,
    fmt: str | None = None,
) -> File:
    """Return the content-addressed ``files`` row, creating it once per hash."""
    existing = await session.get(File, sha256)
    if existing is not None:
        return existing
    row = File(sha256=sha256, size_bytes=size_bytes, mime=mime, format=fmt)
    session.add(row)
    await session.flush()
    return row


def next_si_ordinal(existing: list[int]) -> int:
    """Return the next SI ordinal; holes are kept and numbering is never reused."""
    return max(existing, default=0) + 1
