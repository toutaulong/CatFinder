# -*- mode: python ; coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

# PyInstaller onedir spec for the CatFinder backend (Iteration 7, finalized).
# Produces a directory `catfinder-backend/` containing `catfinder-backend.exe`
# and an adjacent `_internal/` dependency directory (PyInstaller onedir).

import certifi
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

hiddenimports = (
    collect_submodules("uvicorn")
    + collect_submodules("sqlalchemy.dialects.sqlite")
    + collect_submodules("keyring")
    + [
        "aiosqlite",
        "bs4",
        "lxml.etree",
        "lxml._elementpath",
        "certifi",
        "email_validator",
        "multipart",
        "yaml",
    ]
)

datas = [
    (certifi.where(), "certifi"),
    ("catfinder/db/migrations", "catfinder/db/migrations"),
] + copy_metadata("keyring")

a = Analysis(
    ["catfinder/main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="catfinder-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="catfinder-backend",
)