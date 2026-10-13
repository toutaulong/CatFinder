# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dataset list and asynchronous export/verify routes."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request

from catfinder.api.contracts import (
    DatasetExportRequest,
    DatasetListResponse,
    DatasetResponse,
    OperationResponse,
)
from catfinder.api.dependencies import get_runtime, require_auth
from catfinder.api.serializers import operation_to_response
from catfinder.core.runtime import RuntimeContext
from catfinder.services import dataset as dataset_service
from catfinder.services.dataset import validate_dataset_name

router = APIRouter(prefix="/datasets", dependencies=[Depends(require_auth)])


@router.get("", response_model=DatasetListResponse, operation_id="listDatasets")
async def list_datasets(request: Request) -> DatasetListResponse:
    items = await dataset_service.list_datasets(get_runtime(request).root)
    return DatasetListResponse(
        items=[
            DatasetResponse(
                name=str(item["name"]),
                article_count=(
                    item["article_count"] if isinstance(item["article_count"], int) else None
                ),
                created_at=None,
                verified=bool(item["verified"]),
            )
            for item in items
        ]
    )


@router.post(
    "/{name}/export",
    response_model=OperationResponse,
    status_code=202,
    operation_id="exportDataset",
)
async def export_dataset(
    name: str, body: DatasetExportRequest, request: Request
) -> OperationResponse:
    runtime = get_runtime(request)
    name = validate_dataset_name(name)
    operation = await runtime.operations.create("dataset_export", name)
    asyncio.create_task(runtime.operations.run(operation.id, lambda: _export(runtime, name, body)))
    return operation_to_response(operation)


@router.post(
    "/{name}/verify",
    response_model=OperationResponse,
    status_code=202,
    operation_id="verifyDataset",
)
async def verify_dataset(name: str, request: Request) -> OperationResponse:
    runtime = get_runtime(request)
    name = validate_dataset_name(name)
    operation = await runtime.operations.create("dataset_verify", name)
    asyncio.create_task(runtime.operations.run(operation.id, lambda: _verify(runtime, name)))
    return operation_to_response(operation)


async def _export(
    runtime: RuntimeContext, name: str, body: DatasetExportRequest
) -> dict[str, object]:
    async with runtime.session_factory() as session:
        state = await dataset_service.export_dataset(
            name,
            body.scope.kind,
            body.source_task_ids,
            body.mode,
            body.confirm_replace,
            score_threshold=body.scope.score_threshold,
            dois=body.scope.dois,
            session=session,
            root=runtime.root,
        )
        await session.commit()
    return {"counts": state.counts}


async def _verify(runtime: RuntimeContext, name: str) -> dict[str, object]:
    return await dataset_service.verify_dataset(name, runtime.root)
