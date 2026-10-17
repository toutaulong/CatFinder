# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""I6-API-01: contract inventory test - enumerates every public route/method and
fails when a documented contract is missing or drift is detected."""

from __future__ import annotations

import json
from pathlib import Path

from catfinder.api.openapi_ext import (
    inject_enum_registry,
    inject_security_and_errors,
    inject_ws_components,
)
from catfinder.app import create_app
from catfinder.core.event_broker import EventBroker
from catfinder.core.ipc import HandshakeInfo, generate_token
from catfinder.core.operations import Operations
from catfinder.core.runtime import RuntimeContext
from catfinder.db.models import utc_now
from catfinder.db.session import create_engine, create_sessionmaker

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _build_app() -> object:
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    session_factory = create_sessionmaker(engine)
    info = HandshakeInfo(port=49152, pid=0, token=generate_token(), started_at=utc_now())
    runtime = RuntimeContext(
        handshake=info,
        engine=engine,
        session_factory=session_factory,
        root=Path("."),
        config=None,
        operations=Operations(session_factory),
        broker=EventBroker(session_factory),
    )
    return create_app(runtime)


# Path -> methods (single-char, uppercase). This is the documented public surface.
EXPECTED_ROUTES = {
    "/articles": {"GET"},
    "/articles/{article_id}/attach": {"POST"},
    "/articles/{article_id}/retry": {"POST"},
    "/catalogue/import": {"POST"},
    "/catalogue/refresh": {"POST"},
    "/datasets": {"GET"},
    "/datasets/{name}/export": {"POST"},
    "/datasets/{name}/verify": {"POST"},
    "/diagnostics": {"GET"},
    "/diagnostics/text": {"GET"},
    "/exports/{name}": {"GET"},
    "/health": {"GET"},
    "/network/self-test": {"POST"},
    "/operations/{operation_id}": {"GET"},
    "/presets": {"GET", "POST"},
    "/presets/{preset_id}": {"PATCH", "DELETE"},
    "/review": {"GET"},
    "/review/match-file": {"POST"},
    "/review/{article_id}/resolve": {"POST"},
    "/review/{article_id}/skip": {"POST"},
    "/runs/{run_id}": {"GET"},
    "/runs/{run_id}/cancel": {"POST"},
    "/runs/{run_id}/pause": {"POST"},
    "/runs/{run_id}/resume": {"POST"},
    "/runs/{run_id}/snapshot": {"GET"},
    "/settings": {"GET", "PATCH"},
    "/sources/rate-limits": {"GET"},
    "/sources/status": {"GET"},
    "/tasks": {"GET", "POST"},
    "/tasks/{task_id}": {"GET", "PATCH"},
    "/tasks/{task_id}/runs": {"GET", "POST"},
}

EXPECTED_SCHEMAS = {
    "ArticleListResponse",
    "ArticleResponse",
    "ArticleUpdatedEvent",
    "AttachResponse",
    "CatalogueImportResponse",
    "DatasetListResponse",
    "DatasetResponse",
    "DatasetScope",
    "ErrorBody",
    "ErrorEvent",
    "ErrorResponse",
    "FileMatchResponse",
    "HealthResponse",
    "LogEntry",
    "LogLineEvent",
    "MatchCandidate",
    "NetworkTestResponse",
    "OperationResponse",
    "PageMeta",
    "PresetListResponse",
    "PresetResponse",
    "QueueChangedEvent",
    "RateLimitEntry",
    "RateLimitsResponse",
    "ReviewItem",
    "ReviewListResponse",
    "ReviewResponse",
    "RunCounters",
    "RunFinishedEvent",
    "RunListResponse",
    "RunProgressEvent",
    "RunResponse",
    "RunSnapshot",
    "SettingsResponse",
    "SourceStatusEvent",
    "SourceStatusResponse",
    "SourceTestResult",
    "SourcesStatusResponse",
    "TaskConfigSnapshot",
    "TaskListResponse",
    "TaskResponse",
    "WsAuthFrame",
    "WsAuthOkFrame",
    "WsEventFrame",
    "WsGapFrame",
    "WsServerFrame",
    "WsSubscribeFrame",
    "WsSubscribedFrame",
}


def _schema() -> dict[str, object]:
    schema = inject_ws_components(_build_app().openapi())
    schema = inject_security_and_errors(schema)
    return inject_enum_registry(schema)


def test_contract_inventory_no_drift() -> None:
    schema = _schema()
    paths = schema["paths"]
    actual = {
        path: {m.upper() for m in methods if m in {"get", "post", "put", "patch", "delete"}}
        for path, methods in paths.items()
    }
    assert actual == EXPECTED_ROUTES


def test_contract_inventory_schemas_present() -> None:
    schema = _schema()
    schemas = set(schema["components"]["schemas"])
    missing = EXPECTED_SCHEMAS - schemas
    assert not missing, f"missing schemas: {missing}"


def test_committed_openapi_is_current() -> None:
    """The committed openapi.json must match the live app (no uncommitted drift)."""
    committed = json.loads((_REPO_ROOT / "openapi.json").read_text(encoding="utf-8"))
    live = _schema()
    assert committed == live
