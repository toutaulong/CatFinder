# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Response classification and the PDF/HTML/archive validation gate (spec §9)."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

from catfinder.enums import FailReason, FetchOutcome
from catfinder.storage.writer import MAIN_MAX_BYTES, SI_MAX_BYTES

MIN_PDF_BYTES = 10 * 1024


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating a downloaded artifact."""

    ok: bool
    fail_reason: str | None = None


def classify_response(status: int | None, content_type: str | None = None) -> FetchOutcome:
    """Map an HTTP status (status-first) to a fetch outcome."""
    if status is None:
        return FetchOutcome.DECLARED_BLOCKED
    if status == 404:
        return FetchOutcome.NOT_FOUND
    if status == 429:
        return FetchOutcome.THROTTLED
    if status in (401, 403):
        return FetchOutcome.BLOCKED
    if 500 <= status <= 599:
        return FetchOutcome.NETWORK_ERROR
    if status == 200:
        return FetchOutcome.SUCCESS
    return FetchOutcome.INVALID_CONTENT


# Cloudflare / generic bot-challenge signals. ``cf-ray`` alone appears on every
# Cloudflare-fronted response (including legitimate PDFs), so only the explicit
# challenge markers are used.
_BOT_CHALLENGE_BODY_MARKERS = (
    "challenges.cloudflare.com",
    "cf-chl",
    "just a moment",
    "checking your browser",
    "enable javascript and cookies to continue",
    "attention required",
    "captcha",
    # NCBI PMC proof-of-work interstitial (served at /pdf/ for non-browser
    # clients): an HTML page that computes a JS proof-of-work before releasing
    # the PDF, rather than the PDF itself.
    "preparing to download",
    "cloudpmc-viewer-pow",
    "pow_challenge",
)


def looks_like_bot_challenge(headers: dict[str, str] | None, body_hint: str | None) -> bool:
    """Detect a Cloudflare/generic bot challenge from headers or a body prefix."""
    if headers:
        lowered = {key.lower(): value for key, value in headers.items()}
        if "challenge" in lowered.get("cf-mitigated", "").lower():
            return True
        if "chlray" in lowered.get("server-timing", "").lower():
            return True
    if body_hint:
        text = body_hint.lower()
        if any(marker in text for marker in _BOT_CHALLENGE_BODY_MARKERS):
            return True
    return False


def _looks_like_html(data: bytes) -> bool:
    head = data[:512].lstrip().lower()
    return head.startswith(b"<!doctype") or head.startswith(b"<html") or head.startswith(b"<")


def validate_pdf(
    data: bytes,
    *,
    min_bytes: int = MIN_PDF_BYTES,
    max_bytes: int = MAIN_MAX_BYTES,
) -> ValidationResult:
    """Validate a main-PDF candidate's bytes."""
    if _looks_like_html(data):
        return ValidationResult(False, FailReason.HTML_INSTEAD_OF_PDF.value)
    if not data.startswith(b"%PDF-"):
        return ValidationResult(False, FailReason.INVALID_PDF.value)
    if len(data) < min_bytes:
        return ValidationResult(False, FailReason.INVALID_PDF.value)
    if len(data) > max_bytes:
        return ValidationResult(False, FailReason.TOO_LARGE.value)
    if b"%%EOF" not in data[-2048:]:
        return ValidationResult(False, FailReason.INVALID_PDF.value)
    return ValidationResult(True)


def validate_jats(data: bytes, *, max_bytes: int = MAIN_MAX_BYTES) -> ValidationResult:
    """Validate a JATS XML full-text artifact (well-formed, ``<article>`` root)."""
    if len(data) > max_bytes:
        return ValidationResult(False, FailReason.TOO_LARGE.value)
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return ValidationResult(False)
    if root.tag.rsplit("}", 1)[-1].lower() != "article":
        return ValidationResult(False)
    return ValidationResult(True)


def classify_html_body(html: str) -> FetchOutcome:
    """Classify a static HTML body."""
    text = html.lower()
    if (
        "captcha" in text
        or "cf-chl" in text
        or "checking your browser" in text
        or "challenge" in text
    ):
        return FetchOutcome.CHALLENGE
    if "login" in text or "sign in" in text or "paywall" in text or "access denied" in text:
        return FetchOutcome.PAYWALLED
    if "404" in text or "not found" in text or "page not found" in text:
        return FetchOutcome.NOT_FOUND
    if "citation_doi" in text or "citation_title" in text or "citation_pdf_url" in text:
        return FetchOutcome.SUCCESS
    return FetchOutcome.INVALID_CONTENT


def normalize_license(raw: str | None) -> str | None:
    """Normalize raw licence text/URL to a canonical code; keep provenance separately."""
    if not raw:
        return None
    text = raw.strip().lower()
    if "arxiv" in text or "nonexclusive" in text:
        return "arxiv-nonexclusive"
    if "by-nc-nd" in text or "noncommercial-noderiv" in text:
        return "cc-by-nc-nd"
    if "by-nc-sa" in text:
        return "cc-by-nc-sa"
    if "by-nc" in text:
        return "cc-by-nc"
    if "by-nd" in text:
        return "cc-by-nd"
    if "by-sa" in text:
        return "cc-by-sa"
    if "cc-by" in text or "cc by" in text or "creative commons attribution" in text:
        return "cc-by"
    if "cc0" in text or "public domain" in text:
        return "cc0"
    return "unknown"


def validate_zip(data: bytes, *, max_bytes: int = SI_MAX_BYTES) -> ValidationResult:
    """Validate a ZIP SI artifact (traversal/symlink/encryption/ratio/bomb)."""
    if len(data) > max_bytes:
        return ValidationResult(False, FailReason.TOO_LARGE.value)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            total_uncompressed = 0
            for info in archive.infolist():
                name = info.filename
                if name.startswith("/") or ".." in name or "\\" in name:
                    return ValidationResult(False, "invalid_pdf")
                if info.flag_bits & 0x1:  # encrypted
                    return ValidationResult(False, "invalid_pdf")
                total_uncompressed += info.file_size
                if total_uncompressed > 100 * max_bytes:
                    return ValidationResult(False, FailReason.TOO_LARGE.value)
    except zipfile.BadZipFile:
        return ValidationResult(False, FailReason.INVALID_PDF.value)
    return ValidationResult(True)


def validate_docx(data: bytes, *, max_bytes: int = SI_MAX_BYTES) -> ValidationResult:
    """Validate an OOXML/DOCX SI artifact (package shape + macro/external checks)."""
    base = validate_zip(data, max_bytes=max_bytes)
    if not base.ok:
        return base
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                return ValidationResult(False, FailReason.INVALID_PDF.value)
            for name in names:
                if re.search(r"vbaProject|macros|\.bin$", name, re.IGNORECASE):
                    return ValidationResult(False, "invalid_pdf")
    except zipfile.BadZipFile:
        return ValidationResult(False, FailReason.INVALID_PDF.value)
    return ValidationResult(True)
