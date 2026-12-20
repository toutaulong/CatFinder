# Changelog

All notable changes to CatFinder are documented in this file. The app follows
semantic versioning; `schema_version`, `archive_version`, and `scoring_version`
are versioned separately from the application version.

## 0.1.15 — Major security implementation

## 0.1.14 — run cancellation & startup fixes

- Run cancellation is now honoured promptly: discovery stops mid-scan instead of
  running on, and a late "crash" transition becomes a no-op when the run is
  already terminal (fixes the "invalid run transition: cancelled -> crashed"
  crash that surfaced no error).
- Migrations are idempotent (`CREATE TABLE IF NOT EXISTS` and friends), and the
  backend terminates any orphaned instance left by an ungraceful previous exit,
  so two backends no longer race on `task.db`.
- The splash is now the bundled `splash.png` image on the deep-blue background.

## 0.1.13 — storage & startup hardening

- Deterministic data locations: `task.db` now lives in the runtime directory
  (`%APPDATA%\CatFinder\runtime` on Windows, `~/.local/share/CatFinder/runtime`
  elsewhere) instead of the process working directory; downloads and the journal
  catalogue default to `~/CatFinder`.
- Persistent backend logging to `backend.log` (structured) and `backend-stderr.log`
  (raw stderr) under the runtime directory, so windowed launches are diagnosable.
- Startup no longer spins forever: an unreachable backend shows a
  "Backend not reachable — Retry" card.
- Splash wordmark is self-contained (no bundled font dependency).
- Corrected the API-key storage wording (keys are stored locally, not "encrypted").

## 0.1.12 — massive redesign & functional implementation

- Dusty 1950s retro-futurism color theme and the bundled Catalytica typeface
  (Calibri fallback for digits and symbols).
- Fullscreen RBA layout: top logotype, left bookmark navigation, free right margin.
- New Introduction block (first-run guide) and Configuration block (create/edit
  named configurations).
- Merged Results + Review with download-status badges and a "View results" shortcut.
- Settings: folder picker, "Display Introduction?" and fullscreen toggles.

## 0.1.11 — OA-mirror retrieval & task defaults

- Prefer repository/mirror-hosted full-text URLs (PMC, Europe PMC, institutional
  repositories) over publisher-hosted URLs, which are usually bot-walled.
- Classify the NCBI PMC proof-of-work interstitial (and similar JS challenge
  pages) as a bot challenge, so those articles are recorded `blocked`
  (`challenge_page`) instead of `failed`.
- Update the PMC idconv endpoint to its current URL.
- Default the New-task request delay to 5000 ms and "Open-access only" to
  checked.

## 0.1.10 — retrieval resilience fixes

- DNS-pinning transport prefers IPv4 and falls back across every resolved
  address instead of dialing only the first one, fixing intermittent transport
  errors on hosts with a broken IPv6 route.
- Broaden blocked classification: an article whose routes are all hard blocks
  (bot challenge, declarative publisher skip, paywall, robots denial, or a
  plain 403) — plus at most a benign OA 404 — is recorded `blocked` rather than
  `failed`.
- Downloads are staged to a temp file and moved into the article folder only
  after validation, so failed or blocked articles no longer leave empty
  `downloads/` folders behind.
- The discovery candidate pool is now bounded by the §12 `candidate_pool_cap`
  (5000) with a named oversampling multiplier, instead of a hardcoded
  `limit × 20` (which also left `limit_count = null` unbounded).

## 0.1.9 — retrieval: download-target limit & recency ordering

- `limit_count` is now a download target: discovery persists a larger candidate
  pool and retrieval keeps going until that many articles are downloaded
  (blocked and failed articles are skipped).
- Retrieval is ordered most-recent-first.
- Bot-walled and entitlement-gated articles are recorded `blocked` (with a
  `challenge_page`/`paywalled` reason) instead of `failed`.
- A retrieval source that errors 10 times in a row is disabled for the rest of
  the run.

## 0.1.8 — discovery & retrieval improvements

- New retrieval sources: Crossref `link` (canonical publisher full-text PDF),
  PubMed Central OA (DOI → PMCID → NCBI OA PDF), and a self-degrading Elsevier
  ScienceDirect adapter (JATS XML full text; `declared_blocked` without a key or
  institutional entitlement).
