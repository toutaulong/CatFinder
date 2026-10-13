# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Protected task export download routes."""

from __future__ import annotations

import mimetypes

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from catfinder.api.dependencies import get_runtime, require_auth
from catfinder.errors import NotFoundError
from catfinder.services import download_registry

router = APIRouter(prefix="/exports", dependencies=[Depends(require_auth)])


@router.get("/{name}", operation_id="downloadExport")
async def download_export(
    name: str, request: Request, task_id: int = Query(..., gt=0)
) -> FileResponse:
    runtime = get_runtime(request)
    path = download_registry.resolve(runtime.root, task_id, name)
    if not path.is_file():
        raise NotFoundError(f"export {name}")
    media_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=name)
