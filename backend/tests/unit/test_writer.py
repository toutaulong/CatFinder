# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for streaming hashing and the bounded atomic writer (spec §9)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from catfinder.db.ddl import migrate
from catfinder.db.session import create_engine, create_sessionmaker
from catfinder.storage.hashes import stream_sha256
from catfinder.storage.writer import ByteCeilingError, next_si_ordinal, register_blob, write_bounded


async def _chunks(data: bytes, size: int = 4) -> AsyncIterator[bytes]:
    for i in range(0, len(data), size):
        yield data[i : i + size]


async def test_stream_sha256() -> None:
    data = b"hello world" * 100
    assert await stream_sha256(_chunks(data)) == hashlib.sha256(data).hexdigest()


async def test_write_bounded_atomic(tmp_path: Path) -> None:
    target = tmp_path / "article.pdf"
    data = b"%PDF-" + b"x" * 2048
    sha256, size = await write_bounded(_chunks(data), target, max_bytes=4096)
    assert sha256 == hashlib.sha256(data).hexdigest()
    assert size == len(data)
    assert target.read_bytes() == data
    assert not (tmp_path / "article.pdf.part").exists()


async def test_write_bounded_ceiling_aborts(tmp_path: Path) -> None:
    target = tmp_path / "big.pdf"
    data = b"x" * 4096
    with pytest.raises(ByteCeilingError):
        await write_bounded(_chunks(data), target, max_bytes=100)
    assert not target.exists()
    assert not (tmp_path / "big.pdf.part").exists()


def test_next_si_ordinal() -> None:
    assert next_si_ordinal([]) == 1
    assert next_si_ordinal([1, 2]) == 3
    assert next_si_ordinal([1, 3]) == 4  # holes kept, never renumbered


async def test_register_blob_dedup(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    await migrate(engine)
    factory = create_sessionmaker(engine)
    async with factory() as session:
        first = await register_blob(session, "a" * 64, size_bytes=10, fmt="pdf")
        second = await register_blob(session, "a" * 64, size_bytes=10, fmt="pdf")
        await session.commit()
    assert first is second
    await engine.dispose()
