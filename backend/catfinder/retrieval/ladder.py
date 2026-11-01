# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-article retrieval ladder (spec §8): collect → dedupe/order → attempt → validate → store."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder import logging as catlogger
from catfinder.core.ratelimit import CircuitBreaker
from catfinder.db.models import Article, ArticleFile, FetchAttempt, FetchCandidate, utc_now
from catfinder.enums import DownloadStatus, FailReason, FetchOutcome, FileRole
from catfinder.retrieval import blocking, review_handoff
from catfinder.retrieval.candidates import FetchCandidate as Candidate
from catfinder.retrieval.candidates import dedupe, order
from catfinder.retrieval.url_safety import (
    UnsafeUrlError,
    resolve_and_validate,
    safe_get,
    safe_stream,
    validate_url,
)
from catfinder.retrieval.validate import looks_like_bot_challenge, validate_jats, validate_pdf
from catfinder.storage.writer import (
    MAIN_MAX_BYTES,
    ByteCeilingError,
    incoming_path,
    register_blob,
    write_bounded,
)

# Per-candidate download budget (in addition to the client's 30s per-chunk
# read timeout) so a slow-dribbling publisher cannot stall a route forever.
_DOWNLOAD_TIMEOUT_S = 60.0

logger = catlogger.get_logger(__name__)


def _extract_pdf_url(html: str) -> str | None:
    """Extract a direct PDF URL from an HTML page (DOI resolver / JS viewer)."""
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:  # noqa: BLE001
        return None
    meta = soup.find("meta", attrs={"name": "citation_pdf_url"})
    if meta is not None and meta.get("content"):
        return str(meta["content"])
    link = soup.find("link", type="application/pdf", href=True)
    if link is not None:
        return str(link["href"])
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"])
        text = anchor.get_text(" ", strip=True).lower()
        if href.lower().endswith(".pdf") and ("download" in text or "pdf" in text):
            return href
    return None


class TerminalState(StrEnum):
    """Terminal ladder outcomes, mirrored onto article + manual-review state."""

    MAIN_SUCCESS = "main_success"
    MAIN_EXHAUSTED = "main_exhausted"
    SI_ONLY = "si_only"
    SI_UNRESOLVED = "si_unresolved"


def transition_terminal(*, main_files: int, si_files: int, advertised_si: int = 0) -> TerminalState:
    """Derive the terminal state from main/SI outcomes (spec §8)."""
    if main_files > 0:
        if advertised_si > 0 and si_files == 0:
            return TerminalState.SI_UNRESOLVED
        return TerminalState.MAIN_SUCCESS
    if si_files > 0:
        return TerminalState.SI_ONLY
    return TerminalState.MAIN_EXHAUSTED


class MainSource(Protocol):
    """A retrieval provider/adapters that emits main-PDF candidates."""

    source: str

    def enabled(self) -> bool: ...

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[Candidate]: ...


# Route outcomes that indicate the publisher/route is intentionally not
# accessible to us (bot wall, entitlement gate, robots exclusion, plain 403).
_HARD_BLOCK_OUTCOMES = frozenset(
    {
        FetchOutcome.CHALLENGE,
        FetchOutcome.DECLARED_BLOCKED,
        FetchOutcome.PAYWALLED,
        FetchOutcome.ROBOTS_DENIED,
        FetchOutcome.BLOCKED,
    }
)

# "Benign absence" outcomes: the OA location simply had no PDF. These do not
# indicate our retrieval was wrong, so a 404 alongside a hard block still
# counts as blocked rather than failed.
_BENIGN_ABSENCE_OUTCOMES = frozenset({FetchOutcome.NOT_FOUND})


