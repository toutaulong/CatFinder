# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests pinning the enum registry against spec §2."""

from catfinder.enums import (
    ENUM_REGISTRY,
    FATAL_FAIL_REASONS,
    RETRYABLE_FAIL_REASONS,
    FailReason,
)

EXPECTED_VALUES: dict[str, list[str]] = {
    "download_status": ["pending", "downloaded", "failed", "skipped", "duplicate", "blocked"],
    "si_status": ["not_attempted", "found", "partial", "none_found", "unavailable", "skipped"],
    "review_status": ["none", "needs_manual", "in_progress", "resolved", "skipped"],
    "oa_status": ["gold", "diamond", "green", "hybrid", "bronze", "closed", "unknown"],
    "version_type": ["published", "accepted", "preprint", "unknown"],
    "file_role": ["main", "si"],
    "si_format": ["pdf", "docx", "xlsx", "csv", "txt", "zip", "cif"],
    "fail_reason": [
        "no_oa",
        "no_pdf_url",
        "all_eligible_main_routes_exhausted",
        "blocked_403",
        "html_instead_of_pdf",
        "too_large",
        "si_unavailable",
        "duplicate_file",
        "doi_unresolved",
        "source_disabled",
        "limit_reached",
        "challenge_page",
        "paywalled",
        "robots_denied",
        "throttled_429",
        "network_error",
        "timeout",
        "invalid_pdf",
        "cancelled",
    ],
    "fetch_outcome": [
        "success",
        "not_found",
        "blocked",
        "throttled",
        "challenge",
        "paywalled",
        "robots_denied",
        "invalid_content",
        "network_error",
        "timeout",
        "cancelled",
        "declared_blocked",
    ],
}

_FATAL_VALUES = {
    "no_oa",
    "no_pdf_url",
    "all_eligible_main_routes_exhausted",
    "blocked_403",
    "html_instead_of_pdf",
    "too_large",
    "si_unavailable",
    "duplicate_file",
    "doi_unresolved",
    "source_disabled",
    "limit_reached",
    "challenge_page",
    "paywalled",
    "robots_denied",
}

_RETRYABLE_VALUES = {"throttled_429", "network_error", "timeout", "invalid_pdf", "cancelled"}


def test_registry_complete() -> None:
    assert set(ENUM_REGISTRY) == set(EXPECTED_VALUES)
    for name, enum_cls in ENUM_REGISTRY.items():
        assert [member.value for member in enum_cls] == EXPECTED_VALUES[name]


def test_fail_reason_partition() -> None:
    assert {member.value for member in FATAL_FAIL_REASONS} == _FATAL_VALUES
    assert {member.value for member in RETRYABLE_FAIL_REASONS} == _RETRYABLE_VALUES
    assert FATAL_FAIL_REASONS | RETRYABLE_FAIL_REASONS == set(FailReason)
    assert FATAL_FAIL_REASONS & RETRYABLE_FAIL_REASONS == set()


def test_values_lowercase() -> None:
    for enum_cls in ENUM_REGISTRY.values():
        for member in enum_cls:
            assert member.value == member.value.lower()
