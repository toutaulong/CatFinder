# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pipeline stages and their fixed execution order (spec §12, §19)."""

from __future__ import annotations

from enum import StrEnum


class Stage(StrEnum):
    """One stage of the discovery/scoring/retrieval pipeline."""

    PREFLIGHT = "preflight"
    DISCOVERY = "discovery"
    SCORING = "scoring"
    RETRIEVAL = "retrieval"
    FINALISE = "finalise"


STAGE_ORDER: tuple[Stage, ...] = (
    Stage.PREFLIGHT,
    Stage.DISCOVERY,
    Stage.SCORING,
    Stage.RETRIEVAL,
    Stage.FINALISE,
)


def next_stage(stage: Stage) -> Stage | None:
    """Return the stage after ``stage``, or ``None`` after the final stage."""
    try:
        index = STAGE_ORDER.index(stage)
    except ValueError:
        return None
    return STAGE_ORDER[index + 1] if index + 1 < len(STAGE_ORDER) else None
