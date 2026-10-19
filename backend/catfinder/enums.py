# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Enumerations for CatFinder, the single registry from spec §2."""

from enum import StrEnum


class DownloadStatus(StrEnum):
    """Download state of an article's main file."""

    PENDING = "pending"
    DOWNLOADED = "downloaded"
    FAILED = "failed"
    SKIPPED = "skipped"
    DUPLICATE = "duplicate"
    BLOCKED = "blocked"


class SiStatus(StrEnum):
    """Supporting-information state of an article."""

    NOT_ATTEMPTED = "not_attempted"
    FOUND = "found"
    PARTIAL = "partial"
    NONE_FOUND = "none_found"
    UNAVAILABLE = "unavailable"
    SKIPPED = "skipped"


class ReviewStatus(StrEnum):
    """Manual-review state of an article."""

    NONE = "none"
    NEEDS_MANUAL = "needs_manual"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    SKIPPED = "skipped"


class OaStatus(StrEnum):
    """Open-access status of an article."""

    GOLD = "gold"
    DIAMOND = "diamond"
    GREEN = "green"
    HYBRID = "hybrid"
    BRONZE = "bronze"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class VersionType(StrEnum):
    """Version of the obtained full text."""

    PUBLISHED = "published"
    ACCEPTED = "accepted"
    PREPRINT = "preprint"
    UNKNOWN = "unknown"


class FileRole(StrEnum):
    """Role of a stored file within an article."""

    MAIN = "main"
    SI = "si"


class SiFormat(StrEnum):
    """Supported supporting-information file formats."""

    PDF = "pdf"
    DOCX = "docx"
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"
    ZIP = "zip"
    CIF = "cif"


class FailReason(StrEnum):
    """Terminal failure reason for a download attempt."""

    NO_OA = "no_oa"
    NO_PDF_URL = "no_pdf_url"
    ALL_ELIGIBLE_MAIN_ROUTES_EXHAUSTED = "all_eligible_main_routes_exhausted"
    BLOCKED_403 = "blocked_403"
    HTML_INSTEAD_OF_PDF = "html_instead_of_pdf"
    TOO_LARGE = "too_large"
    SI_UNAVAILABLE = "si_unavailable"
    DUPLICATE_FILE = "duplicate_file"
    DOI_UNRESOLVED = "doi_unresolved"
    SOURCE_DISABLED = "source_disabled"
    LIMIT_REACHED = "limit_reached"
    CHALLENGE_PAGE = "challenge_page"
    PAYWALLED = "paywalled"
    ROBOTS_DENIED = "robots_denied"
    THROTTLED_429 = "throttled_429"
    NETWORK_ERROR = "network_error"
    TIMEOUT = "timeout"
    INVALID_PDF = "invalid_pdf"
    CANCELLED = "cancelled"


FATAL_FAIL_REASONS: frozenset[FailReason] = frozenset(
    {
        FailReason.NO_OA,
        FailReason.NO_PDF_URL,
        FailReason.BLOCKED_403,
        FailReason.HTML_INSTEAD_OF_PDF,
        FailReason.TOO_LARGE,
        FailReason.SI_UNAVAILABLE,
        FailReason.DUPLICATE_FILE,
        FailReason.DOI_UNRESOLVED,
        FailReason.SOURCE_DISABLED,
        FailReason.LIMIT_REACHED,
        FailReason.ALL_ELIGIBLE_MAIN_ROUTES_EXHAUSTED,
        FailReason.CHALLENGE_PAGE,
        FailReason.PAYWALLED,
        FailReason.ROBOTS_DENIED,
    }
)

RETRYABLE_FAIL_REASONS: frozenset[FailReason] = frozenset(
    {
        FailReason.THROTTLED_429,
        FailReason.NETWORK_ERROR,
        FailReason.TIMEOUT,
        FailReason.INVALID_PDF,
        FailReason.CANCELLED,
    }
)


class FetchOutcome(StrEnum):
    """Outcome of one retrieval route attempt or declarative skip (spec §2)."""

    SUCCESS = "success"
    NOT_FOUND = "not_found"
    BLOCKED = "blocked"
    THROTTLED = "throttled"
    CHALLENGE = "challenge"
    PAYWALLED = "paywalled"
    ROBOTS_DENIED = "robots_denied"
    INVALID_CONTENT = "invalid_content"
    NETWORK_ERROR = "network_error"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    DECLARED_BLOCKED = "declared_blocked"


ENUM_REGISTRY: dict[str, type[StrEnum]] = {
    "download_status": DownloadStatus,
    "si_status": SiStatus,
    "review_status": ReviewStatus,
    "oa_status": OaStatus,
    "version_type": VersionType,
    "file_role": FileRole,
    "si_format": SiFormat,
    "fail_reason": FailReason,
    "fetch_outcome": FetchOutcome,
}
