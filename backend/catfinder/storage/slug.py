# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Deterministic archive-folder-name components (spec §9)."""

from __future__ import annotations

import re
import unicodedata

# Windows reserved device names (case-insensitive); a colliding component is suffixed with "_".
WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        "com1",
        "com2",
        "com3",
        "com4",
        "com5",
        "com6",
        "com7",
        "com8",
        "com9",
        "lpt1",
        "lpt2",
        "lpt3",
        "lpt4",
        "lpt5",
        "lpt6",
        "lpt7",
        "lpt8",
        "lpt9",
    }
)

_DISALLOWED_RE = re.compile(r"[^A-Za-z0-9\-_.]")
_UNDERSCORE_RUN_RE = re.compile(r"_+")
_HYPHEN_RUN_RE = re.compile(r"-+")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")


def is_windows_reserved(name: str) -> bool:
    """Return True when a component collides with a Windows reserved device name."""
    base = name.split(".")[0].lower().rstrip()
    return base in WINDOWS_RESERVED_NAMES


def sanitize_component(text: str, *, max_len: int | None = None) -> str:
    """NFKC-normalise text to ``[A-Za-z0-9-_.]``; collapse ``_``; strip edge dots/underscores."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace(" ", "_")
    normalized = _DISALLOWED_RE.sub("_", normalized)
    normalized = _UNDERSCORE_RUN_RE.sub("_", normalized)
    normalized = normalized.strip("._")
    if max_len is not None:
        normalized = normalized[:max_len].rstrip("._")
    if is_windows_reserved(normalized):
        normalized = f"{normalized}_"
    return normalized


def slugify(title: str | None, *, max_len: int = 60) -> str:
    """Return a lowercase hyphenated title slug capped at ``max_len`` chars."""
    if not title:
        return "untitled"
    text = unicodedata.normalize("NFKC", title).lower()
    text = _NON_SLUG_RE.sub("-", text).strip("-")
    text = _HYPHEN_RUN_RE.sub("-", text)
    return text[:max_len].rstrip("-") or "untitled"


def doi_suffix(doi: str | None, *, width: int = 6) -> str:
    """Return the sanitised last ``width`` chars of a DOI's suffix, or ``""``."""
    if not doi:
        return ""
    suffix = sanitize_component(doi.rsplit("/", 1)[-1])
    return suffix[-width:]


def first_author_surname(authors: list[dict[str, object]] | None) -> str:
    """Return the first author's surname, falling back to given name, then ``"unknown"``."""
    if not authors:
        return "unknown"
    first = authors[0]
    if not isinstance(first, dict):
        return "unknown"
    for key in ("family", "surname", "last_name", "last"):
        value = first.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("given", "name"):
        value = first.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "unknown"


def folder_name(
    *,
    year: int | None,
    first_author_surname: str,
    title: str | None,
    doi: str | None,
    existing: set[str],
) -> str:
    """Build ``<year>_<surname>_<title-slug-60>_<doi-suffix-6>`` with collision suffixes."""
    year_part = str(year) if year else "yyyy"
    surname = sanitize_component(first_author_surname or "unknown", max_len=40) or "unknown"
    slug = slugify(title, max_len=60)
    suffix = doi_suffix(doi, width=6)
    base = f"{year_part}_{surname}_{slug}_{suffix}".rstrip("_")
    if base not in existing:
        return base
    index = 2
    while f"{base}_{index}" in existing:
        index += 1
    return f"{base}_{index}"
