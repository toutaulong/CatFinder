# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Stage-0 preflight and the pipeline stage machine (spec §12, §19)."""

from __future__ import annotations

import asyncio
import shutil
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catfinder import logging as catlogger
from catfinder.config import PLACEHOLDER_CONTACT_EMAIL, Config, validate_email
from catfinder.core.event_broker import EventBroker
from catfinder.core.limits import DISK_FLOOR_BYTES, candidate_pool_cap
from catfinder.core.ratelimit import CircuitBreaker, RateLimiter
from catfinder.core.runs import RunManager, RunState
from catfinder.core.scoring import SCORING_VERSION, ScoringWeights, score_article
from catfinder.core.stages import STAGE_ORDER, Stage
from catfinder.db.ddl import migrate
from catfinder.db.models import Article, MatchLog, SearchProgress, TaskRun, utc_now
from catfinder.db.session import create_engine
from catfinder.discovery.core import CoreSource
from catfinder.discovery.crossref import CrossrefSource
from catfinder.discovery.dedup import SOURCE_PRECEDENCE, MergedArticle, merge
from catfinder.discovery.doaj import DoajSource
from catfinder.discovery.europepmc import EuropePmcSource
from catfinder.discovery.openalex import OpenAlexSource
from catfinder.discovery.queries import (
    DiscoverySource,
    KeywordGroup,
    SourceRecord,
    keyword_group_hash,
)
from catfinder.discovery.watermark import (
    can_advance_watermark,
    load_progress,
    save_progress,
    should_stop,
)
from catfinder.enums import DownloadStatus, ReviewStatus
from catfinder.errors import CatfinderError
from catfinder.retrieval.ladder import MainSource

logger = catlogger.get_logger(__name__)

# Per-article retrieval budget: one stalled download/DNS must not wedge the
# whole run or hold the SQLite write transaction open indefinitely.
_ARTICLE_RETRIEVAL_TIMEOUT_S = 180.0


class PreflightResult(BaseModel):
    """Stage-0 outcome: blockers stop the run, warnings do not."""

    blockers: list[str]
    warnings: list[str]

    def ok(self) -> bool:
        return not self.blockers


def _age_years_from_year(year: int | None) -> float | None:
    if year is None:
        return None
    return float(max(0, datetime.now().year - year))


def build_retrieval_source(name: str, cfg: Config) -> MainSource | None:
    """Return the retrieval source for ``name``, or ``None`` when unsupported.

    Every source ID in ``DEFAULT_RETRIEVAL_ORDER`` must return a source here;
    any other ID yields ``None`` so the caller can reject it explicitly.
    """
    from catfinder.adapters.publishers.elsevier import ElsevierSource
    from catfinder.adapters.publishers.mdpi import MdpiSource
    from catfinder.adapters.publishers.springer_oa import SpringerOaSource
    from catfinder.retrieval.core_dl import CoreSource as CoreRetrieval
    from catfinder.retrieval.crossref_link import CrossrefLinkSource
    from catfinder.retrieval.europepmc_fulltext import EuropePmcSource as EuropePmcRetrieval
    from catfinder.retrieval.openaire import OpenaireSource
    from catfinder.retrieval.pmc import PmcSource
    from catfinder.retrieval.preprints import PreprintsSource
    from catfinder.retrieval.publisher_http import PublisherHttpSource
    from catfinder.retrieval.unpaywall import UnpaywallSource

    if name == "unpaywall":
        return UnpaywallSource(str(cfg.user.contact_email))
    if name == "crossref":
        return CrossrefLinkSource()
    if name == "core":
        key = cfg.user.core_api_key.get_secret_value() if cfg.user.core_api_key else None
        return CoreRetrieval(key)
    if name == "europepmc":
        return EuropePmcRetrieval()
    if name == "springer_oa":
        key = (
            cfg.user.springer_nature_api_key.get_secret_value()
            if cfg.user.springer_nature_api_key
            else None
        )
        return SpringerOaSource(key)
    if name == "elsevier":
        key = cfg.user.elsevier_api_key.get_secret_value() if cfg.user.elsevier_api_key else None
        return ElsevierSource(key)
    if name == "mdpi":
        return MdpiSource()
    if name == "openaire":
        return OpenaireSource()
    if name == "pmc":
        return PmcSource(str(cfg.user.contact_email))
    if name == "preprints":
        return PreprintsSource()
    if name == "publisher_http":
        return PublisherHttpSource()
    return None


