# Error catalogue

Every surfaced error uses a stable machine `code` plus a plain-English sentence
and a single next action (frontend catalogue `frontend/src/lib/errorCopy.ts`).

## Backend error codes

| code | HTTP | Meaning |
|---|---|---|
| `auth_required` | 401 | no bearer token supplied |
| `auth_invalid` | 401 | bearer token not recognised |
| `forbidden` | 403 | action not permitted |
| `not_found` | 404 | requested item missing |
| `state_conflict` | 409 | action not allowed in the current state |
| `name_conflict` | 409 | duplicate name |
| `validation_error` | 422 | request failed schema validation |
| `request_invalid` | 400 | malformed request |
| `host_invalid` | 400 | unexpected Host header |
| `payload_too_large` | 413 | request too large |
| `media_type_unsupported` | 415 | unsupported file/media type |
| `rate_limited` | 429 | request rate exceeded |
| `internal_error` | 500 | unexpected server error |
| `db_error` | 500 | database read/write failure |
| `config_invalid` | 500 | invalid configuration |
| `catfinder_error` | 500 | generic application error |
| `service_unavailable` | 503 | dependency temporarily unavailable |

## Download fail reasons (`FailReason`)

`no_oa`, `no_pdf_url`, `all_eligible_main_routes_exhausted`, `blocked_403`,
`html_instead_of_pdf`, `too_large`, `si_unavailable`, `duplicate_file`,
`doi_unresolved`, `source_disabled`, `limit_reached`, `challenge_page`,
`paywalled`, `robots_denied`, `throttled_429`, `network_error`, `timeout`,
`invalid_pdf`, `cancelled`.

## Shell/sidecar errors (Tauri)

| error | meaning | user action |
|---|---|---|
| `SidecarError::Spawn` | backend failed to start | restart CatFinder |
| `SidecarError::Kill` | backend could not be stopped | close CatFinder and end the process |
| `HandshakeError::Missing` | `port.json` never appeared within the timeout | restart CatFinder |
| `HandshakeError::Malformed` / `UnexpectedFields` | invalid `port.json` (retried until timeout) | restart CatFinder |
| `HealthError::Status` | backend reported a non-2xx health response | restart CatFinder |
| `HealthError::Http` | backend unreachable | restart CatFinder |
| `HealthError::Mismatch` | `/health` `started_at` did not match `port.json` | restart CatFinder |

Shell startup failures are surfaced in the webview through the `startup_error`
command (a visible retry card), never as a hidden-window panic. No surfaced
error leaks the token, runtime URL, or local paths.
