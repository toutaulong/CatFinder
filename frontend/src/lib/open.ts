// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { invoke } from "@tauri-apps/api/core";
import { isTauri } from "../runtime/tauri";

/** Open a native folder picker; returns the chosen path (or null). */
export async function pickFolder(): Promise<string | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<string | null>("pick_folder");
  } catch {
    return null;
  }
}

/** Open a folder in the system file manager. */
export async function openFolder(path: string): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("open_folder", { path });
  } catch {
    /* ignore */
  }
}

/** Open an external URL (https allowlist enforced in the shell). */
export async function openExternal(url: string): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("open_external", { url });
  } catch {
    /* ignore */
  }
}

export async function openLicense(): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("open_license");
  } catch {
    /* ignore */
  }
}

export async function openNotices(): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("open_notices");
  } catch {
    /* ignore */
  }
}

export async function openSource(): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("open_source");
  } catch {
    /* ignore */
  }
}