async def preflight(cfg: Config, db_url: str | None = None) -> PreflightResult:
    """Run the idempotent stage-0 checks (spec §12)."""
    blockers: list[str] = []
    warnings: list[str] = []

    engine = create_engine(db_url)
    try:
        await migrate(engine)
    except Exception as exc:  # noqa: BLE001
        blockers.append(f"migrations failed: {exc}")
    finally:
        await engine.dispose()

    email_check = validate_email(str(cfg.user.contact_email))
    if str(cfg.user.contact_email) == PLACEHOLDER_CONTACT_EMAIL:
        blockers.append("contact_email is not configured - complete first-run setup")
    elif not email_check.syntax_ok:
        blockers.append("contact_email has invalid syntax")
    elif email_check.disposable:
        blockers.append("contact_email uses a disposable domain")
    elif email_check.mx_verified is False:
        warnings.append("contact_email MX could not be verified - continuing")

    output_root = cfg.user.output_root or Path.home() / "CatFinder"
    try:
        output_root.mkdir(parents=True, exist_ok=True)
        probe = output_root / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        blockers.append(f"output root not writable: {output_root}: {exc}")

    try:
        usage = shutil.disk_usage(output_root)
        if usage.free < DISK_FLOOR_BYTES:
            blockers.append(f"disk floor: {usage.free} bytes free < {DISK_FLOOR_BYTES}")
    except OSError:
        warnings.append("disk usage could not be determined")

    if cfg.user.core_api_key is None:
        warnings.append("CORE_API_KEY not set - CORE source disabled")

    warnings.append("per-source reachability not checked (Iteration 3/4)")

    try:
        datetime.fromisoformat(utc_now().replace("Z", "+00:00"))
    except ValueError:
        blockers.append("system clock produces an invalid timestamp")

    return PreflightResult(blockers=blockers, warnings=warnings)


class RunCancelled(Exception):
    """Raised at a checkpoint when the run has been cancelled."""


