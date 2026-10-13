# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Append-only live manifest (spec §10)."""

from __future__ import annotations

import json
from pathlib import Path

TRANSITION_KINDS: tuple[str, ...] = (
    "discovered",
    "scored",
    "downloaded",
    "si_complete",
    "failed",
    "needs_manual",
)


def manifest_jsonl_path(task_root: Path) -> Path:
    """Return the live manifest path for a task root."""
    return task_root / "manifest.jsonl"


async def append_transition(
    path: Path,
    kind: str,
    article_id: int,
    run_id: int,
    *,
    extra: dict[str, object] | None = None,
) -> None:
    """Append one JSON object per line and flush; never rewrite existing lines."""
    if kind not in TRANSITION_KINDS:
        raise ValueError(f"unknown transition kind: {kind}")
    record: dict[str, object] = {
        "kind": kind,
        "article_id": article_id,
        "run_id": run_id,
    }
    if extra:
        record.update(extra)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
