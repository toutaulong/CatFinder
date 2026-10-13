# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Storage modes link/copy/move (§10)."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from catfinder.errors import ValidationError


class StorageMode(StrEnum):
    LINK = "link"
    COPY = "copy"
    MOVE = "move"


@dataclass(frozen=True)
class PlacedResult:
    ok: bool
    mode: str
    reason: str | None = None
    dst: Path | None = None


def is_linkable(src: Path, dst: Path) -> bool:
    """Return True when a hardlink from ``src`` to ``dst`` stays on one volume."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        return os.stat(src).st_dev == os.stat(dst.parent).st_dev
    except OSError:
        return False


def assert_move_allowed(dataset_complete: bool) -> None:
    """Move is allowed only for complete datasets (and remains off by default)."""
    if not dataset_complete:
        raise ValidationError("move requires a complete dataset")


def _copy(src: Path, dst: Path, reason: str | None) -> PlacedResult:
    try:
        shutil.copy2(src, dst)
        return PlacedResult(ok=True, mode="copy", reason=reason, dst=dst)
    except OSError as exc:
        return PlacedResult(ok=False, mode="copy", reason=str(exc), dst=dst)


def place(mode: StorageMode, src: Path, dst: Path) -> PlacedResult:
    """Place ``src`` at ``dst``; link falls back to copy off-volume / unsupported filesystems."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if mode is StorageMode.LINK:
        if is_linkable(src, dst):
            try:
                os.link(src, dst)
                return PlacedResult(ok=True, mode="link", dst=dst)
            except OSError as exc:
                return _copy(src, dst, str(exc))
        return _copy(src, dst, "off-volume")
    if mode is StorageMode.COPY:
        return _copy(src, dst, None)
    if mode is StorageMode.MOVE:
        try:
            shutil.move(str(src), str(dst))
            return PlacedResult(ok=True, mode="move", dst=dst)
        except OSError as exc:
            return PlacedResult(ok=False, mode="move", reason=str(exc), dst=dst)
    raise ValidationError(f"unknown storage mode: {mode}")
