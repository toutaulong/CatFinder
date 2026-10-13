# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Task/root layout resolution and path-safety (spec §9)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from catfinder.errors import CatfinderError


class PathSafetyError(CatfinderError):
    """A remote- or user-derived path failed the §9 sanitiser or resolve-inside-root check."""

    code = "path_unsafe"


_RESERVED_TASK_NAMES = frozenset({"datasets"})

# Windows reserved device names (case-insensitive), rejected regardless of the
# host OS so a supported Windows deployment cannot escape or collide the root.
# Includes the documented superscript aliases (COM¹-³ / LPT¹-³).
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
        "com¹",
        "com²",
        "com³",
        "lpt¹",
        "lpt²",
        "lpt³",
    }
)

# Path separators and Windows-forbidden component characters.
_FORBIDDEN_COMPONENT_CHARS = frozenset({"/", "\\", "\x00", ":", "<", ">", '"', "|", "?", "*"})


@dataclass(frozen=True)
class TaskLayout:
    """The per-task paths under ``<root>/<task_name>/`` (§9)."""

    db: Path
    downloads: Path
    exports: Path
    logs: Path
    manifest_jsonl: Path
    config_snapshot: Path


def _default_root() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "CatFinder"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CatFinder"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "CatFinder"
    return Path.home() / ".local" / "share" / "CatFinder"


def assert_valid_component_name(name: str, *, reserved: frozenset[str] = frozenset()) -> None:
    """Validate one filesystem path component (task or dataset name).

    Windows path rules are applied regardless of the host OS so a supported
    Windows deployment cannot escape or collide with the data root.
    """
    if not name or not name.strip():
        raise PathSafetyError("name must not be empty")
    if name != name.rstrip(". "):
        raise PathSafetyError("name must not end with a dot or space")
    if name in (".", ".."):
        raise PathSafetyError("name must not be a path segment")
    lowered = name.lower()
    if lowered.split(".")[0] in _WINDOWS_RESERVED_NAMES:
        raise PathSafetyError(f"name {name!r} is a reserved Windows device name")
    if lowered in reserved:
        raise PathSafetyError(f"name {name!r} is reserved")
    if any(ch in _FORBIDDEN_COMPONENT_CHARS for ch in name):
        raise PathSafetyError("name contains a forbidden path character")


def assert_valid_task_name(name: str) -> None:
    """Reject unsafe task names (reserved, device, separator or forbidden)."""
    assert_valid_component_name(name, reserved=_RESERVED_TASK_NAMES)


def assert_valid_dataset_name(name: str) -> None:
    """Reject unsafe dataset names (device, separator or forbidden)."""
    assert_valid_component_name(name)


def task_root(user_root: Path | None, task_name: str) -> Path:
    """Return the task root: user root, else the platform default, plus the task name."""
    assert_valid_task_name(task_name)
    base = user_root if user_root is not None else _default_root()
    return resolve_inside(base, base / task_name)


def task_layout(root: Path) -> TaskLayout:
    """Return the §9 per-task paths for a task root."""
    return TaskLayout(
        db=root / "task.db",
        downloads=root / "downloads",
        exports=root / "exports",
        logs=root / "logs",
        manifest_jsonl=root / "manifest.jsonl",
        config_snapshot=root / "config_snapshot.yaml",
    )


def _check_part(part: str) -> None:
    if not part or part in (".", ".."):
        raise PathSafetyError(f"unsafe path component: {part!r}")
    if part.startswith("/") or part.startswith("\\") or part.startswith("~"):
        raise PathSafetyError(f"absolute/unsafe path component: {part!r}")
    if "\\" in part or "\x00" in part:
        raise PathSafetyError(f"escape/null in path component: {part!r}")


def sanitize_path(root: Path, *parts: str) -> Path:
    """Join ``parts`` under ``root`` after rejecting unsafe components; resolve inside root."""
    for part in parts:
        _check_part(part)
    candidate = root.joinpath(*parts)
    return resolve_inside(root, candidate)


def resolve_inside(root: Path, candidate: Path) -> Path:
    """Return the resolved candidate, raising when it escapes ``root``."""
    resolved_root = root.resolve()
    resolved = candidate.resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise PathSafetyError(f"path escapes root: {candidate}") from exc
    return resolved


def article_folder(root: Path, folder_name: str) -> Path:
    """Return ``<task_root>/downloads/<folder_name>``, path-safe."""
    return sanitize_path(root, "downloads", folder_name)


def dataset_root(root: Path) -> Path:
    """Return the reserved datasets root: ``<root>/datasets``."""
    return root / "datasets"
