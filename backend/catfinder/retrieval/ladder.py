# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-article retrieval ladder (spec §8): collect → dedupe/order → attempt → validate → store."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder import logging as catlogger
from catfinder.db.models import Article, ArticleFile, FetchAttempt, FetchCandidate, utc_now
from catfinder.enums import DownloadStatus, FetchOutcome, FileRole
from catfinder.retrieval import blocking, review_handoff
from catfinder.retrieval.candidates import FetchCandidate as Candidate
from catfinder.retrieval.candidates import dedupe, order
from catfinder.retrieval.url_safety import (
    UnsafeUrlError,
    resolve_and_validate,
    safe_stream,
    validate_url,
)
from catfinder.retrieval.validate import validate_pdf
from catfinder.storage.writer import MAIN_MAX_BYTES, ByteCeilingError, register_blob, write_bounded

# Per-candidate download budget (in addition to the client's 30s per-chunk
# read timeout) so a slow-dribbling publisher cannot stall a route forever.
_DOWNLOAD_TIMEOUT_S = 60.0

logger = catlogger.get_logger(__name__)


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
        for candidate in candidates:
            if candidate.role != FileRole.MAIN.value or main_stored:
                continue
            model_candidate = await self._persist_candidate(article, candidate)
            outcome = await self._attempt(article, candidate, model_candidate)
            if outcome is FetchOutcome.SUCCESS:
                main_stored = True

        if main_stored:
            article.download_status = DownloadStatus.DOWNLOADED.value
            article.downloaded_at = utc_now()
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

        try:
            validate_url(candidate.url)
            await resolve_and_validate(candidate.url)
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
            return FetchOutcome.BLOCKED

        target = self._target_path(article)
        target.parent.mkdir(parents=True, exist_ok=True)
        final_url: str | None = None
        try:
            async with safe_stream(
                self._client, "GET", candidate.url, resolve=resolve_and_validate
            ) as response:
                info = blocking.classify_block(response.status_code, dict(response.headers))
                if info.outcome is not FetchOutcome.SUCCESS:
                    await self._record_attempt(article, model_candidate, candidate, info)
                    return info.outcome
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
                    return FetchOutcome.TIMEOUT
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
            return FetchOutcome.BLOCKED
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
            return FetchOutcome.NETWORK_ERROR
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
            return FetchOutcome.INVALID_CONTENT

        result = validate_pdf(target.read_bytes())
        if not result.ok:
            target.unlink(missing_ok=True)
            await self._record_attempt(
                article,
                model_candidate,
                candidate,
                blocking.BlockInfo(
                    outcome=FetchOutcome.INVALID_CONTENT, block_reason_code=result.fail_reason
                ),
            )
            return FetchOutcome.INVALID_CONTENT

        await register_blob(self._session, sha256, size_bytes=size, fmt="pdf")
        self._session.add(
            ArticleFile(
                article_id=article.id,
                sha256=sha256,
                role=FileRole.MAIN.value,
                ordinal=0,
                source=candidate.source,
                source_url=candidate.url,
                final_url=final_url or candidate.url,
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
        article.pdf_url_used = candidate.url
        await self._record_attempt(
            article,
            model_candidate,
            candidate,
            blocking.BlockInfo(outcome=FetchOutcome.SUCCESS, http_status=200),
        )
        return FetchOutcome.SUCCESS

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
