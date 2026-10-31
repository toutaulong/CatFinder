# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parallel Supporting-Information chain with limits (spec §8)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.db.models import Article, ArticleFile
from catfinder.enums import FileRole, SiStatus
from catfinder.retrieval.candidates import FetchCandidate, dedupe
from catfinder.retrieval.url_safety import (
    UnsafeUrlError,
    resolve_and_validate,
    safe_stream,
    validate_url,
)
from catfinder.retrieval.validate import ValidationResult, validate_docx, validate_pdf, validate_zip
from catfinder.si.priority import si_sort_key
from catfinder.storage.writer import (
    SI_MAX_BYTES,
    ByteCeilingError,
    incoming_path,
    next_si_ordinal,
    register_blob,
    write_bounded,
)

SI_TARGET_SUCCESSES = 3
SI_MAX_ATTEMPTS = 8
SI_MAX_STORED = 10


class SiStage(Protocol):
    async def collect(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]: ...


class SiChain:
    """Discover → order → fetch → validate → store the SI files for one article."""

    def __init__(
        self,
        session: AsyncSession,
        client: httpx.AsyncClient,
        *,
        output_root: Path,
        stages: list[SiStage],
    ) -> None:
        self._session = session
        self._client = client
        self._output_root = output_root
        self._stages = stages

    async def run(self, article: Article) -> None:
        collected: list[FetchCandidate] = []
        for stage in self._stages:
            collected.extend(await stage.collect(article, self._client))
        ordered = sorted(dedupe(collected), key=si_sort_key)

        existing = list(
            await self._session.scalars(
                select(ArticleFile).where(
                    ArticleFile.article_id == article.id,
                    ArticleFile.role == FileRole.SI.value,
                )
            )
        )
        ordinals = [row.ordinal for row in existing]
        hashes = {row.sha256 for row in existing}

        stored = 0
        attempts = 0
        remaining = False
        for candidate in ordered:
            if stored >= SI_MAX_STORED:
                remaining = True
                break
            if stored >= SI_TARGET_SUCCESSES:
                remaining = True
                break
            if not candidate.url:
                continue
            attempts += 1
            if attempts > SI_MAX_ATTEMPTS:
                remaining = True
                break
            sha256 = await self._fetch(article, candidate, ordinals, hashes)
            if sha256 is not None:
                stored += 1

        article.si_status = self._status(stored, remaining)
        await self._session.flush()

    @staticmethod
    def _status(stored: int, remaining: bool) -> str:
        if stored == 0:
            return SiStatus.NONE_FOUND.value
        if remaining:
            return SiStatus.PARTIAL.value
        return SiStatus.FOUND.value

    async def _fetch(
        self,
        article: Article,
        candidate: FetchCandidate,
        ordinals: list[int],
        hashes: set[str],
    ) -> str | None:
        url = candidate.url
        if url is None:
            return None
        try:
            validate_url(url)
            await resolve_and_validate(url)
        except UnsafeUrlError:
            return None
        folder = self._folder(article)
        ordinal = next_si_ordinal(ordinals)
        extension = self._extension(candidate)
        target = folder / f"si_{ordinal:02d}.{extension}"
        tmp = incoming_path(self._output_root / "downloads")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        try:
            async with safe_stream(
                self._client, "GET", url, resolve=resolve_and_validate
            ) as response:
                if response.status_code != 200:
                    return None
                sha256, size = await write_bounded(
                    response.aiter_bytes(), tmp, max_bytes=SI_MAX_BYTES
                )
        except UnsafeUrlError:
            tmp.unlink(missing_ok=True)
            return None
        except ByteCeilingError:
            tmp.unlink(missing_ok=True)
            return None

        if sha256 in hashes:
            tmp.unlink(missing_ok=True)
            return None

        result = self._validate(tmp.read_bytes(), candidate)
        if not result.ok:
            tmp.unlink(missing_ok=True)
            return None

        # Only materialise the article folder now that an SI file validated.
        folder.mkdir(parents=True, exist_ok=True)
        article.folder_name = folder.name
        article.folder_path = str(folder)
        tmp.replace(target)

        await register_blob(self._session, sha256, size_bytes=size, fmt=extension)
        ordinals.append(ordinal)
        hashes.add(sha256)
        self._session.add(
            ArticleFile(
                article_id=article.id,
                sha256=sha256,
                role=FileRole.SI.value,
                ordinal=ordinal,
                source=candidate.source,
                source_url=url,
                original_filename=f"si_{ordinal:02d}.{extension}",
                format=extension,
                size_bytes=size,
                status="downloaded",
                validation_result="valid",
                adapter_id=candidate.adapter_id,
                route_id=candidate.route_id,
                license_raw=candidate.license_raw,
            )
        )
        return sha256

    @staticmethod
    def _validate(data: bytes, candidate: FetchCandidate) -> ValidationResult:
        hint = (candidate.format_hint or "").lower()
        if hint == "zip":
            return validate_zip(data)
        if hint == "docx":
            return validate_docx(data)
        if hint == "pdf":
            return validate_pdf(data, min_bytes=0)
        return ValidationResult(True)

    @staticmethod
    def _extension(candidate: FetchCandidate) -> str:
        return (candidate.format_hint or "bin").lower()

    def _folder(self, article: Article) -> Path:
        folder_name = article.folder_name or (
            article.doi.replace("/", "_") if article.doi else f"article-{article.id}"
        )
        return self._output_root / "downloads" / folder_name
