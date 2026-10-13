# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Persisted operation polling routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from catfinder.api.contracts import OperationResponse
from catfinder.api.dependencies import get_runtime, require_auth
from catfinder.api.serializers import operation_to_response

router = APIRouter(prefix="/operations", dependencies=[Depends(require_auth)])


@router.get("/{operation_id}", response_model=OperationResponse, operation_id="getOperation")
async def get_operation(operation_id: str, request: Request) -> OperationResponse:
    operation = await get_runtime(request).operations.get(operation_id)
    return operation_to_response(operation)
