# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Generate OpenAPI 3.1 JSON from the running app and enforce a zero-diff drift gate."""

from __future__ import annotations

import json
import sys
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

_OUTPUT = Path(__file__).resolve().parent.parent / "openapi.json"


def build_app():
    """Build a fully-wired app against an in-memory engine (no server/lifespan)."""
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


def assert_invariants(schema: dict[str, object]) -> None:
    """Enforce the mechanically checkable CatFinder OpenAPI invariants (spec §30)."""
    http_methods = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}
    auto_generated_suffixes = ("_get", "_post", "_put", "_patch", "_delete")
    operation_ids: set[str] = set()
    for path, item in (schema.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method, operation in item.items():
            if method not in http_methods or not isinstance(operation, dict):
                continue
            operation_id = operation.get("operationId")
            if not operation_id:
                raise AssertionError(f"{method.upper()} {path} is missing an operationId")
            if operation_id in operation_ids:
                raise AssertionError(f"duplicate operationId {operation_id}")
            # Explicit IDs are stable camelCase; FastAPI auto-generates
            # "{handler}_{path}_{method}" names carrying these markers.
            if "__" in operation_id or operation_id.endswith(auto_generated_suffixes):
                raise AssertionError(
                    f"auto-generated operationId {operation_id!r} at {method.upper()} {path}"
                )
            if not operation.get("security"):
                raise AssertionError(f"{method.upper()} {path} is missing bearer security")
            operation_ids.add(operation_id)
    assert operation_ids, "no operations found"

    components = schema.get("components") or {}
    schemas = components.get("schemas") or {}
    for required in ("WsEventFrame", "WsServerFrame", "WsAuthFrame", "WsSubscribeFrame"):
        assert required in schemas, f"missing required component schema {required}"
    for required in ("ErrorBody", "ErrorResponse"):
        assert required in schemas, f"missing required component schema {required}"
    assert "bearerAuth" in (
        components.get("securitySchemes") or {}
    ), "missing bearerAuth security scheme"
    for enum_name in ("RunState", "Stage", "StorageMode", "FailReason"):
        assert enum_name in schemas, f"missing enum registry component {enum_name}"


def _schema() -> dict[str, object]:
    app = build_app()
    schema = app.openapi()
    # WebSocket control/event frames are not expressible as FastAPI routes; add
    # them as explicit components so the generated TypeScript is a strict,
    # discriminated representation of both REST and WebSocket surfaces.
    schema = inject_ws_components(schema)
    schema = inject_security_and_errors(schema)
    schema = inject_enum_registry(schema)
    assert_invariants(schema)
    _validate(schema)
    return schema


def _validate(schema: dict[str, object]) -> None:
    from openapi_spec_validator import validate

    validate(schema)


def _write() -> int:
    _OUTPUT.write_text(json.dumps(_schema(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


def _check() -> int:
    generated = json.dumps(_schema(), indent=2, sort_keys=True) + "\n"
    if not _OUTPUT.exists():
        print("drift detected: openapi.json is missing", file=sys.stderr)
        return 1
    existing = _OUTPUT.read_text(encoding="utf-8")
    if generated != existing:
        print("drift detected: openapi.json differs from the running app", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str]) -> int:
    if "--check" in argv:
        return _check()
    return _write()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
