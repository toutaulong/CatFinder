# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""FastAPI dependencies: runtime access, DB session, bearer auth, Host/Origin guards."""

from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Request, WebSocket
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.core.runtime import RuntimeContext
from catfinder.errors import AuthRequiredError, HostInvalidError, UnauthorizedError

_bearer = HTTPBearer(auto_error=False, scheme_name="bearerAuth")


def get_runtime(request: Request) -> RuntimeContext:
    """Return the runtime context attached at ``create_app`` time."""
    return cast(RuntimeContext, request.app.state.runtime)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a session from the runtime session factory."""
    runtime: RuntimeContext = request.app.state.runtime
    async with runtime.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _allowed_hosts(runtime: RuntimeContext) -> frozenset[str]:
    return frozenset({f"127.0.0.1:{runtime.handshake.port}"})


def _check_host(request: Request) -> None:
    runtime: RuntimeContext = request.app.state.runtime
    host = request.headers.get("host", "")
    if host not in _allowed_hosts(runtime):
        raise HostInvalidError("invalid Host header")


def _check_bearer(request: Request, credentials: HTTPAuthorizationCredentials | None) -> None:
    runtime: RuntimeContext = request.app.state.runtime
    if credentials is None or not credentials.credentials:
        raise AuthRequiredError("authentication required")
    if not hmac.compare_digest(credentials.credentials.encode(), runtime.handshake.token.encode()):
        raise UnauthorizedError("authentication required")


def require_auth(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Default-deny guard for every application HTTP route (Host + bearer)."""
    _check_host(request)
    _check_bearer(request, credentials)


def validate_ws_origin(websocket: WebSocket) -> None:
    """Reject browser WebSocket handshakes whose Origin is not the fixed Vite origin.

    Fail-closed: a missing Origin is rejected, not allowed.
    """
    runtime: RuntimeContext = websocket.app.state.runtime
    origin = websocket.headers.get("origin")
    if origin != runtime.allowed_origin:
        raise UnauthorizedError("invalid WebSocket origin")
