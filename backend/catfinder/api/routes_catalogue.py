# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Catalogue refresh (async) and atomic CSV import routes."""

from __future__ import annotations

import asyncio
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, File, Request, UploadFile

from catfinder.api.contracts import CatalogueImportResponse, OperationResponse
from catfinder.api.dependencies import get_runtime, require_auth
from catfinder.api.serializers import operation_to_response
from catfinder.core.runtime import RuntimeContext
from catfinder.services import catalogue as catalogue_service

router = APIRouter(prefix="/catalogue", dependencies=[Depends(require_auth)])


@router.post(
    "/refresh", response_model=OperationResponse, status_code=202, operation_id="refreshCatalogue"
)
async def refresh(request: Request) -> OperationResponse:
    runtime = get_runtime(request)
    operation = await runtime.operations.create("catalogue_refresh", "openalex")
    asyncio.create_task(runtime.operations.run(operation.id, lambda: _refresh(runtime)))
    return operation_to_response(operation)


@router.post("/import", response_model=CatalogueImportResponse, operation_id="importCatalogue")
async def import_csv(
    request: Request, file: Annotated[UploadFile, File()]
) -> CatalogueImportResponse:
    runtime = get_runtime(request)
    data = await file.read()
    engine = catalogue_service.open_catalogue(runtime.root / "catalogue.db")
    try:
        await catalogue_service.ensure_catalogue_schema(engine)
        result = await catalogue_service.import_csv(engine, data)
    finally:
        await engine.dispose()
    return CatalogueImportResponse(imported=result["imported"], skipped=result["skipped"])


async def _refresh(runtime: RuntimeContext) -> dict[str, object]:
    engine = catalogue_service.open_catalogue(runtime.root / "catalogue.db")
    try:
        await catalogue_service.ensure_catalogue_schema(engine)
        key = None
        if runtime.config is not None and runtime.config.user.openalex_api_key is not None:
            key = runtime.config.user.openalex_api_key.get_secret_value()
        async with httpx.AsyncClient() as client:
            total = await catalogue_service.refresh_catalogue(engine, client, openalex_key=key)
        return {"refreshed": total}
    finally:
        await engine.dispose()
