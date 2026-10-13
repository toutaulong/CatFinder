// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { beforeEach, describe, expect, it, vi } from "vitest";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

import {
  openExternal,
  openFolder,
  openLicense,
  openNotices,
  openSource,
  pickFolder,
} from "./open";

describe("open wrappers", () => {
  beforeEach(() => {
    invoke.mockReset();
    delete (window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  });

  it("no-ops outside Tauri", async () => {
    await openLicense();
    await openNotices();
    await openSource();
    await openExternal("https://example.com");
    await pickFolder();
    await openFolder("/tmp/x");
    expect(invoke).not.toHaveBeenCalled();
  });

  it("invokes the corresponding shell command in Tauri", async () => {
    (window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = {};
    invoke.mockResolvedValue(undefined);
    await openLicense();
    await openNotices();
    await openSource();
    await openExternal("https://example.com");
    await openFolder("/tmp/x");
    expect(invoke).toHaveBeenCalledWith("open_license");
    expect(invoke).toHaveBeenCalledWith("open_notices");
    expect(invoke).toHaveBeenCalledWith("open_source");
    expect(invoke).toHaveBeenCalledWith("open_external", { url: "https://example.com" });
    expect(invoke).toHaveBeenCalledWith("open_folder", { path: "/tmp/x" });
  });
});
