# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""OpenAPI post-processing: inject WebSocket frames as discriminated components.

WebSocket control/event frames are not expressible as FastAPI routes, so they are
added here as explicit components (single source of truth shared by the OpenAPI
generator and the contract-inventory test).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, TypeAdapter

from catfinder.api.contracts import (
    ArticleUpdatedEvent,
    ArticleUpdatedPayload,
    ErrorBody,
    ErrorDetail,
    ErrorEvent,
    ErrorPayload,
    ErrorResponse,
    LogLineEvent,
    QueueChangedEvent,
    QueueChangedPayload,
    RunEstimate,
    RunFinishedEvent,
    RunFinishedPayload,
    RunProgressEvent,
    RunProgressPayload,
    RunStorageSummary,
    SourceStatusEvent,
    WsAuthFrame,
    WsAuthOkFrame,
    WsControlErrorFrame,
    WsGapFrame,
    WsSubscribedFrame,
    WsSubscribeFrame,
)
from catfinder.core.runs import RunState
from catfinder.core.stages import Stage
from catfinder.datasets.modes import StorageMode
from catfinder.enums import (
    DownloadStatus,
    FailReason,
    FileRole,
    OaStatus,
    ReviewStatus,
    SiStatus,
    VersionType,
)
from catfinder.services.sources import SourceState

_TYPE_MAP = {
    "RunProgressEvent": "run_progress",
    "ArticleUpdatedEvent": "article_updated",
    "SourceStatusEvent": "source_status",
    "LogLineEvent": "log_line",
    "QueueChangedEvent": "queue_changed",
    "RunFinishedEvent": "run_finished",
    "ErrorEvent": "error",
    "WsAuthOkFrame": "auth_ok",
    "WsSubscribedFrame": "subscribed",
    "WsGapFrame": "gap_detected",
    "WsControlErrorFrame": "control_error",
}


def _discriminated_union(names: list[str]) -> dict[str, object]:
    return {
        "oneOf": [{"$ref": f"#/components/schemas/{name}"} for name in names],
        "discriminator": {
            "propertyName": "type",
            "mapping": {_TYPE_MAP[name]: f"#/components/schemas/{name}" for name in names},
        },
    }


def inject_ws_components(schema: dict[str, Any]) -> dict[str, Any]:
    """Return the schema with WebSocket frame components added."""
    ws_models: dict[str, type[BaseModel]] = {
        "WsAuthFrame": WsAuthFrame,
        "WsSubscribeFrame": WsSubscribeFrame,
        "WsAuthOkFrame": WsAuthOkFrame,
        "WsSubscribedFrame": WsSubscribedFrame,
        "WsGapFrame": WsGapFrame,
        "WsControlErrorFrame": WsControlErrorFrame,
        "RunEstimate": RunEstimate,
        "RunStorageSummary": RunStorageSummary,
        "RunProgressPayload": RunProgressPayload,
        "ArticleUpdatedPayload": ArticleUpdatedPayload,
        "QueueChangedPayload": QueueChangedPayload,
        "RunFinishedPayload": RunFinishedPayload,
        "ErrorDetail": ErrorDetail,
        "ErrorPayload": ErrorPayload,
        "RunProgressEvent": RunProgressEvent,
        "ArticleUpdatedEvent": ArticleUpdatedEvent,
        "SourceStatusEvent": SourceStatusEvent,
        "LogLineEvent": LogLineEvent,
        "QueueChangedEvent": QueueChangedEvent,
        "RunFinishedEvent": RunFinishedEvent,
        "ErrorEvent": ErrorEvent,
    }
    schemas: dict[str, Any] = schema.setdefault("components", {}).setdefault("schemas", {})
    for name, model in ws_models.items():
        model_schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        model_schema.pop("$defs", None)
        schemas[name] = model_schema

    event_names = [
        "RunProgressEvent",
        "ArticleUpdatedEvent",
        "SourceStatusEvent",
        "LogLineEvent",
        "QueueChangedEvent",
        "RunFinishedEvent",
        "ErrorEvent",
    ]
    server_names = [
        "WsAuthOkFrame",
        "WsSubscribedFrame",
        "WsGapFrame",
        "WsControlErrorFrame",
        *event_names,
    ]
    schemas["WsEventFrame"] = _discriminated_union(event_names)
    schemas["WsServerFrame"] = _discriminated_union(server_names)
    return schema


_ERROR_STATUSES = ("400", "401", "403", "404", "409", "413", "415", "422", "429", "500", "503")
_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}


def inject_security_and_errors(schema: dict[str, Any]) -> dict[str, Any]:
    """Add the uniform error envelope component and responses to every REST operation.

    Bearer security is auto-declared by ``require_auth``'s ``HTTPBearer(scheme_name="bearerAuth")``
    dependency; ``assert_invariants`` verifies every operation carries it.
    """
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    for name, model in (("ErrorBody", ErrorBody), ("ErrorResponse", ErrorResponse)):
        model_schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        model_schema.pop("$defs", None)
        schemas[name] = model_schema

    error_ref = {"$ref": "#/components/schemas/ErrorResponse"}
    for path_item in schema.get("paths", {}).values():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method not in _HTTP_METHODS or not isinstance(operation, dict):
                continue
            responses = operation.setdefault("responses", {})
            for status in _ERROR_STATUSES:
                if status not in responses:
                    responses[status] = {
                        "description": "Uniform error envelope",
                        "content": {"application/json": {"schema": error_ref}},
                    }
    return schema


_ENUM_REGISTRY = {
    "RunState": RunState,
    "Stage": Stage,
    "StorageMode": StorageMode,
    "SourceState": SourceState,
    "FailReason": FailReason,
    "DownloadStatus": DownloadStatus,
    "SiStatus": SiStatus,
    "ReviewStatus": ReviewStatus,
    "OaStatus": OaStatus,
    "VersionType": VersionType,
    "FileRole": FileRole,
}


def inject_enum_registry(schema: dict[str, Any]) -> dict[str, Any]:
    """Expose the §2 enum registry as named string-enum component schemas."""
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    for name, enum_cls in _ENUM_REGISTRY.items():
        schemas.setdefault(name, TypeAdapter(enum_cls).json_schema())
    return schema
