# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""FastAPI application factory with the runtime/security boundary (spec §13)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from catfinder import logging as catlogger
from catfinder.api.contracts import HealthResponse
from catfinder.api.dependencies import require_auth
from catfinder.api.errors import register_exception_handlers
from catfinder.core.ipc import delete_port_json_if_owned, publish_port_json
from catfinder.core.runtime import RuntimeContext
from catfinder.db.ddl import migrate

logger = catlogger.get_logger(__name__)

VERSION = "0.1.10"


def create_app(runtime: RuntimeContext) -> FastAPI:
    """Build the app: runtime state, fixed-origin CORS, error handlers, and auth'd /health."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await migrate(runtime.engine)
        if runtime.operations is not None:
            await runtime.operations.reconcile()
        # A backend restart while a task ran leaves task_runs stuck active;
        # reconcile them to a resumable crashed state before serving traffic.
        from catfinder.core.runs import RunManager

        await RunManager(runtime.session_factory).reconcile_runs()
        publish_port_json(runtime.handshake)  # readiness: after migrations
        try:
            yield
        finally:
            await runtime.engine.dispose()
            # Remove the handshake on shutdown (runs during uvicorn's graceful
            # shutdown, before any signal is re-raised to terminate the process).
            delete_port_json_if_owned(runtime.handshake)

    app = FastAPI(title="CatFinder", version=VERSION, lifespan=lifespan)
    app.state.runtime = runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[runtime.allowed_origin],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
        expose_headers=["Content-Disposition", "Location", "Retry-After"],
        max_age=600,
    )

    register_exception_handlers(app)

    @app.get(
        "/health",
        response_model=HealthResponse,
        dependencies=[Depends(require_auth)],
        operation_id="getHealth",
    )
    async def health(response: Response) -> HealthResponse:
        response.headers["Cache-Control"] = "no-store"
        return HealthResponse(
            status="ok",
            api_version="1",
            started_at=runtime.handshake.started_at,
        )

    _install_routes(app)
    return app


def _install_routes(app: FastAPI) -> None:
    """Attach the REST routers (Phase 2) and the WebSocket endpoint (Phase 3)."""
    from catfinder.api import (
        routes_articles,
        routes_catalogue,
        routes_datasets,
        routes_diagnostics,
        routes_exports,
        routes_operations,
        routes_presets,
        routes_review,
        routes_runs,
        routes_settings,
        routes_tasks,
        ws,
    )

    app.include_router(routes_settings.router)
    app.include_router(routes_tasks.router)
    app.include_router(routes_runs.router)
    app.include_router(routes_articles.router)
    app.include_router(routes_review.router)
    app.include_router(routes_presets.router)
    app.include_router(routes_datasets.router)
    app.include_router(routes_operations.router)
    app.include_router(routes_catalogue.router)
    app.include_router(routes_diagnostics.router)
    app.include_router(routes_exports.router)
    app.include_router(ws.router)
