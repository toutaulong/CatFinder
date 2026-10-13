# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Keyword-group model and per-source query translation (spec §5)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from catfinder.enums import OaStatus, VersionType

FieldScope = Literal["title", "abstract", "title_abstract", "full_text", "author", "journal", "doi"]
Operator = Literal["and", "or"]
DatePrecision = Literal["day", "month", "year"]

DISCOVERY_SOURCES: tuple[str, ...] = ("openalex", "crossref", "core", "europepmc", "doaj")

# Field scope -> per-source prefix. ``None`` means the source cannot express the
# scope; the term is then rendered unscoped and the loss is recorded in ``degraded``.
_FIELD_MAP: dict[str, dict[str, str | None]] = {
    "openalex": {
        "title": "title has",
        "abstract": "abstract has",
        "title_abstract": "title/abstract has",
        "full_text": "full text has",
        "author": "byline has",
        "journal": None,
        "doi": None,
    },
    "core": {
        "title": "title:",
        "abstract": "abstract:",
        "author": "authors:",
        "full_text": "fullText:",
        "doi": "doi:",
        "title_abstract": None,
        "journal": None,
    },
    "doaj": {
        "title": "title:",
        "abstract": "abstract:",
        "doi": "doi:",
        "title_abstract": None,
        "full_text": None,
        "author": None,
        "journal": None,
    },
    "europepmc": {
        "title": "TITLE:",
        "abstract": "ABSTRACT:",
        "title_abstract": "TITLE_ABS:",
        "author": "AUTH:",
        "doi": "DOI:",
        "full_text": None,
        "journal": None,
    },
}


@dataclass(frozen=True)
class _SourceSyntax:
    """Rendering rules shared by the Boolean sources (Crossref is special-cased)."""

    field_map: dict[str, str | None]
    quote_phrases: bool
    not_supported: bool
    and_op: str
    or_op: str
    not_op: str


_SYNTAX: dict[str, _SourceSyntax] = {
    "openalex": _SourceSyntax(_FIELD_MAP["openalex"], True, False, "and", "or", "not"),
    "core": _SourceSyntax(_FIELD_MAP["core"], True, True, "AND", "OR", "NOT"),
    "doaj": _SourceSyntax(_FIELD_MAP["doaj"], True, False, "AND", "OR", "NOT"),
    "europepmc": _SourceSyntax(_FIELD_MAP["europepmc"], True, False, "AND", "OR", "NOT"),
}


class KeywordGroup(BaseModel):
    """A node in the §5 keyword-group Boolean tree."""

    model_config = ConfigDict(extra="forbid")

    operator: Operator = "and"
    field: FieldScope | None = None
    terms: list[str] = Field(default_factory=list)
    children: list[KeywordGroup] = Field(default_factory=list)
    negated: bool = False
    year_from: int | None = None
    year_to: int | None = None
    oa_only: bool = False


