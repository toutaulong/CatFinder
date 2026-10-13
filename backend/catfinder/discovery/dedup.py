# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Union-merge source records by canonical DOI with per-field provenance (spec §5)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence

from pydantic import BaseModel, Field

from catfinder.discovery.doi import canonicalize_doi, normalize_surname
from catfinder.discovery.queries import DatePrecision, SourceRecord
from catfinder.enums import OaStatus, VersionType

SOURCE_PRECEDENCE: tuple[str, ...] = ("openalex", "crossref", "core", "europepmc", "doaj")

_SYNTHETIC_PREFIX = "catfinder:fallback:"


class MergedArticle(BaseModel):
    """The union of one DOI's records with per-field source provenance."""

    doi: str
    doi_display: str | None = None
    doi_source: str = "direct"
    title: str | None = None
    abstract: str | None = None
    authors: list[str] = Field(default_factory=list)
    first_author_surname: str | None = None
    journal: str | None = None
    issn: str | None = None
    publisher: str | None = None
    license: str | None = None
    language: str | None = None
    type: str | None = None
    year: int | None = None
    publication_date: str | None = None
    date_precision: DatePrecision | None = None
    citation_count: int | None = None
    oa_status: OaStatus | None = None
    is_oa: bool | None = None
    version_type: VersionType | None = None
    is_retracted: bool | None = None
    landing_page_url: str | None = None
    pdf_url_used: str | None = None
    provenance: dict[str, str] = Field(default_factory=dict)


def fallback_key(record: SourceRecord) -> tuple[str, str, int] | None:
    """Return a DOI-less grouping key (title + first-author surname + year)."""
    if not record.title or not record.first_author_surname or record.year is None:
        return None
    title = " ".join(record.title.lower().split())
    return (title, normalize_surname(record.first_author_surname), record.year)


def _synthetic_key(fallback: tuple[str, str, int]) -> str:
    digest = hashlib.sha256("|".join(str(x) for x in fallback).encode("utf-8")).hexdigest()[:32]
    return f"{_SYNTHETIC_PREFIX}{digest}"


def _pick_value(
    records: list[SourceRecord],
    getter: Callable[[SourceRecord], object | None],
) -> tuple[object | None, str | None]:
    for record in records:
        value = getter(record)
        if value is not None:
            return value, record.source
    return None, None


def _authors(record: SourceRecord) -> list[str] | None:
    return record.authors or None


def _merge_group(
    key: str, records: list[SourceRecord], precedence: dict[str, int]
) -> MergedArticle:
    ordered = sorted(records, key=lambda r: precedence.get(r.source, len(precedence)))
    article = MergedArticle(doi=key)
    specs: list[tuple[str, Callable[[SourceRecord], object | None]]] = [
        ("doi_display", lambda r: r.doi_display),
        ("doi_source", lambda r: r.doi_source),
        ("title", lambda r: r.title),
        ("abstract", lambda r: r.abstract),
        ("first_author_surname", lambda r: r.first_author_surname),
        ("journal", lambda r: r.journal),
        ("issn", lambda r: r.issn),
        ("publisher", lambda r: r.publisher),
        ("license", lambda r: r.license),
        ("language", lambda r: r.language),
        ("type", lambda r: r.type),
        ("year", lambda r: r.year),
        ("publication_date", lambda r: r.publication_date),
        ("date_precision", lambda r: r.date_precision),
        ("citation_count", lambda r: r.citation_count),
        ("oa_status", lambda r: r.oa_status),
        ("is_oa", lambda r: r.is_oa),
        ("version_type", lambda r: r.version_type),
        ("is_retracted", lambda r: r.is_retracted),
        ("landing_page_url", lambda r: r.landing_page_url),
        ("pdf_url_used", lambda r: r.pdf_url_used),
        ("authors", _authors),
    ]
    for field, getter in specs:
        value, source = _pick_value(ordered, getter)
        if value is not None:
            setattr(article, field, value)
            if source is not None:
                article.provenance[field] = source
    return article


def merge(records: list[SourceRecord], order: Sequence[str]) -> list[MergedArticle]:
    """Union records by canonical DOI (or title+author+year when DOI-less)."""
    precedence = {source: index for index, source in enumerate(order)}
    groups: dict[str, list[SourceRecord]] = {}
    keys: list[str] = []
    for record in records:
        key = canonicalize_doi(record.doi) if record.doi else None
        if key is None:
            fallback = fallback_key(record)
            if fallback is None:
                continue
            key = _synthetic_key(fallback)
        if key not in groups:
            groups[key] = []
            keys.append(key)
        groups[key].append(record)

    merged: list[MergedArticle] = []
    for key in keys:
        article = _merge_group(key, groups[key], precedence)
        if key.startswith(_SYNTHETIC_PREFIX):
            article.doi_source = "fallback"
            article.doi_display = None
        merged.append(article)
    return merged
