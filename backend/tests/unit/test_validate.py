# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for PDF/HTML/archive validation and body classification (spec §9)."""

from __future__ import annotations

import io
import zipfile

from catfinder.enums import FetchOutcome
from catfinder.retrieval.validate import (
    classify_html_body,
    classify_response,
    looks_like_bot_challenge,
    normalize_license,
    validate_docx,
    validate_jats,
    validate_pdf,
    validate_zip,
)


def _pdf(size: int = 12_000, with_eof: bool = True) -> bytes:
    body = b"%PDF-1.4\n" + b"x" * size
    return body + b"\n%%EOF" if with_eof else body


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_classify_response_status_first() -> None:
    assert classify_response(404) == FetchOutcome.NOT_FOUND
    assert classify_response(429) == FetchOutcome.THROTTLED
    assert classify_response(403) == FetchOutcome.BLOCKED
    assert classify_response(500) == FetchOutcome.NETWORK_ERROR
    assert classify_response(200) == FetchOutcome.SUCCESS
    assert classify_response(None) == FetchOutcome.DECLARED_BLOCKED


def test_looks_like_bot_challenge() -> None:
    assert looks_like_bot_challenge({"cf-mitigated": "challenge"}, None) is True
    assert looks_like_bot_challenge({"Server-Timing": "chlray;desc=x"}, None) is True
    assert looks_like_bot_challenge({"cf-ray": "abc123"}, None) is False  # not alone sufficient
    assert looks_like_bot_challenge(None, "<html>Just a moment...</html>") is True
    assert looks_like_bot_challenge(None, "<html>challenges.cloudflare.com</html>") is True
    assert looks_like_bot_challenge(None, "<html>captcha required</html>") is True
    assert (
        looks_like_bot_challenge(None, "<html><title>Preparing to download ...</title></html>")
        is True
    )
    assert looks_like_bot_challenge(None, "const POW_CHALLENGE = 'x'") is True
    assert looks_like_bot_challenge(None, "<html>access denied</html>") is False
    assert looks_like_bot_challenge(None, None) is False


def test_validate_pdf() -> None:
    assert validate_pdf(_pdf()).ok is True
    assert validate_pdf(b"<html><body>paywall</body></html>").fail_reason == "html_instead_of_pdf"
    assert validate_pdf(b"not a pdf" * 100).fail_reason == "invalid_pdf"
    assert validate_pdf(b"%PDF-1.4\n%%EOF").fail_reason == "invalid_pdf"  # too small
    assert validate_pdf(_pdf(with_eof=False)).fail_reason == "invalid_pdf"  # truncated
    assert validate_pdf(_pdf(), max_bytes=100).fail_reason == "too_large"


def test_validate_jats() -> None:
    jats = (
        b'<?xml version="1.0"?><article><front><article-meta>'
        b"<title>t</title></article-meta></front><body/></article>"
    )
    assert validate_jats(jats).ok is True
    namespaced = b'<article xmlns="http://jats.nlm.nih.gov/ns/archiving/1.0/"><body/></article>'
    assert validate_jats(namespaced).ok is True
    assert validate_jats(b"<html><body>paywall</body></html>").ok is False
    assert validate_jats(b"%PDF-1.4\n%%EOF").ok is False
    assert validate_jats(b"<book/>").ok is False  # not an article root
    assert validate_jats(b"<article><unclosed>").ok is False  # malformed


def test_classify_html_body() -> None:
    assert classify_html_body("<html>checking your browser</html>") == FetchOutcome.CHALLENGE
    assert classify_html_body("<html>sign in to access</html>") == FetchOutcome.PAYWALLED
    assert classify_html_body("<html>404 not found</html>") == FetchOutcome.NOT_FOUND
    assert (
        classify_html_body('<meta name="citation_pdf_url" content="x.pdf">') == FetchOutcome.SUCCESS
    )
    assert classify_html_body("<html>generic shell</html>") == FetchOutcome.INVALID_CONTENT


def test_normalize_license() -> None:
    assert normalize_license("CC BY-NC-ND 4.0") == "cc-by-nc-nd"
    assert normalize_license("Creative Commons Attribution License") == "cc-by"
    assert normalize_license("arXiv non-exclusive distribution licence 1.0") == "arxiv-nonexclusive"
    assert normalize_license("gibberish") == "unknown"
    assert normalize_license(None) is None


def test_validate_zip() -> None:
    assert validate_zip(_zip({"a.txt": b"hello", "b.txt": b"world"})).ok is True
    assert validate_zip(_zip({"../evil.txt": b"x"})).ok is False  # traversal
    assert validate_zip(b"not a zip").ok is False  # corrupt


def test_validate_docx() -> None:
    minimal = _zip({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<document/>"})
    assert validate_docx(minimal).ok is True
    assert validate_docx(_zip({"word/document.xml": b"<document/>"})).ok is False
    macro_docx = _zip(
        {
            "[Content_Types].xml": b"<T/>",
            "word/document.xml": b"<d/>",
            "word/vbaProject.bin": b"x",
        }
    )
    assert validate_docx(macro_docx).ok is False
