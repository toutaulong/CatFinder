# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Streamed, fully-redacted diagnostics ZIP route."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse

from catfinder.api.dependencies import get_runtime, require_auth
from catfinder.services import diagnostics as diagnostics_service

router = APIRouter(prefix="/diagnostics", dependencies=[Depends(require_auth)])


@router.get("", operation_id="getDiagnostics")
async def diagnostics(request: Request, task_id: int | None = Query(None)) -> StreamingResponse:
    runtime = get_runtime(request)
    config = runtime.config.model_dump(mode="json") if runtime.config is not None else None

    async def _stream() -> AsyncIterator[bytes]:
        async with runtime.session_factory() as session:
            async for chunk in diagnostics_service.stream_diagnostics(
                runtime.root, session, config=config
            ):
                yield chunk

    return StreamingResponse(
        _stream(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="diagnostics.zip"'},
    )


@router.get("/text", operation_id="getDiagnosticsText")
async def diagnostics_text(request: Request) -> PlainTextResponse:
    """Return a human-readable, fully-redacted diagnostic log as plain text."""
    runtime = get_runtime(request)
    config = runtime.config.model_dump(mode="json") if runtime.config is not None else None
    async with runtime.session_factory() as session:
        text = await diagnostics_service.build_text_summary(runtime.root, session, config=config)
    return PlainTextResponse(text)
