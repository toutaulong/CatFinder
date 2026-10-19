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
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder import logging as catlogger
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
from catfinder.retrieval.validate import validate_pdf
from catfinder.storage.writer import MAIN_MAX_BYTES, ByteCeilingError, register_blob, write_bounded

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


class Ladder:
    """Orchestrates the main-PDF ladder for one article (spec §8)."""

    def __init__(
        self,
        session: AsyncSession,
        client: httpx.AsyncClient,
        *,
        output_root: Path,
        sources: list[MainSource],
    ) -> None:
        self._session = session
        self._client = client
        self._output_root = output_root
        self._sources = sources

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
            except (httpx.RequestError, UnsafeUrlError) as exc:
                # A transport or URL-safety failure in one source must not wedge
                # the whole article; skip the source and let the ladder try the rest.
                counts.append(f"{source.source}=error")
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
        main_stored = False
        outcomes: list[FetchOutcome] = []
        for candidate in candidates:
            if candidate.role != FileRole.MAIN.value or main_stored:
                continue
            model_candidate = await self._persist_candidate(article, candidate)
            outcome = await self._attempt(article, candidate, model_candidate)
            outcomes.append(outcome)
            if outcome is FetchOutcome.SUCCESS:
                main_stored = True

        if main_stored:
            article.download_status = DownloadStatus.DOWNLOADED.value
            article.downloaded_at = utc_now()
        elif self._all_bot_blocked(outcomes):
            await review_handoff.mark_bot_blocked(self._session, article)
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
    ) -> FetchOutcome:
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
            return FetchOutcome.DECLARED_BLOCKED
        if not candidate.url:
            await self._record_attempt(
                article, model_candidate, candidate, blocking.classify_block(None)
            )
            return FetchOutcome.DECLARED_BLOCKED

        target = self._target_path(article)
        target.parent.mkdir(parents=True, exist_ok=True)

        tried: set[str] = set()
        urls = [candidate.url]
        outcome = FetchOutcome.INVALID_CONTENT
        while urls:
            url = urls.pop(0)
            if url in tried:
                continue
            tried.add(url)
            outcome, html = await self._try_url(article, candidate, model_candidate, url, target)
            if outcome is FetchOutcome.SUCCESS:
                return FetchOutcome.SUCCESS
            # An HTML page (DOI resolver / JS viewer) usually links the real PDF.
            if html:
                extracted = _extract_pdf_url(html)
                if extracted and extracted not in tried:
                    urls.append(extracted)
                    continue
            # A direct-PDF 403/404 often means the landing page serves the current
            # accessible PDF; resolve it as a fallback.
            if (
                outcome in (FetchOutcome.BLOCKED, FetchOutcome.NOT_FOUND)
                and article.landing_page_url
            ):
                landing_pdf = await self._resolve_landing(article)
                if landing_pdf and landing_pdf not in tried:
                    urls.append(landing_pdf)
                    continue
            break
        target.unlink(missing_ok=True)
        return outcome

    async def _try_url(
        self,
        article: Article,
        candidate: Candidate,
        model_candidate: FetchCandidate,
        url: str,
        target: Path,
    ) -> tuple[FetchOutcome, str | None]:
        """Download ``url`` to ``target``; return (outcome, html_or_None)."""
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
            return FetchOutcome.BLOCKED, None

        final_url: str | None = None
        try:
            async with safe_stream(
                self._client, "GET", url, resolve=resolve_and_validate
            ) as response:
                body_hint = (
                    await self._read_body_hint(response) if response.status_code != 200 else None
                )
                info = blocking.classify_block(
                    response.status_code, dict(response.headers), body_hint
                )
                if info.outcome is not FetchOutcome.SUCCESS:
                    await self._record_attempt(article, model_candidate, candidate, info)
                    return info.outcome, None
                final_url = str(response.url)
                try:
                    async with asyncio.timeout(_DOWNLOAD_TIMEOUT_S):
                        sha256, size = await write_bounded(
                            response.aiter_bytes(), target, max_bytes=MAIN_MAX_BYTES
                        )
                except TimeoutError:
                    target.unlink(missing_ok=True)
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
                    return FetchOutcome.TIMEOUT, None
        except UnsafeUrlError as exc:
            target.unlink(missing_ok=True)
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
            return FetchOutcome.BLOCKED, None
        except httpx.RequestError as exc:
            target.unlink(missing_ok=True)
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
            return FetchOutcome.NETWORK_ERROR, None
        except ByteCeilingError:
            target.unlink(missing_ok=True)
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.INVALID_CONTENT, block_reason_code="too_large"
                ),
            )
            return FetchOutcome.INVALID_CONTENT, None

        data = target.read_bytes()
        result = validate_pdf(data)
        if not result.ok:
            html = None
            if result.fail_reason == FailReason.HTML_INSTEAD_OF_PDF.value:
                html = data.decode("utf-8", errors="replace")
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.INVALID_CONTENT, block_reason_code=result.fail_reason
                ),
            )
            return FetchOutcome.INVALID_CONTENT, html

        await register_blob(self._session, sha256, size_bytes=size, fmt="pdf")
        self._session.add(
            ArticleFile(
                article_id=article.id,
                sha256=sha256,
                role=FileRole.MAIN.value,
                ordinal=0,
                source=candidate.source,
                source_url=url,
                final_url=final_url or url,
                original_filename="article.pdf",
                format="pdf",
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
        article.pdf_url_used = url
        await self._record_attempt(
            article,
            model_candidate,
            candidate,
            blocking.BlockInfo(outcome=FetchOutcome.SUCCESS, http_status=200),
        )
        return FetchOutcome.SUCCESS, None

    @staticmethod
    def _all_bot_blocked(outcomes: list[FetchOutcome]) -> bool:
        """True when every route attempt hit a publisher bot challenge."""
        if not outcomes:
            return False
        return any(o is FetchOutcome.CHALLENGE for o in outcomes) and all(
            o in (FetchOutcome.CHALLENGE, FetchOutcome.DECLARED_BLOCKED) for o in outcomes
        )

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
        article.folder_name = folder_name
        article.folder_path = str(self._output_root / "downloads" / folder_name)
        return self._output_root / "downloads" / folder_name / "article.pdf"