class Pipeline:
    """Run a task through the five stages."""

    def __init__(
        self,
        task_id: int,
        cfg: Config,
        session_factory: async_sessionmaker[AsyncSession],
        runs: RunManager,
        db_url: str | None = None,
        broker: EventBroker | None = None,
        target_article_ids: list[int] | None = None,
    ) -> None:
        self._task_id = task_id
        self._cfg = cfg
        self._session_factory = session_factory
        self._runs = runs
        self._db_url = db_url
        self._broker = broker
        self._target_article_ids = target_article_ids
        self.stages_run: list[Stage] = []

    async def _emit(self, run_id: int, kind: str, payload: dict[str, object] | None = None) -> None:
        if self._broker is not None:
            await self._broker.publish(run_id, kind, payload)

    async def _emit_progress(self, run_id: int, stage: str) -> None:
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            counters = {
                "discovered": run.discovered_count if run else 0,
                "scored": run.scored_count if run else 0,
                "downloaded": run.downloaded_count if run else 0,
                "failed": run.failed_count if run else 0,
            }
            state = run.status if run else "running"
        await self._emit(
            run_id,
            "run_progress",
            {"stage": stage, "state": state, "storage": self._cfg.task.storage_mode, **counters},
        )

    async def _emit_terminal(self, run_id: int, state: str) -> None:
        """Emit the terminal run_finished event for *every* terminal state."""
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            counters = {
                "discovered": run.discovered_count if run else 0,
                "scored": run.scored_count if run else 0,
                "downloaded": run.downloaded_count if run else 0,
                "failed": run.failed_count if run else 0,
            }
        await self._emit(
            run_id,
            "run_finished",
            {"state": state, "resumable": state in ("cancelled", "crashed"), **counters},
        )

    async def run(self) -> int:
        """Run all stages; returns the run id."""
        run_id = await self._runs.start(self._task_id)
        await self._emit(run_id, "run_progress", {"stage": "started"})
        await self.run_stages(run_id)
        return run_id

    async def resume(self, run_id: int) -> int:
        """Resume a paused/cancelled/crashed run as the same run id."""
        await self._runs.resume(run_id)
        await self._emit_progress(run_id, "resumed")
        await self.run_stages(run_id)
        return run_id

    async def run_stages(self, run_id: int) -> None:
        """Execute all stages for an already-started run, observing cancel/pause."""
        self.stages_run.append(Stage.PREFLIGHT)
        try:
            result = await preflight(self._cfg, self._db_url)
        except Exception as exc:  # noqa: BLE001
            await self._runs.crash(run_id, str(exc)[:255])
            await self._emit_terminal(run_id, "crashed")
            return
        if result.blockers:
            reason = "; ".join(result.blockers)
            await self._runs.crash(run_id, reason)
            await self._emit(
                run_id,
                "error",
                {"code": "preflight_failed", "message": reason, "scope": "run", "fatal": True},
            )
            await self._emit_terminal(run_id, "crashed")
            return

        try:
            for stage in STAGE_ORDER[1:]:
                if stage is Stage.DISCOVERY and self._target_article_ids is not None:
                    await self._emit(
                        run_id,
                        "log_line",
                        {"level": "info", "message": "discovery skipped (targeted retry)"},
                    )
                    continue
                await self._checkpoint(run_id)
                self.stages_run.append(stage)
                await self._emit_progress(run_id, stage.value)
                await self._run_stage(stage, run_id)
                await self._emit(
                    run_id, "log_line", {"level": "info", "message": f"{stage.value} complete"}
                )
        except RunCancelled:
            await self._emit_terminal(run_id, "cancelled")
            raise
        except Exception as exc:  # noqa: BLE001
            await self._runs.crash(run_id, str(exc)[:255])
            await self._emit_terminal(run_id, "crashed")
            return

        await self._runs.finish(run_id)
        await self._emit_terminal(run_id, "finished")

    async def _checkpoint(self, run_id: int) -> None:
        """Wait out a pause and stop on cancel at a safe point between stages."""
        while True:
            async with self._session_factory() as session:
                run = await session.get(TaskRun, run_id)
                if run is None:
                    return
                status = RunState(run.status)
            if status is RunState.CANCELLED:
                raise RunCancelled(run_id)
            if status is RunState.PAUSED:
                await asyncio.sleep(0.1)
                continue
            return

    async def _raise_if_cancelled(self, run_id: int) -> None:
        """Raise RunCancelled promptly when the run has been cancelled.

        Unlike _checkpoint this does not wait out a pause; it is called inside
        the discovery pagination loop so a cancel is honoured without waiting
        for the whole (potentially long) stage to finish.
        """
        async with self._session_factory() as session:
            run = await session.get(TaskRun, run_id)
            if run is not None and RunState(run.status) is RunState.CANCELLED:
                raise RunCancelled(run_id)

    async def _run_stage(self, stage: Stage, run_id: int) -> None:
        if stage is Stage.DISCOVERY:
            await self._discovery(run_id)
        elif stage is Stage.SCORING:
            await self._scoring(run_id)
        elif stage is Stage.RETRIEVAL:
            await self._retrieval(run_id)
        elif stage is Stage.FINALISE:
            await self._finalise(run_id)

    def _keyword_groups(self) -> list[KeywordGroup]:
        groups: list[KeywordGroup] = []
        for raw in self._cfg.task.keyword_groups:
            try:
                groups.append(KeywordGroup.model_validate(raw))
            except Exception as exc:  # noqa: BLE001
                logger.warning("discovery: skipping invalid keyword group: %s", exc)
        return groups

    def _build_adapter(
        self, source: str, client: httpx.AsyncClient, limiter: RateLimiter
    ) -> DiscoverySource | None:
        if source == "openalex":
            key = (
                self._cfg.user.openalex_api_key.get_secret_value()
                if self._cfg.user.openalex_api_key
                else None
            )
            return OpenAlexSource(client, limiter, key)
        if source == "crossref":
            return CrossrefSource(client, limiter, str(self._cfg.user.contact_email))
        if source == "core":
            key = (
                self._cfg.user.core_api_key.get_secret_value()
                if self._cfg.user.core_api_key
                else None
            )
            return CoreSource(client, limiter, key)
        if source == "doaj":
            return DoajSource(client, limiter)
        if source == "europepmc":
            return EuropePmcSource(client, limiter)
        return None

    async def _discovery(self, run_id: int) -> None:
        groups = self._keyword_groups()
        if not groups:
            logger.info("discovery: no keyword groups configured; skipping")
            return

        async with self._session_factory() as session:
            known_dois = {
                doi
                for doi in (
                    await session.execute(
                        select(Article.doi).where(Article.task_id == self._task_id)
                    )
                )
                .scalars()
                .all()
                if doi is not None
            }

        records: list[SourceRecord] = []
        recovery_logs: list[dict[str, object]] = []
        async with httpx.AsyncClient(timeout=30.0) as client:
            limiter = RateLimiter(global_delay_ms=self._cfg.task.delay_ms)
            for source in self._cfg.task.discovery_source_order:
                if limiter.is_open(source):
                    await self._emit(
                        run_id,
                        "source_status",
                        {"source_id": source, "state": "blocked", "reason": "circuit breaker open"},
                    )
                    continue
                adapter = self._build_adapter(source, client, limiter)
                if adapter is None:
                    await self._emit(
                        run_id,
                        "source_status",
                        {"source_id": source, "state": "disabled", "reason": "unknown source"},
                    )
                    continue
                for group in groups:
                    records.extend(
                        await self._discover_group(source, adapter, group, run_id, known_dois)
                    )
                await self._emit(
                    run_id, "source_status", {"source_id": source, "state": "reachable"}
                )
            recovery_logs = await self._recover_dois(client, limiter, records)

        merged = merge(records, SOURCE_PRECEDENCE)
        await self._persist_articles(run_id, merged, recovery_logs, known_dois)
        await self._emit(
            run_id, "log_line", {"level": "info", "message": f"discovery: {len(merged)} articles"}
        )

    async def _discover_group(
        self,
        source: str,
        adapter: DiscoverySource,
        group: KeywordGroup,
        run_id: int,
        known_dois: set[str],
    ) -> list[SourceRecord]:
        group_hash = keyword_group_hash(group)
        async with self._session_factory() as session:
            progress = await load_progress(session, self._task_id, source, group_hash)

        known_streak = progress.counter if progress else 0
        watermark = progress.watermark if progress else None
        # The lookback stop applies only past the boundary of a *previous* scan
        # (resume). A fresh scan has no prior watermark and must not be truncated.
        prior_watermark = watermark
        newest_seen = progress.newest_seen if progress else None
        oldest_seen = progress.oldest_seen if progress else None
        stop_reason: str | None = None
        records: list[SourceRecord] = []

        try:
            async for record in adapter.search(group):
                await self._raise_if_cancelled(run_id)
                if record.doi and record.doi in known_dois:
                    known_streak += 1
                else:
                    known_streak = 0
                records.append(record)
                precision = record.date_precision or "year"
                if record.publication_date:
                    if newest_seen is None or record.publication_date > newest_seen:
                        newest_seen = record.publication_date
                    if oldest_seen is None or record.publication_date < oldest_seen:
                        oldest_seen = record.publication_date
                    if can_advance_watermark(record.publication_date, precision):
                        if watermark is None or record.publication_date > watermark:
                            watermark = record.publication_date
                stop, reason = should_stop(
                    known_streak, prior_watermark, record.publication_date, precision
                )
                if stop:
                    stop_reason = reason
                    break
        except CatfinderError as exc:
            logger.warning("discovery: %s %s failed: %s", source, group_hash, exc.message)
            stop_reason = exc.code or "source_error"
        except httpx.HTTPError as exc:
            logger.warning("discovery: %s %s network error: %s", source, group_hash, exc)
            stop_reason = "network_error"

        async with self._session_factory() as session:
            await save_progress(
                session,
                SearchProgress(
                    task_id=self._task_id,
                    source=source,
                    keyword_group_hash=group_hash,
                    newest_seen=newest_seen,
                    oldest_seen=oldest_seen,
                    watermark=watermark,
                    counter=known_streak,
                    stop_reason=stop_reason,
                ),
            )
        return records

    async def _recover_dois(
        self,
        client: httpx.AsyncClient,
        limiter: RateLimiter,
        records: list[SourceRecord],
    ) -> list[dict[str, object]]:
        crossref = CrossrefSource(client, limiter, str(self._cfg.user.contact_email))
        logs: list[dict[str, object]] = []
        for record in records:
            if record.doi is not None:
                continue
            if not record.title or not record.first_author_surname:
                continue
            try:
                recovered, decision = await crossref.recover_doi(
                    record.title, record.first_author_surname, record.year
                )
            except (CatfinderError, httpx.HTTPError) as exc:
                logger.warning("discovery: DOI recovery failed: %s", exc)
                continue
            if recovered is not None:
                record.doi = recovered
                record.doi_source = "crossref_recovery"
                logs.append(
                    {
                        "doi": recovered,
                        "field": "title",
                        "source_value": record.title,
                        "matched_value": decision.get("candidate_title"),
                        "similarity": decision.get("sim"),
                    }
                )
        return logs

    async def _persist_articles(
        self,
        run_id: int,
        merged: list[MergedArticle],
        recovery_logs: list[dict[str, object]],
        known_dois: set[str],
    ) -> None:
        async with self._session_factory() as session:
            existing = (
                await session.scalar(
                    select(func.count(Article.id)).where(Article.task_id == self._task_id)
                )
            ) or 0
            limit = self._cfg.task.limit_count
            persist_cap = candidate_pool_cap(limit)
            doi_to_article: dict[str, Article] = {}
            for article in merged:
                if article.doi in known_dois:
                    continue
                if existing + len(doi_to_article) >= persist_cap:
                    break
                row = self._to_article(article)
                session.add(row)
                doi_to_article[article.doi] = row
            await session.flush()
            for log in recovery_logs:
                doi = log.get("doi")
                if not isinstance(doi, str) or doi not in doi_to_article:
                    continue
                source_value = log.get("source_value")
                matched_value = log.get("matched_value")
                similarity = log.get("similarity")
                session.add(
                    MatchLog(
                        article_id=doi_to_article[doi].id,
                        field=str(log.get("field", "title")),
                        source_value=(str(source_value) if isinstance(source_value, str) else None),
                        matched_value=(
                            str(matched_value) if isinstance(matched_value, str) else None
                        ),
                        similarity=(
                            float(similarity) if isinstance(similarity, (int, float)) else None
                        ),
                    )
                )
            await session.commit()
            for row in doi_to_article.values():
                from catfinder.api.serializers import article_to_response

                await self._emit(
                    run_id,
                    "article_updated",
                    {
                        "change": "discovered",
                        "article": article_to_response(row).model_dump(mode="json"),
                    },
                )
        for _ in range(len(doi_to_article)):
            await self._runs.increment(run_id, "discovered")

    def _to_article(self, article: MergedArticle) -> Article:
        return Article(
            task_id=self._task_id,
            doi=article.doi,
            doi_display=article.doi_display,
            doi_source=article.doi_source,
            title=article.title,
            abstract=article.abstract,
            journal=article.journal,
            journal_issn=article.issn,
            publisher=article.publisher,
            license=article.license,
            language=article.language,
            type=article.type,
            year=article.year,
            publication_date=article.publication_date,
            date_precision=article.date_precision,
            authors=[{"name": name} for name in article.authors] if article.authors else None,
            citation_count=article.citation_count,
            citation_count_as_of=utc_now(),
            oa_status=article.oa_status.value if article.oa_status else None,
            is_oa=article.is_oa,
            version_type=article.version_type.value if article.version_type else None,
            is_retracted=article.is_retracted,
            source_found=article.provenance.get("title") or article.provenance.get("doi_source"),
            landing_page_url=article.landing_page_url,
            pdf_url_used=article.pdf_url_used,
            discovered_at=utc_now(),
        )

    async def _retrieval(self, run_id: int) -> None:
        """Run the per-article retrieval ladder for pending/failed articles (spec §8)."""
        from catfinder.retrieval.ladder import Ladder
        from catfinder.retrieval.pinned_transport import pinned_client
        from catfinder.retrieval.url_safety import resolve_and_validate_host
        from catfinder.si.chain import SiChain, SiStage
        from catfinder.si.crossref_link import CrossrefLinkStage
        from catfinder.si.html_landing import HtmlLandingStage
        from catfinder.si.repositories import RepositoriesStage
        from catfinder.si.si_doi import SiDoiStage

        order = self._cfg.task.retrieval_source_order or []
        output_root = self._cfg.user.output_root or (Path.home() / "CatFinder")

        sources: list[MainSource] = []
        for name in order:
            source = build_retrieval_source(name, self._cfg)
            if source is None:
                await self._emit(
                    run_id,
                    "source_status",
                    {"source_id": name, "state": "disabled", "reason": "unsupported source"},
                )
            else:
                sources.append(source)
        si_stages: list[SiStage] = [
            CrossrefLinkStage(),
            HtmlLandingStage(),
            RepositoriesStage(),
            SiDoiStage(),
        ]

        async with self._session_factory() as session:
            rows = list(
                await session.execute(
                    select(Article.id, Article.doi)
                    .where(
                        Article.task_id == self._task_id,
                        Article.download_status.in_(
                            [DownloadStatus.PENDING.value, DownloadStatus.FAILED.value]
                        ),
                    )
                    .order_by(
                        Article.year.desc(),
                        Article.publication_date.desc(),
                        Article.id.asc(),
                    )
                )
            )
        article_ids = [row[0] for row in rows]
        doi_by_id = {row[0]: row[1] for row in rows}

        if not article_ids:
            await self._emit(
                run_id, "log_line", {"level": "info", "message": "retrieval: no pending articles"}
            )
            return

        if not sources:
            await self._emit(
                run_id, "log_line", {"level": "info", "message": "retrieval: no sources configured"}
            )
            return

        total = len(article_ids)
        limit = self._cfg.task.limit_count
        breaker = CircuitBreaker(failure_threshold=10)
        downloaded_this_run = 0
        # Honest descriptive User-Agent (spec §4): repositories and publishers
        # frequently serve JS/HTML or 403 to an anonymous/default client.
        user_agent = f"CatFinder/0.1.15 (mailto:{self._cfg.user.contact_email})"
        async with pinned_client(
            resolve_and_validate_host, timeout=30.0, headers={"User-Agent": user_agent}
        ) as client:
            for index, article_id in enumerate(article_ids, start=1):
                if limit is not None and downloaded_this_run >= limit:
                    break
                # Cancel/pause between articles so a long per-article run stays
                # responsive to the desktop close/cancel controls.
                await self._checkpoint(run_id)
                await self._emit(
                    run_id,
                    "log_line",
                    {
                        "level": "info",
                        "message": (
                            f"retrieval: article {index}/{total} "
                            f"(id {article_id}, doi {doi_by_id.get(article_id)})"
                        ),
                    },
                )
                # Reload the article inside its owning session so Ladder/SiChain
                # mutate a session-attached row and every change persists.
                # Commit per article so a stalled download never holds the
                # SQLite write transaction (which blocks the event broker) open
                # across the whole stage.
                status: str | None = None
                async with self._session_factory() as session:
                    article = await session.get(Article, article_id)
                    if article is None:
                        continue
                    active_sources = [s for s in sources if not breaker.is_open(s.source)]
                    ladder = Ladder(
                        session,
                        client,
                        output_root=output_root,
                        sources=active_sources,
                        breaker=breaker,
                    )
                    try:
                        async with asyncio.timeout(_ARTICLE_RETRIEVAL_TIMEOUT_S):
                            breakdown = await ladder.retrieve(article)
                    except TimeoutError:
                        logger.warning("retrieval timed out for article %s", article_id)
                        await session.rollback()
                        continue
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("retrieval failed for article %s: %s", article_id, exc)
                        await session.rollback()
                        continue
                    status = article.download_status
                    fail_reason = article.fail_reason
                    await session.commit()
                    await self._emit(
                        run_id,
                        "log_line",
                        {
                            "level": "info",
                            "message": (
                                f"retrieval: article {article_id} (doi {article.doi}) -> {status}"
                                f"{f' ({fail_reason})' if fail_reason else ''}"
                                f" [{breakdown}]"
                            ),
                        },
                    )

                    # SI retrieval is best-effort and must never undo the main
                    # download committed above.
                    try:
                        async with asyncio.timeout(_ARTICLE_RETRIEVAL_TIMEOUT_S):
                            await SiChain(
                                session, client, output_root=output_root, stages=si_stages
                            ).run(article)
                        await session.commit()
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("SI retrieval failed for article %s: %s", article_id, exc)
                        await session.rollback()
                if status == DownloadStatus.DOWNLOADED.value:
                    downloaded_this_run += 1
                    await self._runs.increment(run_id, "downloaded")
                elif status == DownloadStatus.FAILED.value:
                    await self._runs.increment(run_id, "failed")
                elif status == DownloadStatus.BLOCKED.value:
                    await self._runs.increment(run_id, "blocked")

        async with self._session_factory() as session:
            downloaded = (
                await session.scalar(
                    select(func.count(Article.id)).where(
                        Article.task_id == self._task_id,
                        Article.download_status == DownloadStatus.DOWNLOADED.value,
                    )
                )
            ) or 0
            failed = (
                await session.scalar(
                    select(func.count(Article.id)).where(
                        Article.task_id == self._task_id,
                        Article.download_status == DownloadStatus.FAILED.value,
                    )
                )
            ) or 0
            blocked = (
                await session.scalar(
                    select(func.count(Article.id)).where(
                        Article.task_id == self._task_id,
                        Article.download_status == DownloadStatus.BLOCKED.value,
                    )
                )
            ) or 0

        await self._emit(
            run_id,
            "log_line",
            {
                "level": "info",
                "message": (
                    f"retrieval: {downloaded} downloaded, {failed} failed, " f"{blocked} blocked"
                ),
            },
        )

    async def _finalise(self, run_id: int) -> None:
        async with self._session_factory() as session:
            count = (
                await session.scalar(
                    select(func.count(Article.id)).where(
                        Article.task_id == self._task_id,
                        Article.review_status == ReviewStatus.NEEDS_MANUAL.value,
                    )
                )
            ) or 0
            if self._cfg.task.dataset_export:
                await self._export_dataset(run_id, session)
        await self._emit(run_id, "queue_changed", {"remaining_count": int(count), "delta": 0})

    async def _export_dataset(self, run_id: int, session: AsyncSession) -> None:
        """Invoke the configured automatic dataset export (scope + mode from config)."""
        from catfinder.services.export import export_task

        root = self._cfg.user.output_root or (Path.home() / "CatFinder")
        try:
            state = await export_task(self._task_id, session=session, root=root)
        except Exception as exc:  # noqa: BLE001
            logger.warning("automatic dataset export failed: %s", exc)
            await session.rollback()
            return
        await session.commit()
        await self._emit(
            run_id,
            "log_line",
            {"level": "info", "message": f"dataset exported: {state.counts}"},
        )

    async def _scoring(self, run_id: int) -> None:
        task = self._cfg.task
        # Apply the task's configured weights (None = "ignore this factor"). When
        # every factor is ignored the spec §6 default weights are used instead.
        weights = None
        if any(w is not None for w in (task.weight_age, task.weight_metric, task.weight_citations)):
            weights = ScoringWeights(
                age=task.weight_age,
                citations=task.weight_citations,
                metric=task.weight_metric,
            )
        query = select(Article).where(Article.task_id == self._task_id)
        if self._target_article_ids is not None:
            query = query.where(Article.id.in_(self._target_article_ids))
        else:
            query = query.where(Article.score.is_(None))
        async with self._session_factory() as session:
            rows = list(await session.scalars(query))
            for article in rows:
                result = score_article(
                    age_years=_age_years_from_year(article.year),
                    citation_count=article.citation_count,
                    metric_value=article.impact_metric_value,
                    metric_type=article.impact_metric_type or "openalex_2yr_mean_citedness",
                    weights=weights,
                )
                article.score = result.score
                article.age_factor = result.age_factor
                article.t_age = result.t_age
                article.t_metric = result.t_metric
                article.t_cite = result.t_cite
                article.data_missing = result.data_missing
                article.scoring_version = SCORING_VERSION
                article.updated_at = utc_now()
            await session.commit()
        for _ in rows:
            await self._runs.increment(run_id, "scored")
