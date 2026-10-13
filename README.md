# CatFinder

CatFinder is a desktop pipeline that discovers, scores, retrieves, and archives
open-access chemistry literature, producing a machine-readable dataset for the
separate extraction program CatFilter.

## Platform

First release: **Windows 10/11 x64**, distributed as an **unsigned portable
ZIP** (no installer). Windows SmartScreen may warn on first run because the
build is unsigned; see `docs/packaging.md`.

## Quick start

1. Unzip the portable package to a directory with write access.
2. Run `CatFinder.exe`. It starts the bundled backend and opens the UI.
3. Enter a contact email and accept the licence on first run.

## Local data

CatFinder stores all data locally. Configuration, the SQLite database, logs, the
runtime handshake, output, and user data are written under the per-user
application-data directory — never inside the installed bundle. There is **zero
telemetry** and no data leaves the machine.

## Licence and compliance

CatFinder is free software under **GPL-3.0-or-later** (see `LICENSE` and
`NOTICE`). Third-party component licences are listed in
`THIRD_PARTY_NOTICES.md`. Articles and supporting information retain their own
publisher/content terms. See `docs/compliance.md`.

## Source

https://github.com/toutaulong/Catalytica

## Warranty

CatFinder is provided WITHOUT ANY WARRANTY, to the extent permitted by law.
