// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";
import {
  ERROR_CODES,
  FAIL_REASONS,
  copyForErrorCode,
  copyForFailReason,
  errorCodeCopy,
  failReasonCopy,
} from "./errorCopy";

const EMOJI = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F1E6}-\u{1F1FF}]/u;
const MARKETING = /\b(awesome|powerful|seamless|cutting-edge|world-class|best-in-class|revolutionary)\b/i;

describe("errorCodeCopy catalogue", () => {
  it("covers every backend error code", () => {
    for (const code of ERROR_CODES) {
      expect(errorCodeCopy[code].sentence.length).toBeGreaterThan(0);
      expect(errorCodeCopy[code].nextAction.length).toBeGreaterThan(0);
    }
  });

  it("is the expected size (drift guard against the backend catalogue)", () => {
    expect(ERROR_CODES).toHaveLength(17);
  });
});

describe("failReasonCopy catalogue", () => {
  it("covers every download fail_reason", () => {
    for (const reason of FAIL_REASONS) {
      expect(failReasonCopy[reason].sentence.length).toBeGreaterThan(0);
      expect(failReasonCopy[reason].nextAction.length).toBeGreaterThan(0);
    }
  });

  it("is the expected size (drift guard against the backend enums)", () => {
    expect(FAIL_REASONS).toHaveLength(19);
  });
});

describe("copy tone", () => {
  it("uses plain English with no emoji or marketing tone", () => {
    const all = [...Object.values(errorCodeCopy), ...Object.values(failReasonCopy)];
    for (const entry of all) {
      expect(entry.sentence).not.toMatch(EMOJI);
      expect(entry.nextAction).not.toMatch(EMOJI);
      expect(entry.sentence).not.toMatch(MARKETING);
      expect(entry.nextAction).not.toMatch(MARKETING);
    }
  });
});

describe("fallbacks", () => {
  it("returns safe copy for unknown codes and reasons", () => {
    expect(copyForErrorCode("unknown_code").nextAction.length).toBeGreaterThan(0);
    expect(copyForFailReason("unknown_reason")?.nextAction.length).toBeGreaterThan(0);
    expect(copyForFailReason(null)).toBeNull();
  });
});
