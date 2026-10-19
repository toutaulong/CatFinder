# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for attempt-outcome classification (spec §7)."""

from __future__ import annotations

from catfinder.enums import FetchOutcome
from catfinder.retrieval.blocking import classify_block


def test_classify_block_403_bot_challenge_header() -> None:
    info = classify_block(403, {"cf-mitigated": "challenge"})
    assert info.outcome is FetchOutcome.CHALLENGE
    assert info.block_reason_code == "cf_challenge"


def test_classify_block_403_bot_challenge_body() -> None:
    info = classify_block(403, {}, "<html>Just a moment...</html>")
    assert info.outcome is FetchOutcome.CHALLENGE


def test_classify_block_plain_403() -> None:
    info = classify_block(403, {"server": "nginx"})
    assert info.outcome is FetchOutcome.BLOCKED
    assert info.block_reason_code is None


def test_classify_block_200_html_challenge() -> None:
    info = classify_block(200, {}, "<html>checking your browser</html>")
    assert info.outcome is FetchOutcome.CHALLENGE