- JATS XML-as-fallback storage: publisher TDM APIs that return XML instead of a
  PDF are now stored as the main artifact (`article.xml`, `format=jats`) when no
  PDF is obtainable.
- Publisher routing: the generic landing route emits `declared_blocked` (zero
  network) for Cloudflare bot-walled publishers (ACS, RSC, Wiley, ChemRxiv)
  instead of hitting their web URLs; the Springer/MDPI adapters self-select by
  publisher.
- Added `ELSEVIER_API_KEY` config + a settings note that the key is free but
  full text is gated by institutional entitlement.
- PDF-first ordering: a JATS XML artifact is stored only when no PDF source
  succeeds, and a later reachable PDF supersedes an earlier XML artifact.
- API-key safety: per-candidate request headers are applied only to the
  candidate's own URL (never HTML-extracted or landing-fallback URLs), and are
  stripped on any redirect that changes host or downgrades https→http.

## 0.1.7 — bot-wall classification + dataset discovery filter

- Classify Cloudflare / publisher bot challenges (HTTP 403 `cf-mitigated:
  challenge`) as a distinct `challenge` outcome, not a generic `blocked`.
- Articles whose every route hit a bot wall are now reported `blocked`
  (`challenge_page`) separately from `failed`, with a run-level `blocked_count`
  and a `bot_blocked` bucket in diagnostics and the run monitor.
- Discovery can now restrict to work types (e.g. `article|preprint`) so the
  "newest + OA-only" surface no longer floods with datasets; the New-task form
  exposes "Exclude datasets (articles & preprints only)".
- Added `docs/smoke-test.md` documenting the retrieval reliability gate and the
  source downloadability matrix.

## 0.1.6 — retrieval HTML→PDF resolution

- When a PDF fetch returns an HTML page (DOI resolver / JS viewer), extract the
  real PDF link and retry.
- Fall back to the OA landing page's citation_pdf_url when a direct PDF URL is
  blocked or 404.
- Resolve ChemRxiv DOIs to their landing page so the download link can be found.

## 0.1.5 — fix OpenAlex endpoint

- Point OpenAlex discovery at the `/works` endpoint. It was hitting the API root
  (which returns the directory and no results), so the primary discovery source
  contributed nothing and OA PDF/landing URLs were never captured.

## 0.1.4 — retrieval diagnostics v2

- Log a per-source candidate breakdown for each article (why each retrieval
  source yields nothing).
- Diagnostics log now shows the actual saved task preset and recent run log lines.
- Drop the dead Unpaywall landing route (landing pages are resolved by the
  publisher_http route instead).

## 0.1.3 — retrieval diagnostics + OA location fix

- Prefer the best-OA (repository/PMC) landing page over the publisher location so
  retrieval targets a downloadable copy instead of a bot-protected page.
- Send an honest descriptive User-Agent on retrieval requests.
- Add a plain-text diagnostics log (Settings → Diagnostics → View text log) with
  credential states, task preset, run results, retrieval attempts and errors.
- Log each article's retrieval outcome and failure reason.

## 0.1.2 — discovery watermark + OA retrieval fixes

- Scope the discovery stop/resume watermark to a task, so a new task reusing the
  same keywords performs a full scan instead of inheriting a previous task's
  watermark and only finding recent articles.
- Try the direct OA PDF URL captured during discovery as the first retrieval
  route (instead of discarding it).

## 0.1.1 — smoke-test fixes

- Fix OpenAlex discovery: the source was silently returning zero results because
  the `oql` query parameter is not accepted by the OpenAlex REST API; queries are
  now translated to the supported `filter` parameter.
- Fix fresh-scan truncation: the resume watermark lookback no longer stops a
  first scan after ~14 days of recent publications.
- Apply the task's configured scoring weights (previously scoring always used
  the default weights and ignored the "ignore this factor" settings).
- Allow re-adding and restoring cleared discovery/retrieval sources.
- Surface a "Resume run" action for paused/cancelled/crashed runs.
- Capture OpenAlex best-OA PDF links as a retrieval hint.

## 0.1.0 — initial release

- Desktop shell (Tauri) launching a bundled PyInstaller backend sidecar.
- Discovery, scoring, retrieval, and archiving pipeline with the Iteration 1–6
  REST + WebSocket API and React UI.
- Authenticated loopback handshake with a per-launch bearer token.
- Manual review queue, datasets, manifests, and export.
- Windows 10/11 x64 portable ZIP (unsigned).