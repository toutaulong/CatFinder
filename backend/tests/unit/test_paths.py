# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Path-component safety across platforms (spec §9), incl. Windows semantics."""

from __future__ import annotations

from pathlib import Path, PureWindowsPath

import pytest

from catfinder.storage.paths import (
    PathSafetyError,
    assert_valid_dataset_name,
    assert_valid_task_name,
    task_root,
)

_WINDOWS_UNSAFE = [
    "C:",
    "D:",
    "D:foo",
    "C:\\foo",
    "CON",
    "con",
    "NUL",
    "AUX",
    "PRN",
    "COM1",
    "com9",
    "LPT1",
    "lpt9",
    "COM¹",
    "COM²",
    "COM³",
    "LPT¹",
    "LPT²",
    "LPT³",
    "com¹",
    "lpt³",
    "COM¹.txt",
    "CON.txt",
    "datasets",
    "datasets.",
    "DATASETS",
    "datasets ",
    "foo.",
    "foo ",
    "a<b",
    "a>b",
    'a"b',
    "a|b",
    "a?b",
    "a*b",
    "",
    "   ",
    ".",
    "..",
]


@pytest.mark.parametrize("name", _WINDOWS_UNSAFE)
def test_task_name_rejects_windows_unsafe(name: str) -> None:
    with pytest.raises(PathSafetyError):
        assert_valid_task_name(name)


@pytest.mark.parametrize("name", ["My Task", "task-1", "task_1", "task.1", "123", "a.b.c"])
def test_task_name_accepts_safe(name: str) -> None:
    assert_valid_task_name(name)


@pytest.mark.parametrize("name", ["C:", "CON", "nul", "com1", "a<b", "foo.", "foo "])
def test_dataset_name_rejects_windows_unsafe(name: str) -> None:
    with pytest.raises(PathSafetyError):
        assert_valid_dataset_name(name)


def test_dataset_name_accepts_safe() -> None:
    # Nested under <root>/datasets, so "datasets" is not reserved for datasets.
    assert_valid_dataset_name("datasets")
    assert_valid_dataset_name("my-dataset")


def test_windows_drive_semantics_documented() -> None:
    """Drive-qualified and reserved names break path isolation on Windows."""
    assert PureWindowsPath("D:").drive == "D:"
    assert PureWindowsPath("D:foo").drive == "D:"
    for reserved in ("CON", "NUL", "COM1", "LPT1"):
        assert PureWindowsPath(reserved).name == reserved


def test_task_root_resolves_inside_base(tmp_path: Path) -> None:
    root = task_root(tmp_path, "safe-task")
    assert root.name == "safe-task"
    with pytest.raises(PathSafetyError):
        task_root(tmp_path, "../escape")
