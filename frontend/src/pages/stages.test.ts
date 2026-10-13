// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";
import { stageLabel } from "./stages";

describe("stageLabel", () => {
  it("maps the five pipeline stages to A–E labels", () => {
    expect(stageLabel("preflight")).toBe("A · Preflight");
    expect(stageLabel("discovery")).toBe("B · Discovery");
    expect(stageLabel("scoring")).toBe("C · Scoring");
    expect(stageLabel("retrieval")).toBe("D · Retrieval");
    expect(stageLabel("finalise")).toBe("E · Finalise");
  });

  it("returns null for empty and passes through unknown values", () => {
    expect(stageLabel(null)).toBeNull();
    expect(stageLabel(undefined)).toBeNull();
    expect(stageLabel("started")).toBe("started");
  });
});
