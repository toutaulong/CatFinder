# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Hostile-title + path-safety tests for slug.py and paths.py (spec §9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from catfinder.storage.paths import (
    PathSafetyError,
    article_folder,
    assert_valid_task_name,
    resolve_inside,
    sanitize_path,
    task_layout,
    task_root,
)
from catfinder.storage.slug import (
    doi_suffix,
    first_author_surname,
    folder_name,
    is_windows_reserved,
    sanitize_component,
    slugify,
)


def test_sanitize_component_collapses_and_strips() -> None:
    assert sanitize_component("  a..b__c  ") == "a..b_c"
    assert sanitize_component("Hello, World!") == "Hello_World"
    assert sanitize_component("a\nb\tc") == "a_b_c"


def test_sanitize_component_reserved_names() -> None:
    assert sanitize_component("CON") == "CON_"
    assert sanitize_component("nul") == "nul_"
    assert is_windows_reserved("LPT1") is True
    assert is_windows_reserved("paper") is False


def test_sanitize_component_max_len() -> None:
    assert sanitize_component("a" * 100, max_len=10) == "a" * 10
    assert sanitize_component("abcdef", max_len=3) == "abc"
    assert sanitize_component("a_b_", max_len=2) == "a"


def test_slugify() -> None:
    assert slugify("Hello, World!") == "hello-world"
    assert slugify("") == "untitled"
    assert slugify(None) == "untitled"
    assert slugify("a---b") == "a-b"
    assert slugify("x" * 100) == "x" * 60


def test_doi_suffix() -> None:
    assert doi_suffix("10.1000/xyz123456789") == "456789"
    assert doi_suffix("10.1/abc") == "abc"
    assert doi_suffix(None) == ""


def test_first_author_surname() -> None:
    assert first_author_surname([{"family": "Smith", "given": "John"}]) == "Smith"
    assert first_author_surname([{"given": "John"}]) == "John"
    assert first_author_surname(None) == "unknown"
    assert first_author_surname([]) == "unknown"


def test_folder_name() -> None:
    base = folder_name(
        year=2024, first_author_surname="Smith", title="My Paper", doi="10.1/abc", existing=set()
    )
    assert base == "2024_Smith_my-paper_abc"
    assert (
        folder_name(
            year=2024,
            first_author_surname="Smith",
            title="My Paper",
            doi="10.1/abc",
            existing={base},
        )
        == "2024_Smith_my-paper_abc_2"
    )
    no_doi = folder_name(
        year=None, first_author_surname="Smith", title="My Paper", doi=None, existing=set()
    )
    assert no_doi == "yyyy_Smith_my-paper"


def test_task_root_and_layout(tmp_path: Path) -> None:
    root = task_root(tmp_path, "my task")
    assert root == tmp_path / "my task"
    layout = task_layout(root)
    assert layout.db == root / "task.db"
    assert layout.downloads == root / "downloads"
    assert layout.exports == root / "exports"
    assert layout.logs == root / "logs"
    assert layout.manifest_jsonl == root / "manifest.jsonl"
    assert layout.config_snapshot == root / "config_snapshot.yaml"


def test_assert_valid_task_name() -> None:
    with pytest.raises(PathSafetyError):
        assert_valid_task_name("datasets")
    with pytest.raises(PathSafetyError):
        assert_valid_task_name("a/b")
    with pytest.raises(PathSafetyError):
        assert_valid_task_name("")
    assert_valid_task_name("chemistry-archive")


def test_sanitize_path_rejects_unsafe(tmp_path: Path) -> None:
    root = tmp_path / "root"
    assert sanitize_path(root, "a", "b") == (root / "a" / "b").resolve()
    with pytest.raises(PathSafetyError):
        sanitize_path(root, "..")
    with pytest.raises(PathSafetyError):
        sanitize_path(root, "/absolute")
    with pytest.raises(PathSafetyError):
        sanitize_path(root, "a\\b")


def test_resolve_inside_raises_on_escape(tmp_path: Path) -> None:
    root = tmp_path / "root"
    with pytest.raises(PathSafetyError):
        resolve_inside(root, root / ".." / "evil")
    assert resolve_inside(root, root / "sub") == (root / "sub").resolve()


def test_article_folder_is_inside_downloads(tmp_path: Path) -> None:
    root = tmp_path / "task"
    assert (
        article_folder(root, "2024_Smith_my-paper_abc")
        == (root / "downloads" / "2024_Smith_my-paper_abc").resolve()
    )
    with pytest.raises(PathSafetyError):
        article_folder(root, "..")
