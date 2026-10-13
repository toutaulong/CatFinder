# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exception hierarchy that serializes to the spec §13 error shape."""

from __future__ import annotations


class CatfinderError(Exception):
    """Base error carrying a machine-readable code, message, retry flag and HTTP status."""

    code: str = "catfinder_error"
    retryable: bool = False
    http_status: int = 500
    message: str
    detail: str | None

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, object]:
        """Return the §13 error fields: code, message, detail, retryable."""
        return {
            "code": self.code,
            "message": self.message,
            "detail": self.detail,
            "retryable": self.retryable,
        }

    def to_response(self) -> dict[str, object]:
        """Return the wrapped §13 error envelope."""
        return {"error": self.to_dict()}


class ConfigError(CatfinderError):
    """Configuration is missing or invalid."""

    code = "config_invalid"


class ValidationError(CatfinderError):
    """A value failed validation."""

    code = "validation_error"
    http_status = 422


class NotFoundError(CatfinderError):
    """A requested resource does not exist."""

    code = "not_found"
    http_status = 404


class ConflictError(CatfinderError):
    """The request conflicts with current resource state."""

    code = "state_conflict"
    http_status = 409


class NameConflictError(ConflictError):
    """A resource name already exists."""

    code = "name_conflict"


class UnauthorizedError(CatfinderError):
    """The bearer token is missing or invalid."""

    code = "auth_invalid"
    http_status = 401


class AuthRequiredError(UnauthorizedError):
    """No bearer token was supplied."""

    code = "auth_required"


class ForbiddenError(CatfinderError):
    """The caller is not permitted to perform the action."""

    code = "forbidden"
    http_status = 403


class TooManyRequestsError(CatfinderError):
    """A rate limit was exceeded."""

    code = "rate_limited"
    retryable = True
    http_status = 429


class PayloadTooLargeError(CatfinderError):
    """An uploaded payload exceeds the allowed size."""

    code = "payload_too_large"
    http_status = 413


class MediaTypeUnsupportedError(CatfinderError):
    """An upload media type is not supported."""

    code = "media_type_unsupported"
    http_status = 415


class RequestInvalidError(CatfinderError):
    """The request is malformed."""

    code = "request_invalid"
    http_status = 400


class HostInvalidError(CatfinderError):
    """The request Host header is not allowed."""

    code = "host_invalid"
    http_status = 400


class ServiceUnavailableError(CatfinderError):
    """A required backend service is temporarily unavailable."""

    code = "service_unavailable"
    retryable = True
    http_status = 503


class DbError(CatfinderError):
    """A database operation failed."""

    code = "db_error"
    http_status = 500
