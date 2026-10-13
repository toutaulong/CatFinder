# Compliance

## Source terms and behaviour

- Descriptive `User-Agent` and contact email; `robots.txt` is respected for HTML
  fetches; quotas and `Retry-After` are honoured.
- No paywall bypass, no CAPTCHA solving, no browser automation, no credential
  sharing, no proxy rotation.
- Every metadata/API/HTML/redirected URL passes the shared SSRF/redirect safety
  validation (http/https only, no credentials, no loopback/private/reserved
  hosts, re-resolve per retry, five-redirect limit, byte ceilings).

## Secrets and local data

- The per-launch bearer token and runtime URL are delivered in memory only and
  never logged, persisted, placed in a URL, or embedded in the build.
- Configuration, the SQLite database, logs, the handshake `port.json`, output,
  and user data live under the per-user application-data directory.
- **Zero telemetry.** No data leaves the machine.

## Licences and content rights

- Program: **GPL-3.0-or-later** (`LICENSE`, `NOTICE`); third-party inventory in
  `THIRD_PARTY_NOTICES.md` (rejects GPL-2.0-only, AGPL, and unresolved).
- CatFinder-created metadata/manifests: **CC0-1.0**.
- Articles and Supporting Information retain their own publisher/content terms;
  public access does not grant redistribution rights, and unknown licence stays
  `unknown`/null with `access_basis` and provenance retained.

## Coverage probe

The release coverage probe runs the frozen 200-DOI photochemistry list (50 each
ACS/RSC/Elsevier/Wiley), reports automated PDF / usable content / SI / residual
human work by publisher and route, and gates release at ≥60% automated PDF,
≥85% usable content, <15% residual. The probe output never includes API keys,
contact email, or paywalled bodies.
