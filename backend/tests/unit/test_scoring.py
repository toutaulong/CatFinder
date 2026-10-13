# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests pinning the spec §6 scoring vectors and edge cases."""

import pytest

from catfinder.core.scoring import ScoringWeights, score_article, tie_break_key
from catfinder.errors import ConfigError


def test_pinned_vector_0_3y() -> None:
    result = score_article(age_years=0.3, citation_count=12, metric_value=8.0)
    assert result.score == pytest.approx(0.678772150823561, abs=1e-9)
    assert result.age_factor == pytest.approx(1.0)
    assert result.data_missing == 0
    assert result.provisional is False


def test_pinned_vector_3y() -> None:
    result = score_article(age_years=3, citation_count=40, metric_value=4.0)
    assert result.score == pytest.approx(0.5837855754221473, abs=1e-9)


def test_pinned_vector_20y() -> None:
    result = score_article(age_years=20, citation_count=500, metric_value=2.0)
    assert result.score == pytest.approx(0.442194006932355, abs=1e-9)


def test_terms_sum_to_score() -> None:
    result = score_article(age_years=0.3, citation_count=12, metric_value=8.0)
    assert result.t_age + result.t_metric + result.t_cite == pytest.approx(result.score, abs=1e-9)


def test_null_disables_factor() -> None:
    weights = ScoringWeights(age=None, citations=0.5, metric=0.5)
    result = score_article(age_years=0.3, citation_count=12, metric_value=8.0, weights=weights)
    assert result.t_age == 0.0
    assert result.score == pytest.approx(0.5067985218627846, abs=1e-9)


def test_zero_weight_rejected() -> None:
    with pytest.raises(ConfigError):
        ScoringWeights(age=0.0, citations=0.5, metric=0.5).validate_weights()


def test_all_null_weights_rejected() -> None:
    with pytest.raises(ConfigError):
        ScoringWeights(age=None, citations=None, metric=None).validate_weights()


def test_missing_data_sets_data_missing() -> None:
    result = score_article(age_years=None, citation_count=12, metric_value=8.0)
    assert result.data_missing == 1
    assert result.provisional is True


def test_tie_break_order() -> None:
    articles = [
        ("10.1/a", 0.5, 5.0, "2020-01-01"),
        ("10.1/b", 0.5, 6.0, "2019-01-01"),
        ("10.1/c", 0.4, 9.0, "2021-01-01"),
    ]
    keyed = sorted(articles, key=lambda a: tie_break_key(a[1], a[2], a[3], a[0]))
    assert [a[0] for a in keyed] == ["10.1/b", "10.1/a", "10.1/c"]
