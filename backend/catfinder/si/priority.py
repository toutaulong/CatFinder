# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Supporting-Information candidate priority and format tie-breaks (spec §8)."""

from __future__ import annotations

from catfinder.retrieval.candidates import FetchCandidate

SI_PRIORITY = {
    "crossref_link": 10,
    "html_landing": 20,
    "external_repo": 30,
    "si_doi": 40,
}

_FORMAT_RANK = {"pdf": 0, "docx": 1, "xlsx": 2, "zip": 3}


def format_rank(format_hint: str | None) -> int:
    return _FORMAT_RANK.get((format_hint or "").lower(), 4)


def si_sort_key(candidate: FetchCandidate) -> tuple[int, int, str]:
    return (
        SI_PRIORITY.get(candidate.route_id, 50),
        format_rank(candidate.format_hint),
        candidate.url or "",
    )