def keyword_group_hash(group: KeywordGroup) -> str:
    """Return the sha256 of the canonical JSON form (spec §5)."""
    canonical = json.dumps(group.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SourceQuery(BaseModel):
    """A translated query plus the degraded-feature log."""

    source: str
    rendered: str
    degraded: list[str] = Field(default_factory=list)
    # Filter-style parameters a source expresses outside its query string
    # (Crossref date/type filters). Keyed by the parameter name.
    filters: dict[str, str] = Field(default_factory=dict)


class SourceRecord(BaseModel):
    """A normalized record emitted by a discovery source."""

    source: str
    source_id: str
    doi: str | None = None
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


class DiscoverySource(Protocol):
    """Interface every discovery adapter implements."""

    source: str

    def search(self, group: KeywordGroup) -> AsyncIterator[SourceRecord]: ...


def translate(group: KeywordGroup, source: str) -> SourceQuery:
    """Render a keyword group into a source query with a degradation log."""
    if source not in DISCOVERY_SOURCES:
        raise ValueError(f"unknown discovery source: {source}")
    if source == "crossref":
        return _translate_crossref(group)
    return _translate_boolean(group, source)


def _render_term(term: str, field: str | None, syntax: _SourceSyntax) -> tuple[str, list[str]]:
    degraded: list[str] = []
    value = " ".join(term.split())
    prefix = ""
    if field is not None:
        mapped = syntax.field_map.get(field)
        if mapped is None:
            degraded.append(f"field scope {field!r} unsupported; rendered unscoped")
        else:
            prefix = mapped
    if syntax.quote_phrases and " " in value:
        value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    rendered = f"{prefix} {value}" if prefix else value
    return rendered, degraded


def _render_expr(group: KeywordGroup, syntax: _SourceSyntax) -> tuple[str, list[str]]:
    degraded: list[str] = []
    parts: list[str] = []
    for term in group.terms:
        rendered, term_degraded = _render_term(term, group.field, syntax)
        degraded.extend(term_degraded)
        parts.append(rendered)
    for child in group.children:
        child_expr, child_degraded = _render_expr(child, syntax)
        degraded.extend(child_degraded)
        if child_expr:
            parts.append(child_expr)
    parts = [p for p in parts if p]
    if not parts:
        expr = ""
    elif len(parts) == 1:
        expr = parts[0]
    else:
        joiner = f" {syntax.and_op} " if group.operator == "and" else f" {syntax.or_op} "
        expr = "(" + joiner.join(parts) + ")"
    if group.negated:
        if syntax.not_supported:
            degraded.append("NOT unsupported by source")
        elif expr:
            expr = f"{syntax.not_op} ({expr})"
    return expr, degraded


def _year_clause(source: str, year_from: int | None, year_to: int | None) -> str:
    if source == "openalex":
        clauses = []
        if year_from is not None:
            clauses.append(f"year >= ({year_from})")
        if year_to is not None:
            clauses.append(f"year <= ({year_to})")
        return " and ".join(clauses)
    if source == "core":
        clauses = []
        if year_from is not None:
            clauses.append(f'yearPublished>="{year_from}"')
        if year_to is not None:
            clauses.append(f'yearPublished<="{year_to}"')
        return " AND ".join(clauses)
    if source == "doaj":
        lo = year_from if year_from is not None else year_to
        hi = year_to if year_to is not None else year_from
        if lo is None or hi is None:
            return ""
        years = [f'bibjson.year.exact:"{year}"' for year in range(lo, hi + 1)]
        return "(" + " OR ".join(years) + ")"
    if source == "europepmc":
        start = str(year_from) if year_from is not None else "*"
        end = str(year_to) if year_to is not None else "*"
        return f"PUB_YEAR:[{start} TO {end}]"
    raise ValueError(f"unknown source: {source}")


def _translate_boolean(group: KeywordGroup, source: str) -> SourceQuery:
    syntax = _SYNTAX[source]
    expr, degraded = _render_expr(group, syntax)

    clauses = [expr] if expr else []
    if group.year_from is not None or group.year_to is not None:
        year = _year_clause(source, group.year_from, group.year_to)
        if source == "doaj" and not year:
            degraded.append("open-ended year range unsupported; year clause dropped")
        else:
            clauses.append(year)
    if group.oa_only:
        if source == "openalex":
            clauses.append("open access is (true)")
        elif source == "europepmc":
            clauses.append("OPEN_ACCESS:Y")
        elif source == "core":
            degraded.append("OA-only unsupported by source")
        elif source == "doaj":
            degraded.append("OA-only is a source-level no-op (DOAJ indexes OA journals)")

    if not clauses:
        rendered = ""
    elif len(clauses) == 1:
        rendered = clauses[0]
    else:
        joiner = f" {syntax.and_op} "
        rendered = "(" + joiner.join(clauses) + ")"

    if source == "openalex":
        rendered = f"works where ({rendered})" if rendered else "works where (true)"

    return SourceQuery(source=source, rendered=rendered, degraded=degraded)


def _translate_crossref(group: KeywordGroup) -> SourceQuery:
    degraded: list[str] = []
    terms: list[str] = []

    def collect(node: KeywordGroup) -> None:
        terms.extend(" ".join(term.split()) for term in node.terms)
        if node.field is not None:
            degraded.append(f"field scope {node.field!r} lost; query.bibliographic is general")
        if node.negated:
            degraded.append("NOT unsupported; applied locally")
        for child in node.children:
            collect(child)

    collect(group)
    if group.children:
        degraded.append("nested/AND/OR structure flattened for query.bibliographic")
    if len(terms) > 1:
        degraded.append("multi-term AND semantics not preserved by query.bibliographic")

    filters: dict[str, str] = {}
    date_filters = []
    if group.year_from is not None:
        date_filters.append(f"from-pub-date:{group.year_from}-01-01")
    if group.year_to is not None:
        date_filters.append(f"until-pub-date:{group.year_to}-12-31")
    if date_filters:
        filters["filter"] = ",".join(date_filters)
    if group.oa_only:
        degraded.append("OA-only unsupported by Crossref")

    return SourceQuery(
        source="crossref",
        rendered=" ".join(terms),
        degraded=degraded,
        filters=filters,
    )
