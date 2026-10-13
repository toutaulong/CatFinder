# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Canonical DOI, title similarity and the DOI-recovery acceptance rule (spec §5)."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_DOI_PREFIXES: tuple[str, ...] = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi.org/",
    "dx.doi.org/",
)

_TRAILING_PUNCTUATION = ".,;:)!?\"'"


def canonicalize_doi(raw: str) -> str | None:
    """Lowercase, strip resolver prefixes/whitespace and trailing punctuation."""
    value = raw.strip().lower()
    for prefix in _DOI_PREFIXES:
        if value.startswith(prefix):
            value = value[len(prefix) :]
            break
    value = value.strip().rstrip(_TRAILING_PUNCTUATION).strip()
    return value or None


def _normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).lower()
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized)
    return " ".join(normalized.split())


def title_similarity(a: str, b: str) -> float:
    """Return the frozen character-sequence similarity of two normalized titles."""
    na = _normalize_text(a)
    nb = _normalize_text(b)
    if not na and not nb:
        return 1.0
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def normalize_surname(name: str) -> str:
    """Normalize an author surname for case-insensitive comparison."""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def accept_doi_recovery(sim: float, surname_match: bool, year_diff: int | None) -> bool:
    """Accept a recovered DOI only at sim ≥ 0.90 AND (surname match OR year ±1)."""
    if sim < 0.90:
        return False
    if surname_match:
        return True
    return year_diff is not None and abs(year_diff) <= 1
