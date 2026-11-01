// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { beforeEach, describe, expect, it, vi } from "vitest";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

import { buildIdentity, getTauriRuntime, isTauri, setActiveRun } from "./tauri";

type TauriWindow = Window & { __TAURI_INTERNALS__?: unknown };

function setTauri() {
  (window as TauriWindow).__TAURI_INTERNALS__ = {};
}

function clearTauri() {
  delete (window as TauriWindow).__TAURI_INTERNALS__;
}

describe("tauri bridge", () => {
  beforeEach(() => {
    invoke.mockReset();
    clearTauri();
  });

  it("reports no Tauri in a browser/jsdom context", () => {
    expect(isTauri()).toBe(false);
  });

  it("getTauriRuntime returns null outside Tauri", async () => {
    await expect(getTauriRuntime()).resolves.toBeNull();
  });

  it("setActiveRun is a no-op outside Tauri", async () => {
    await setActiveRun(1);
    expect(invoke).not.toHaveBeenCalled();
  });

  it("getTauriRuntime invokes runtime_config and strips nothing", async () => {
    setTauri();
    invoke.mockResolvedValue({ base_url: "http://127.0.0.1:49152", token: "tok" });
    const result = await getTauriRuntime();
    expect(invoke).toHaveBeenCalledWith("runtime_config");
    expect(result).toEqual({ baseUrl: "http://127.0.0.1:49152", token: "tok" });
  });

  it("setActiveRun invokes set_active_run with the run id", async () => {
    setTauri();
    invoke.mockResolvedValue(undefined);
    await setActiveRun(42);
    expect(invoke).toHaveBeenCalledWith("set_active_run", { runId: 42 });
  });

  it("setActiveRun clears the id with null", async () => {
    setTauri();
    invoke.mockResolvedValue(undefined);
    await setActiveRun(null);
    expect(invoke).toHaveBeenCalledWith("set_active_run", { runId: null });
  });

  it("buildIdentity invokes build_identity", async () => {
    setTauri();
    invoke.mockResolvedValue({
      version: "0.1.11",
      commit: "abc123",
      schema_version: "1",
      archive_version: "1",
      scoring_version: "1",
    });
    const id = await buildIdentity();
    expect(invoke).toHaveBeenCalledWith("build_identity");
    expect(id?.version).toBe("0.1.11");
  });
});
