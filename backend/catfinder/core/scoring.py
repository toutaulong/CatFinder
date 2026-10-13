# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scoring formula (spec §6)."""

from __future__ import annotations

import math
from datetime import datetime

from pydantic import BaseModel

from catfinder.errors import ConfigError, ValidationError

LAMBDA = 0.1
GRACE_MONTHS = 6.0
REFERENCE_MAX_CPY = 30.0
SCORING_VERSION = "1"

METRIC_REFERENCE_MAX: dict[str, float] = {
    "openalex_2yr_mean_citedness": 30.0,
    "sjr": 1.0,
    "user_csv": 1.0,
}

DEFAULT_WEIGHTS = (0.30, 0.30, 0.40)  # age, journal metric, citations


class ScoringWeights(BaseModel):
    """Per-factor weights in 0..1; ``None`` disables a factor (spec §6)."""

    age: float | None
    citations: float | None
    metric: float | None

    def validate_weights(self) -> None:
        """Reject 0.0 weights and an empty/zero active set (spec §6)."""
        active = [w for w in (self.age, self.citations, self.metric) if w is not None]
        if not active:
            raise ConfigError("at least one scoring weight must be set (None disables)")
        if any(w == 0.0 for w in active):
            raise ConfigError("scoring weights must be > 0 (use None to disable)")
        if any(w < 0.0 or w > 1.0 for w in active):
            raise ConfigError("scoring weights must be in 0..1")


class ScoreResult(BaseModel):
    """Computed score plus its component terms (spec §6)."""

    score: float
    age_factor: float
    norm_cite: float
    norm_metric: float
    t_age: float
    t_metric: float
    t_cite: float
    data_missing: int
    provisional: bool


def age_factor(
    age_years: float,
    grace_years: float = GRACE_MONTHS / 12.0,
    lambda_: float = LAMBDA,
) -> float:
    """Return the age factor, clamped to [0, 1] (spec §6)."""
    if age_years < grace_years:
        return 1.0
    return max(0.0, min(1.0, math.exp(-lambda_ * (age_years - grace_years))))


def norm_citations(citation_count: int, age_years: float) -> float:
    """Return the normalized citation-velocity factor (spec §6)."""
    cpy = citation_count / max(age_years, 1.0)
    return min(1.0, math.log1p(cpy) / math.log1p(REFERENCE_MAX_CPY))


def norm_metric_value(metric_value: float, metric_type: str) -> float:
    """Return the normalized journal-metric factor (spec §6)."""
    reference_max = METRIC_REFERENCE_MAX.get(metric_type)
    if reference_max is None:
        raise ValidationError(f"unknown metric type: {metric_type}")
    return min(1.0, metric_value / reference_max)


def _default_weights() -> ScoringWeights:
    return ScoringWeights(
        age=DEFAULT_WEIGHTS[0], metric=DEFAULT_WEIGHTS[1], citations=DEFAULT_WEIGHTS[2]
    )


def score_article(
    age_years: float | None,
    citation_count: int | None,
    metric_value: float | None,
    metric_type: str = "openalex_2yr_mean_citedness",
    weights: ScoringWeights | None = None,
) -> ScoreResult:
    """Compute the score and its component terms (spec §6)."""
    weights = weights or _default_weights()
    weights.validate_weights()

    age_f = age_factor(age_years) if age_years is not None else 0.0
    cite_f = (
        norm_citations(citation_count, age_years)
        if citation_count is not None and age_years is not None
        else 0.0
    )
    metric_f = norm_metric_value(metric_value, metric_type) if metric_value is not None else 0.0

    data_missing = sum(1 for value in (age_years, citation_count, metric_value) if value is None)

    weight_map = {"age": weights.age, "citations": weights.citations, "metric": weights.metric}
    factor_map = {"age": age_f, "citations": cite_f, "metric": metric_f}
    active_total = sum(w for w in weight_map.values() if w is not None)

    terms: dict[str, float] = {}
    for key in ("age", "metric", "citations"):
        weight = weight_map[key]
        terms[key] = (weight / active_total) * factor_map[key] if weight is not None else 0.0

    score = terms["age"] + terms["metric"] + terms["citations"]

    return ScoreResult(
        score=score,
        age_factor=age_f,
        norm_cite=cite_f,
        norm_metric=metric_f,
        t_age=terms["age"],
        t_metric=terms["metric"],
        t_cite=terms["citations"],
        data_missing=data_missing,
        provisional=data_missing > 0,
    )


def _parse_date(value: str | None) -> int:
    if not value:
        return -1
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(text, fmt).toordinal()
        except ValueError:
            continue
    return -1


def tie_break_key(
    score: float,
    citations_per_year: float | None,
    publication_date: str | None,
    doi: str,
) -> tuple[float, float, int, str]:
    """Return an ascending sort key for the §6 tie-break (all desc except doi asc)."""
    return (
        -round(score, 4),
        -(citations_per_year if citations_per_year is not None else -1.0),
        -_parse_date(publication_date),
        doi,
    )
