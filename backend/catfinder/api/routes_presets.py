# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""User-defined presets: clone official_PC, edit/delete only custom copies."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select

from catfinder.api.contracts import (
    PresetCreate,
    PresetListResponse,
    PresetPatch,
    PresetResponse,
)
from catfinder.api.dependencies import SessionDep, require_auth
from catfinder.db.models import Preset
from catfinder.errors import ConflictError, NotFoundError, ValidationError

router = APIRouter(prefix="/presets", dependencies=[Depends(require_auth)])

_OFFICIAL_NAME = "official_PC"


def _to_response(p: Preset) -> PresetResponse:
    return PresetResponse(
        id=p.id,
        name=p.name,
        is_official=p.is_official,
        disabled=p.is_official,  # official presets are disabled until scientific approval
        config=p.config,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.get("", response_model=PresetListResponse, operation_id="listPresets")
async def list_presets(session: SessionDep) -> PresetListResponse:
    presets = list(
        await session.scalars(select(Preset).order_by(Preset.is_official.desc(), Preset.id))
    )
    return PresetListResponse(items=[_to_response(p) for p in presets])


@router.post("", response_model=PresetResponse, status_code=201, operation_id="createPreset")
async def create_preset(body: PresetCreate, session: SessionDep) -> PresetResponse:
    name = body.name.strip()
    if not name:
        raise ValidationError("preset name is required")
    if name == _OFFICIAL_NAME:
        raise ValidationError("a custom preset must not reuse the official name")

    config: dict[str, object] | None = None
    if body.source_preset_id is not None:
        source = await session.get(Preset, body.source_preset_id)
        if source is None:
            raise NotFoundError(f"preset {body.source_preset_id}")
        config = source.config

    existing = await session.scalar(select(Preset).where(Preset.name == name))
    if existing is not None:
        raise ConflictError(f"preset {name!r} already exists")

    preset = Preset(name=name, is_official=False, config=config)
    session.add(preset)
    await session.commit()
    await session.refresh(preset)
    return _to_response(preset)


@router.patch("/{preset_id}", response_model=PresetResponse, operation_id="patchPreset")
async def patch_preset(preset_id: int, body: PresetPatch, session: SessionDep) -> PresetResponse:
    preset = await session.get(Preset, preset_id)
    if preset is None:
        raise NotFoundError(f"preset {preset_id}")
    if preset.is_official:
        raise ConflictError("the official preset is immutable; clone it into a custom preset")
    if body.name is not None:
        name = body.name.strip()
        if name == _OFFICIAL_NAME:
            raise ValidationError("a custom preset must not reuse the official name")
        clash = await session.scalar(
            select(Preset).where(Preset.name == name, Preset.id != preset_id)
        )
        if clash is not None:
            raise ConflictError(f"preset {name!r} already exists")
        preset.name = name
    if body.config is not None:
        preset.config = body.config
    await session.commit()
    await session.refresh(preset)
    return _to_response(preset)


@router.delete("/{preset_id}", status_code=204, operation_id="deletePreset")
async def delete_preset(preset_id: int, session: SessionDep) -> Response:
    preset = await session.get(Preset, preset_id)
    if preset is None:
        raise NotFoundError(f"preset {preset_id}")
    if preset.is_official:
        raise ConflictError("the official preset cannot be deleted")
    await session.delete(preset)
    await session.commit()
    return Response(status_code=204)