class Ladder:
    """Orchestrates the main-PDF ladder for one article (spec §8)."""

    def __init__(
        self,
        session: AsyncSession,
        client: httpx.AsyncClient,
        *,
        output_root: Path,
        sources: list[MainSource],
        breaker: CircuitBreaker | None = None,
    ) -> None:
        self._session = session
        self._client = client
        self._output_root = output_root
        self._sources = sources
        self._breaker = breaker

    async def retrieve(self, article: Article) -> str:
        """Run the main ladder to completion for one article; return the candidate breakdown."""
        source_order = [source.source for source in self._sources]
        collected: list[Candidate] = []
        counts: list[str] = []
        for source in self._sources:
            if not source.enabled():
                counts.append(f"{source.source}=disabled")
                continue
            try:
                before = len(collected)
                collected.extend(await source.collect_main(article, self._client))
                counts.append(f"{source.source}={len(collected) - before}")
                if self._breaker is not None:
                    self._breaker.record_success(source.source)
            except (httpx.RequestError, UnsafeUrlError) as exc:
                # A transport or URL-safety failure in one source must not wedge
                # the whole article; skip the source and let the ladder try the rest.
                counts.append(f"{source.source}=error")
                if self._breaker is not None:
                    self._breaker.record_failure(source.source)
                logger.warning("source %s collect failed: %s", source.source, exc)

        hint = 1 if article.pdf_url_used else 0
        counts.append(f"discovery_pdf_hint={hint}")
        logger.info("article %s candidates: %s", article.id, ", ".join(counts))

        candidates = order(dedupe(collected), source_order)
        # A direct PDF URL captured during discovery (e.g. OpenAlex best-OA
        # location) is tried first, ahead of every re-discovered route.
        if article.pdf_url_used:
            candidates.insert(
                0,
                Candidate(
                    source="discovery",
                    adapter_id="discovery",
                    route_id="discovery_pdf_hint",
                    role="main",
                    url=article.pdf_url_used,
                    format_hint="pdf",
                    discovered_from=[{"source": "discovery"}],
                ),
            )
        main_fmt: str | None = None
        outcomes: list[FetchOutcome] = []
        for candidate in candidates:
            if candidate.role != FileRole.MAIN.value or main_fmt == "pdf":
                continue
            model_candidate = await self._persist_candidate(article, candidate)
            outcome, fmt = await self._attempt(article, candidate, model_candidate)
            outcomes.append(outcome)
            if fmt == "pdf":
                main_fmt = "pdf"
            elif fmt == "jats" and main_fmt is None:
                main_fmt = "jats"

        if main_fmt is not None:
            article.download_status = DownloadStatus.DOWNLOADED.value
            article.downloaded_at = utc_now()
        elif self._blocked_as_expected(outcomes):
            reason = (
                FailReason.CHALLENGE_PAGE.value
                if any(o is FetchOutcome.CHALLENGE for o in outcomes)
                else FailReason.PAYWALLED.value
            )
            await review_handoff.mark_bot_blocked(self._session, article, reason)
        else:
            await review_handoff.mark_main_exhausted(self._session, article)
        await self._session.flush()
        return ", ".join(counts)

    async def _persist_candidate(self, article: Article, candidate: Candidate) -> FetchCandidate:
        row = FetchCandidate(
            article_id=article.id,
            role=candidate.role,
            source=candidate.source,
            adapter_id=candidate.adapter_id,
            route_id=candidate.route_id,
            url=candidate.url,
            landing_page_url=candidate.landing_page_url,
            format_hint=candidate.format_hint,
            mime_hint=candidate.mime_hint,
            version_type=candidate.version_type,
            license_raw=candidate.license_raw,
            access_basis=candidate.access_basis,
            priority=candidate.priority,
            requires_entitlement=candidate.requires_entitlement,
            declared_blocked=candidate.declared_blocked,
            block_reason_code=candidate.block_reason_code,
            block_reason=candidate.block_reason,
            discovered_from=candidate.discovered_from,
            status="pending",
        )
        self._session.add(row)
        await self._session.flush()
        return row

    async def _attempt(
        self, article: Article, candidate: Candidate, model_candidate: FetchCandidate
    ) -> tuple[FetchOutcome, str | None]:
        if candidate.declared_blocked:
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.declared_block(
                    candidate.block_reason_code or "publisher_pdf_route_not_automated",
                    candidate.block_reason or "",
                ),
            )
            return FetchOutcome.DECLARED_BLOCKED, None
        if not candidate.url:
            await self._record_attempt(
                article, model_candidate, candidate, blocking.classify_block(None)
            )
            return FetchOutcome.DECLARED_BLOCKED, None

        target = self._target_path(article)

        tried: set[str] = set()
        # The candidate's own URL carries its API-key headers; derived URLs
        # (HTML-extracted / landing-fallback) must not inherit them.
        urls: list[tuple[str, dict[str, str] | None]] = [(candidate.url, candidate.request_headers)]
        outcome = FetchOutcome.INVALID_CONTENT
        stored_fmt: str | None = None
        while urls:
            url, headers = urls.pop(0)
            if url in tried:
                continue
            tried.add(url)
            outcome, html, fmt = await self._try_url(
                article, candidate, model_candidate, url, target, headers
            )
            if fmt == "pdf":
                return FetchOutcome.SUCCESS, "pdf"
            if fmt == "jats":
                stored_fmt = "jats"
            # An HTML page (DOI resolver / JS viewer) usually links the real PDF.
            if html:
                extracted = _extract_pdf_url(html)
                if extracted and extracted not in tried:
                    urls.append((extracted, None))
                    continue
            # A direct-PDF 403/404 — or a JATS-only success — may still have an
            # accessible PDF on the landing page; resolve it as a fallback.
            want_landing = (
                outcome in (FetchOutcome.BLOCKED, FetchOutcome.NOT_FOUND) or fmt == "jats"
            )
            if want_landing and article.landing_page_url:
                landing_pdf = await self._resolve_landing(article)
                if landing_pdf and landing_pdf not in tried:
                    urls.append((landing_pdf, None))
                    continue
            break
        if stored_fmt == "jats":
            return FetchOutcome.SUCCESS, "jats"
        return outcome, None

    async def _try_url(
        self,
        article: Article,
        candidate: Candidate,
        model_candidate: FetchCandidate,
        url: str,
        target: Path,
        headers: dict[str, str] | None,
    ) -> tuple[FetchOutcome, str | None, str | None]:
        """Download ``url`` to a staging file, then move it into ``target`` on success.

        Returns ``(outcome, html_or_None, stored_fmt)``.
        """
        tmp = incoming_path(self._output_root / "downloads")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        try:
            validate_url(url)
            await resolve_and_validate(url)
        except UnsafeUrlError as exc:
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.BLOCKED,
                    block_reason_code="unsafe_url",
                    block_reason=exc.message,
                ),
            )
            return FetchOutcome.BLOCKED, None, None

        final_url: str | None = None
        try:
            async with safe_stream(
                self._client,
                "GET",
                url,
                resolve=resolve_and_validate,
                headers=headers,
            ) as response:
                body_hint = (
                    await self._read_body_hint(response) if response.status_code != 200 else None
                )
                info = blocking.classify_block(
                    response.status_code, dict(response.headers), body_hint
                )
                if info.outcome is not FetchOutcome.SUCCESS:
                    await self._record_attempt(article, model_candidate, candidate, info)
                    return info.outcome, None, None
                final_url = str(response.url)
                try:
                    async with asyncio.timeout(_DOWNLOAD_TIMEOUT_S):
                        sha256, size = await write_bounded(
                            response.aiter_bytes(), tmp, max_bytes=MAIN_MAX_BYTES
                        )
                except TimeoutError:
                    tmp.unlink(missing_ok=True)
                    await self._record_attempt(
                        article,
                        model_candidate,
                        candidate,
                        blocking.BlockInfo(
                            outcome=FetchOutcome.TIMEOUT,
                            block_reason_code="timeout",
                            retryable=True,
                        ),
                    )
                    return FetchOutcome.TIMEOUT, None, None
        except UnsafeUrlError as exc:
            tmp.unlink(missing_ok=True)
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.BLOCKED,
                    block_reason_code="unsafe_url",
                    block_reason=exc.message,
                ),
            )
            return FetchOutcome.BLOCKED, None, None
        except httpx.RequestError as exc:
            tmp.unlink(missing_ok=True)
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.NETWORK_ERROR,
                    retryable=True,
                    block_reason_code="network_error",
                    block_reason=str(exc),
                ),
            )
            return FetchOutcome.NETWORK_ERROR, None, None
        except ByteCeilingError:
            tmp.unlink(missing_ok=True)
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.INVALID_CONTENT, block_reason_code="too_large"
                ),
            )
            return FetchOutcome.INVALID_CONTENT, None, None

        data = tmp.read_bytes()
        result = validate_pdf(data)
        if not result.ok:
            # JATS XML full-text fallback: publisher TDM APIs return XML, not a
            # PDF. Store the XML as the main artifact when it is valid JATS.
            if validate_jats(data).ok:
                self._place(tmp, target)
                await self._store_main(
                    article,
                    candidate,
                    model_candidate,
                    url,
                    final_url,
                    sha256,
                    size,
                    "jats",
                    target,
                )
                return FetchOutcome.SUCCESS, None, "jats"
            html = None
            if result.fail_reason == FailReason.HTML_INSTEAD_OF_PDF.value:
                html = data.decode("utf-8", errors="replace")
                # A 200 HTML body that is actually a bot challenge (Cloudflare,
                # NCBI proof-of-work, CAPTCHA) is a block, not a broken PDF URL.
                if looks_like_bot_challenge(None, html):
                    tmp.unlink(missing_ok=True)
                    await self._record_attempt(
                        article,
                        model_candidate,
                        candidate,
                        blocking.BlockInfo(
                            outcome=FetchOutcome.CHALLENGE, block_reason_code="bot_challenge"
                        ),
                    )
                    return FetchOutcome.CHALLENGE, None, None
            tmp.unlink(missing_ok=True)
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.INVALID_CONTENT, block_reason_code=result.fail_reason
                ),
            )
            return FetchOutcome.INVALID_CONTENT, html, None

        self._place(tmp, target)
        await self._store_main(
            article, candidate, model_candidate, url, final_url, sha256, size, "pdf", target
        )
        return FetchOutcome.SUCCESS, None, "pdf"

    async def _store_main(
        self,
        article: Article,
        candidate: Candidate,
        model_candidate: FetchCandidate,
        url: str,
        final_url: str | None,
        sha256: str,
        size: int,
        fmt: str,
        target: Path,
    ) -> None:
        """Persist a validated main artifact (``pdf`` or ``jats``) as the article file."""
        if fmt == "pdf":
            # A PDF supersedes any earlier JATS fallback artifact.
            await self._remove_main_jats(article)
        filename = "article.pdf" if fmt == "pdf" else "article.xml"
        final_path = target.with_name(filename)
        if final_path != target:
            target.replace(final_path)
        # The folder only materialises now, on a validated artifact, so a
        # failed or blocked article never leaves an empty directory behind.
        article.folder_name = target.parent.name
        article.folder_path = str(target.parent)
        await register_blob(
            self._session,
            sha256,
            size_bytes=size,
            fmt=fmt,
            mime="application/pdf" if fmt == "pdf" else "application/xml",
        )
        self._session.add(
            ArticleFile(
                article_id=article.id,
                sha256=sha256,
                role=FileRole.MAIN.value,
                ordinal=0,
                source=candidate.source,
                source_url=url,
                final_url=final_url or url,
                original_filename=filename,
                format=fmt,
                size_bytes=size,
                status="downloaded",
                validation_result="valid",
                version_type=candidate.version_type,
                adapter_id=candidate.adapter_id,
                route_id=candidate.route_id,
                license_raw=candidate.license_raw,
            )
        )
        article.retrieval_source = candidate.source
        if fmt == "pdf":
            article.pdf_url_used = url
        await self._record_attempt(
            article,
            model_candidate,
            candidate,
            blocking.BlockInfo(outcome=FetchOutcome.SUCCESS, http_status=200),
        )

    async def _remove_main_jats(self, article: Article) -> None:
        """Delete a previously-stored main JATS artifact (superseded by a PDF)."""
        rows = list(
            await self._session.scalars(
                select(ArticleFile).where(
                    ArticleFile.article_id == article.id,
                    ArticleFile.role == FileRole.MAIN.value,
                    ArticleFile.format == "jats",
                )
            )
        )
        for row in rows:
            if article.folder_path:
                Path(article.folder_path, "article.xml").unlink(missing_ok=True)
            await self._session.delete(row)

    @staticmethod
    def _blocked_as_expected(outcomes: list[FetchOutcome]) -> bool:
        """True when the article was blocked as expected rather than genuinely failed.

        A hard block only degrades to ``failed`` when some route produced an
        actionable failure we can fix or retry (invalid content, network
        error, timeout, throttling). A benign 404 from an OA mirror does not.
        """
        if not outcomes:
            return False
        if not any(o in _HARD_BLOCK_OUTCOMES for o in outcomes):
            return False
        return all(o in _HARD_BLOCK_OUTCOMES or o in _BENIGN_ABSENCE_OUTCOMES for o in outcomes)

    async def _read_body_hint(self, response: httpx.Response) -> str | None:
        """Read a bounded prefix of a non-200 body to classify bot challenges."""
        chunks: list[bytes] = []
        total = 0
        try:
            async with asyncio.timeout(10.0):
                async for chunk in response.aiter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= 64 * 1024:
                        break
        except (TimeoutError, httpx.RequestError):
            return None
        data = b"".join(chunks)
        return data.decode("utf-8", errors="replace")[:8192] if data else None

    async def _resolve_landing(self, article: Article) -> str | None:
        """Fetch the OA landing page and return its direct PDF link (if any)."""
        landing = article.landing_page_url
        if not landing:
            return None
        try:
            response = await safe_get(self._client, landing, resolve=resolve_and_validate)
        except (UnsafeUrlError, httpx.RequestError):
            return None
        if response.status_code != 200:
            return None
        return _extract_pdf_url(response.text)

    async def _record_attempt(
        self,
        article: Article,
        model_candidate: FetchCandidate,
        candidate: Candidate,
        info: blocking.BlockInfo,
    ) -> None:
        self._session.add(
            FetchAttempt(
                candidate_id=model_candidate.id,
                article_id=article.id,
                role=candidate.role,
                source=candidate.source,
                adapter_id=candidate.adapter_id,
                route_id=candidate.route_id,
                url_tried=candidate.url,
                http_status=info.http_status,
                outcome=info.outcome.value,
                retryable=info.retryable,
                retry_after=info.retry_after,
                block_reason_code=info.block_reason_code,
                block_reason=info.block_reason,
                attempt_no=1,
                attempted_at=utc_now(),
            )
        )
        await self._session.flush()

    def _target_path(self, article: Article) -> Path:
        folder_name = article.folder_name or (
            article.doi.replace("/", "_") if article.doi else f"article-{article.id}"
        )
        return self._output_root / "downloads" / folder_name / "article.pdf"

    def _place(self, tmp: Path, target: Path) -> None:
        """Materialise the article folder and move a validated staging file into it."""
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(target)
