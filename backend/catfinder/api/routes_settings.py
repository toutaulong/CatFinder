# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings, source-status and network self-test routes."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import yaml
from fastapi import APIRouter, Depends, Request
from pydantic import SecretStr

from catfinder import secret_store
from catfinder.api.contracts import (
    NetworkTestRequest,
    NetworkTestResponse,
    RateLimitEntry,
    RateLimitsResponse,
    SettingsPatch,
    SettingsResponse,
    SourcesStatusResponse,
    SourceStatusResponse,
    SourceTestResult,
)
from catfinder.api.dependencies import get_runtime, require_auth
from catfinder.config import PLACEHOLDER_CONTACT_EMAIL, UserConfig, validate_email
from catfinder.core.ipc import runtime_dir
from catfinder.services import sources as sources_service

router = APIRouter(dependencies=[Depends(require_auth)])


def _config_path() -> Path:
    return runtime_dir() / "config.yml"


def _user_to_dict(user: UserConfig) -> dict[str, object]:
    """Serialize the non-secret settings; API keys live in the OS keychain."""
    return {
        "contact_email": str(user.contact_email),
        "output_root": str(user.output_root) if user.output_root else None,
        "log_level": user.log_level,
        "prevent_sleep": user.prevent_sleep,
        "fullscreen": user.fullscreen,
        "display_introduction": user.display_introduction,
    }


def _save(user: UserConfig) -> None:
    secret_store.store_api_keys(
        {
            "core_api_key": user.core_api_key.get_secret_value() if user.core_api_key else None,
            "openalex_api_key": (
                user.openalex_api_key.get_secret_value() if user.openalex_api_key else None
            ),
            "springer_nature_api_key": (
                user.springer_nature_api_key.get_secret_value()
                if user.springer_nature_api_key
                else None
            ),
            "elsevier_api_key": (
                user.elsevier_api_key.get_secret_value() if user.elsevier_api_key else None
            ),
        }
    )
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump(_user_to_dict(user), sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def is_configured(user: UserConfig) -> bool:
    """True once the user has entered a real contact email (first-run done)."""
    return str(user.contact_email) != PLACEHOLDER_CONTACT_EMAIL


def _settings_response(user: UserConfig) -> SettingsResponse:
    return SettingsResponse(
        log_level=user.log_level,
        prevent_sleep=user.prevent_sleep,
        fullscreen=user.fullscreen,
        display_introduction=user.display_introduction,
        configured=is_configured(user),
        output_root=str(user.output_root) if user.output_root else None,
        credentials_configured={
            "core_api_key": user.core_api_key is not None,
            "openalex_api_key": user.openalex_api_key is not None,
            "springer_nature_api_key": user.springer_nature_api_key is not None,
            "elsevier_api_key": user.elsevier_api_key is not None,
        },
    )


@router.get("/settings", response_model=SettingsResponse, operation_id="getSettings")
async def get_settings(request: Request) -> SettingsResponse:
    return _settings_response(get_runtime(request).config.user)


@router.patch("/settings", response_model=SettingsResponse, operation_id="patchSettings")
async def patch_settings(patch: SettingsPatch, request: Request) -> SettingsResponse:
    user: UserConfig = get_runtime(request).config.user
    if patch.contact_email is not None:
        check = validate_email(patch.contact_email)
        if not check.syntax_ok or check.disposable:
            from catfinder.errors import ValidationError

            raise ValidationError("invalid contact email")
        user.contact_email = patch.contact_email
    if patch.output_root is not None:
        user.output_root = Path(patch.output_root)
    if patch.log_level is not None:
        user.log_level = patch.log_level
    if patch.prevent_sleep is not None:
        user.prevent_sleep = patch.prevent_sleep
    if patch.fullscreen is not None:
        user.fullscreen = patch.fullscreen
    if patch.display_introduction is not None:
        user.display_introduction = patch.display_introduction
    provided = patch.model_fields_set
    if "core_api_key" in provided:
        user.core_api_key = SecretStr(patch.core_api_key) if patch.core_api_key else None
    if "openalex_api_key" in provided:
        user.openalex_api_key = (
            SecretStr(patch.openalex_api_key) if patch.openalex_api_key else None
        )
    if "springer_nature_api_key" in provided:
        user.springer_nature_api_key = (
            SecretStr(patch.springer_nature_api_key) if patch.springer_nature_api_key else None
        )
    if "elsevier_api_key" in provided:
        user.elsevier_api_key = (
            SecretStr(patch.elsevier_api_key) if patch.elsevier_api_key else None
        )
    _save(user)
    return _settings_response(user)


@router.get(
    "/sources/status", response_model=SourcesStatusResponse, operation_id="getSourcesStatus"
)
async def sources_status() -> SourcesStatusResponse:
    registry = sources_service.registry()
    return SourcesStatusResponse(
        sources=[
            SourceStatusResponse(source_id=source_id, state=state.value, message=None)
            for source_id, state in sorted(registry.items())
        ]
    )


@router.get("/sources/rate-limits", response_model=RateLimitsResponse, operation_id="getRateLimits")
async def rate_limits() -> RateLimitsResponse:
    from catfinder.core.limits import RATE_LIMITS

    return RateLimitsResponse(
        sources=[
            RateLimitEntry(
                source_id=source_id,
                min_interval_ms=limit.min_interval_ms,
                max_concurrency=limit.max_concurrency,
            )
            for source_id, limit in sorted(RATE_LIMITS.items())
        ]
    )


@router.post(
    "/network/self-test", response_model=NetworkTestResponse, operation_id="networkSelfTest"
)
async def network_self_test(body: NetworkTestRequest, request: Request) -> NetworkTestResponse:
    config = get_runtime(request).config
    async with httpx.AsyncClient() as client:
        results = await sources_service.self_test(client, body.source_ids, config)
    return NetworkTestResponse(
        results=[
            SourceTestResult(
                source_id=str(r["source_id"]),
                state=str(r["state"]),
                latency_ms=r["latency_ms"] if isinstance(r["latency_ms"], int) else None,
                message=str(r["message"]) if r["message"] is not None else None,
            )
            for r in results
        ]
    )
