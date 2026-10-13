// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

/**
 * User-facing copy for every backend error code and download fail_reason.
 *
 * SPEC §14/§15: plain English, no marketing tone, no emoji, and one obvious
 * action per blocking state. The complete catalogue is tested so a new code
 * or fail_reason without approved text fails CI.
 */

import type { components } from "../types/api";

export type FailReason = components["schemas"]["FailReason"];

export interface ErrorCopy {
  /** Plain-English sentence describing what happened. */
  sentence: string;
  /** The single obvious action the user can take next. */
  nextAction: string;
}

/** Backend error codes (backend/catfinder/api/errors.py catalogue). */
export const ERROR_CODES = [
  "catfinder_error",
  "config_invalid",
  "db_error",
  "internal_error",
  "validation_error",
  "not_found",
  "state_conflict",
  "name_conflict",
  "auth_required",
  "auth_invalid",
  "forbidden",
  "rate_limited",
  "payload_too_large",
  "media_type_unsupported",
  "request_invalid",
  "host_invalid",
  "service_unavailable",
] as const;

/** Download fail_reason values (backend/catfinder/enums.py). */
export const FAIL_REASONS: readonly FailReason[] = [
  "no_oa",
  "no_pdf_url",
  "all_eligible_main_routes_exhausted",
  "blocked_403",
  "html_instead_of_pdf",
  "too_large",
  "si_unavailable",
  "duplicate_file",
  "doi_unresolved",
  "source_disabled",
  "limit_reached",
  "challenge_page",
  "paywalled",
  "robots_denied",
  "throttled_429",
  "network_error",
  "timeout",
  "invalid_pdf",
  "cancelled",
] as const;

export const errorCodeCopy: Record<(typeof ERROR_CODES)[number], ErrorCopy> = {
  catfinder_error: {
    sentence: "CatFinder could not complete the request.",
    nextAction: "Restart CatFinder and try again.",
  },
  config_invalid: {
    sentence: "The configuration contains an invalid value.",
    nextAction: "Open Settings and correct the invalid value.",
  },
  db_error: {
    sentence: "The local database could not be read or written.",
    nextAction: "Restart CatFinder; if this repeats, check the available disk space.",
  },
  internal_error: {
    sentence: "An unexpected error occurred.",
    nextAction: "Restart CatFinder and try again.",
  },
  validation_error: {
    sentence: "The request is missing required information or has an invalid value.",
    nextAction: "Correct the highlighted fields and submit again.",
  },
  not_found: {
    sentence: "The requested item was not found.",
    nextAction: "Refresh the list and try again.",
  },
  state_conflict: {
    sentence: "That action is not allowed in the current run state.",
    nextAction: "Refresh the run status and try again.",
  },
  name_conflict: {
    sentence: "An item with this name already exists.",
    nextAction: "Choose a different name and try again.",
  },
  auth_required: {
    sentence: "A connection to the local backend is required.",
    nextAction: "Restart CatFinder to re-establish the connection.",
  },
  auth_invalid: {
    sentence: "The local backend connection is not recognised.",
    nextAction: "Restart CatFinder to create a fresh connection.",
  },
  forbidden: {
    sentence: "This action is not permitted.",
    nextAction: "Check your access and try again.",
  },
  rate_limited: {
    sentence: "Requests are being sent too quickly.",
    nextAction: "Wait a moment and try again.",
  },
  payload_too_large: {
    sentence: "The request is too large.",
    nextAction: "Reduce the file size or number of items and try again.",
  },
  media_type_unsupported: {
    sentence: "The file type is not supported.",
    nextAction: "Choose a supported file type and try again.",
  },
  request_invalid: {
    sentence: "The request could not be understood.",
    nextAction: "Correct the request and try again.",
  },
  host_invalid: {
    sentence: "The request came from an unexpected source.",
    nextAction: "Restart CatFinder and try again.",
  },
  service_unavailable: {
    sentence: "A required service is temporarily unavailable.",
    nextAction: "Wait a moment and try again.",
  },
};

export const failReasonCopy: Record<FailReason, ErrorCopy> = {
  no_oa: {
    sentence: "No open-access copy of this article was found.",
    nextAction: "Open the review queue and resolve or skip this article.",
  },
  no_pdf_url: {
    sentence: "No downloadable PDF link was found for this article.",
    nextAction: "Attach the file manually or skip this article.",
  },
  all_eligible_main_routes_exhausted: {
    sentence: "Every eligible download route was tried without success.",
    nextAction: "Attach the file manually or skip this article.",
  },
  blocked_403: {
    sentence: "The publisher denied access to this file.",
    nextAction: "Attach the file manually or skip this article.",
  },
  html_instead_of_pdf: {
    sentence: "The source returned a page instead of a PDF file.",
    nextAction: "Attach the PDF manually or skip this article.",
  },
  too_large: {
    sentence: "The file exceeds the configured size limit.",
    nextAction: "Attach a smaller file manually or skip this article.",
  },
  si_unavailable: {
    sentence: "Supporting information could not be retrieved.",
    nextAction: "Attach the supporting files manually or skip them.",
  },
  duplicate_file: {
    sentence: "This file was already stored for the article.",
    nextAction: "No action is needed; the existing file is kept.",
  },
  doi_unresolved: {
    sentence: "The article identifier could not be resolved.",
    nextAction: "Check the identifier and try again, or skip this article.",
  },
  source_disabled: {
    sentence: "The source needed for this article is disabled.",
    nextAction: "Enable the source in Settings and retry, or skip this article.",
  },
  limit_reached: {
    sentence: "The source rate limit was reached.",
    nextAction: "Wait for the limit to reset and retry, or skip this article.",
  },
  challenge_page: {
    sentence: "The source returned a challenge page instead of the file.",
    nextAction: "Attach the file manually or skip this article.",
  },
  paywalled: {
    sentence: "The article is behind a paywall.",
    nextAction: "Attach the file manually if you have access, or skip this article.",
  },
  robots_denied: {
    sentence: "The site's robots rules block automatic download.",
    nextAction: "Attach the file manually or skip this article.",
  },
  throttled_429: {
    sentence: "The source is temporarily rate-limiting requests.",
    nextAction: "Wait and retry, or skip this article.",
  },
  network_error: {
    sentence: "A network error interrupted the download.",
    nextAction: "Check your connection and retry, or skip this article.",
  },
  timeout: {
    sentence: "The download timed out.",
    nextAction: "Retry, or attach the file manually.",
  },
  invalid_pdf: {
    sentence: "The downloaded file is not a valid PDF.",
    nextAction: "Attach a valid PDF manually or skip this article.",
  },
  cancelled: {
    sentence: "The download was cancelled.",
    nextAction: "Retry the run or resume the article later.",
  },
};

/** Return approved copy for a backend error code, with a safe fallback. */
export function copyForErrorCode(code: string): ErrorCopy {
  return (
    (errorCodeCopy as Record<string, ErrorCopy>)[code] ?? {
      sentence: "CatFinder could not complete the request.",
      nextAction: "Restart CatFinder and try again.",
    }
  );
}

/** Return approved copy for a download fail_reason, with a safe fallback. */
export function copyForFailReason(reason: string | null): ErrorCopy | null {
  if (!reason) return null;
  return (
    (failReasonCopy as Record<string, ErrorCopy>)[reason] ?? {
      sentence: "The download did not complete.",
      nextAction: "Open the review queue and resolve or skip this article.",
    }
  );
}
