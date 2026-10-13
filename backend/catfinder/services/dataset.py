# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dataset list/projection, name validation, and multi-task export/verify orchestration."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from catfinder.datasets.builder import DatasetState, build_dataset, dataset_layout
from catfinder.datasets.modes import StorageMode
from catfinder.errors import ConflictError, NotFoundError, ValidationError
from catfinder.services import verify as verify_service
from catfinder.storage.paths import dataset_root

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RESERVED = frozenset(
    {"con", "prn", "aux", "nul", "com1", "com2", "com3", "com4", "lpt1", "lpt2", "lpt3"}
)


def validate_dataset_name(name: str) -> str:
    """Normalise and validate a dataset name against the §10 grammar."""
    nfkc = unicodedata.normalize("NFKC", name)
    if not _NAME_RE.match(nfkc):
        raise ValidationError("invalid dataset name")
    if nfkc != nfkc.rstrip(". "):
        raise ValidationError("dataset name must not end with a dot or space")
    if nfkc.lower() in _RESERVED or nfkc in (".", ".."):
        raise ValidationError("reserved dataset name")
    if "/" in nfkc or "\\" in nfkc or "\x00" in nfkc:
        raise ValidationError("dataset name must not contain path separators")
    return nfkc


def scope_to_str(kind: str, score_threshold: float | None, dois: list[str] | None) -> str:
    """Map a typed DatasetScope to the builder's scope string."""
    if kind == "downloaded":
        return "downloaded"
    if kind == "with_si":
        return "with_si"
    if kind == "score_threshold":
        if score_threshold is None:
            raise ValidationError("score_threshold scope requires score_threshold")
        return f"score:{score_threshold}"
    if kind == "doi_list":
        if not dois:
            raise ValidationError("doi_list scope requires dois")
        return "doi:" + ",".join(dois)
    raise ValidationError(f"unknown scope kind {kind!r}")


async def list_datasets(root: Path) -> list[dict[str, object]]:
    """List datasets present under the datasets root, reading their state files."""
    datasets_root = dataset_root(root)
    items: list[dict[str, object]] = []
    if not datasets_root.is_dir():
        return items
    for entry in sorted(datasets_root.iterdir()):
        if not entry.is_dir():
            continue
        layout = dataset_layout(datasets_root, entry.name)
        counts: dict[str, object] | None = None
        if layout.dataset_json.is_file():
            import json

            data = json.loads(layout.dataset_json.read_text(encoding="utf-8"))
            counts = data.get("state") if isinstance(data, dict) else None
        items.append(
            {
                "name": entry.name,
                "article_count": counts.get("total") if isinstance(counts, dict) else None,
                "created_at": None,
                "verified": layout.ready.exists(),
            }
        )
    return items


async def export_dataset(
    name: str,
    scope_kind: str,
    source_task_ids: list[int],
    mode: str,
    confirm_replace: bool,
    *,
    score_threshold: float | None = None,
    dois: list[str] | None = None,
    session: AsyncSession,
    root: Path,
) -> DatasetState:
    """Build a dataset; existing datasets require explicit confirm_replace."""
    name = validate_dataset_name(name)
    scope = scope_to_str(scope_kind, score_threshold, dois)
    datasets_root = dataset_root(root)
    layout = dataset_layout(datasets_root, name)
    if layout.ready.exists() and not confirm_replace:
        raise ConflictError(f"dataset {name!r} already exists; confirm_replace required")
    return await build_dataset(
        name,
        source_task_ids,
        scope=scope,
        mode=StorageMode(mode),
        datasets_root=datasets_root,
        session=session,
    )


async def verify_dataset(name: str, root: Path) -> dict[str, object]:
    """Verify a dataset's files against its manifest."""
    name = validate_dataset_name(name)
    datasets_root = dataset_root(root) / name
    if not datasets_root.is_dir():
        raise NotFoundError(f"dataset {name}")
    report = await verify_service.verify_dataset(datasets_root)
    return {
        "ok": report.ok,
        "missing": report.missing,
        "mismatched": report.mismatched,
        "extra": report.extra,
    }
