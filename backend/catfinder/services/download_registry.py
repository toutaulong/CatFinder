# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Task-scoped export-file registry with root containment for protected downloads."""

from __future__ import annotations

import json
from pathlib import Path

from catfinder.errors import NotFoundError
from catfinder.storage.paths import sanitize_path

_EXPORTS_DIR = "exports"


def registry_root(root: Path) -> Path:
    """Return the registry directory under ``<root>/exports/registry``."""
    return root / _EXPORTS_DIR / "registry"


def _entry(root: Path, task_id: int, name: str) -> Path:
    return registry_root(root) / str(task_id) / f"{name}.json"


def register(root: Path, task_id: int, name: str, rel_path: Path) -> None:
    """Record that ``name`` resolves to ``rel_path`` relative to the exports root."""
    entry = _entry(root, task_id, name)
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(json.dumps({"rel_path": str(rel_path)}), encoding="utf-8")


def resolve(root: Path, task_id: int, name: str) -> Path:
    """Resolve a registered export, proving it stays inside the user root."""
    entry = _entry(root, task_id, name)
    if not entry.is_file():
        raise NotFoundError(f"export {name}")
    data = json.loads(entry.read_text(encoding="utf-8"))
    rel = data.get("rel_path")
    if not isinstance(rel, str) or not rel:
        raise NotFoundError(f"export {name}")
    return sanitize_path(root, rel)


def purge(root: Path, name: str) -> None:
    """Remove every registry entry for ``name`` across all tasks."""
    base = registry_root(root)
    if not base.is_dir():
        return
    for entry in base.rglob(f"{name}.json"):
        entry.unlink(missing_ok=True)
