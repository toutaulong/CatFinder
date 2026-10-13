# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Uniform error envelope, stable code catalogue, and exception/validation handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from catfinder.errors import CatfinderError


class ErrorDetail(BaseModel):
    """A single machine-readable error (spec §13)."""

    code: str
    message: str
    detail: str | None = None
    retryable: bool = False


class ErrorEnvelope(BaseModel):
    """The §13 error wrapper."""

    error: ErrorDetail


# code -> (HTTP status, retryable)
ERROR_CATALOG: dict[str, tuple[int, bool]] = {
    "catfinder_error": (500, False),
    "config_invalid": (500, False),
    "db_error": (500, False),
    "internal_error": (500, False),
    "validation_error": (422, False),
    "not_found": (404, False),
    "state_conflict": (409, False),
    "name_conflict": (409, False),
    "auth_required": (401, False),
    "auth_invalid": (401, False),
    "forbidden": (403, False),
    "rate_limited": (429, True),
    "payload_too_large": (413, False),
    "media_type_unsupported": (415, False),
    "request_invalid": (400, False),
    "host_invalid": (400, False),
    "service_unavailable": (503, True),
}


def status_for(exc: CatfinderError) -> int:
    """Return the HTTP status for an exception, falling back to its own status."""
    return ERROR_CATALOG.get(exc.code, (exc.http_status, exc.retryable))[0]


def to_envelope(exc: CatfinderError) -> ErrorEnvelope:
    """Build the §13 error envelope for a CatfinderError."""
    _status, retryable = ERROR_CATALOG.get(exc.code, (exc.http_status, exc.retryable))
    return ErrorEnvelope(
        error=ErrorDetail(
            code=exc.code,
            message=exc.message,
            detail=exc.detail,
            retryable=retryable,
        )
    )


def _body(envelope: ErrorEnvelope) -> dict[str, object]:
    # omit detail (never null); the contract requires {code,message,detail?,retryable}
    return envelope.model_dump(mode="json", exclude_none=True)


def register_exception_handlers(app: FastAPI) -> None:
    """Register safe handlers for CatfinderError, request validation, and unhandled errors."""

    @app.exception_handler(CatfinderError)
    async def _catfinder_handler(request: Request, exc: CatfinderError) -> JSONResponse:
        status = status_for(exc)
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        return JSONResponse(status_code=status, content=_body(to_envelope(exc)), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        envelope = ErrorEnvelope(
            error=ErrorDetail(
                code="validation_error",
                message="Request validation failed",
                retryable=False,
            )
        )
        return JSONResponse(status_code=422, content=_body(envelope))

    @app.exception_handler(Exception)
    async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        # Never leak raw exceptions, paths, or secrets into responses.
        envelope = ErrorEnvelope(
            error=ErrorDetail(
                code="internal_error",
                message="Internal server error",
                retryable=False,
            )
        )
        return JSONResponse(status_code=500, content=_body(envelope))
