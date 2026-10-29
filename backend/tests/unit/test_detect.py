# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Publisher detection tests."""

from __future__ import annotations

from catfinder.adapters.detect import BLOCKED_PUBLISHERS, publisher_category
from catfinder.db.models import Article


def test_publisher_category() -> None:
    assert publisher_category(Article(publisher="Elsevier BV")) == "elsevier"
    assert publisher_category(Article(doi="10.1016/j.x")) == "elsevier"
    assert publisher_category(Article(doi="10.1007/s123")) == "springer"
    assert publisher_category(Article(doi="10.1186/s123")) == "springer"
    assert publisher_category(Article(doi="10.3390/s23031152")) == "mdpi"
    assert publisher_category(Article(publisher="Wiley")) == "wiley"
    assert publisher_category(Article(doi="10.1002/x")) == "wiley"
    assert publisher_category(Article(publisher="American Chemical Society")) == "acs"
    assert publisher_category(Article(doi="10.1039/x")) == "rsc"
    assert publisher_category(Article(doi="10.26434/chemrxiv.x")) == "chemrxiv"
    assert publisher_category(Article(publisher="Unknown")) is None


def test_blocked_publishers() -> None:
    assert BLOCKED_PUBLISHERS == {"acs", "rsc", "wiley", "chemrxiv"}
