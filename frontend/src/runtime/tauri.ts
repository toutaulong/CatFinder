// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { invoke } from "@tauri-apps/api/core";

export interface TauriRuntimeConfig {
  base_url: string;
  token: string;
}

export interface TauriBuildIdentity {
  version: string;
  commit: string;
  schema_version: string;
  archive_version: string;
  scoring_version: string;
}

/** True when running inside the Tauri webview. */
export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/** In-memory runtime delivered by the shell; null outside Tauri. */
export async function getTauriRuntime(): Promise<{ baseUrl: string; token: string } | null> {
  if (!isTauri()) return null;
  try {
    const cfg = await invoke<TauriRuntimeConfig>("runtime_config");
    if (!cfg?.base_url || !cfg?.token) return null;
    return { baseUrl: cfg.base_url, token: cfg.token };
  } catch {
    return null;
  }
}

export async function buildIdentity(): Promise<TauriBuildIdentity | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<TauriBuildIdentity>("build_identity");
  } catch {
    return null;
  }
}

/** Report the current run id to the shell (the sole source of run identity). */
export async function setActiveRun(runId: number | null): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("set_active_run", { runId });
  } catch {
    /* shell not ready yet */
  }
}

/** Report the persisted sleep preference to the shell's poller. */
export async function setPreventSleep(enabled: boolean): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("set_prevent_sleep", { enabled });
  } catch {
    /* shell not ready yet */
  }
}

/** The shell's fatal startup error, if the backend failed to start. */
export async function getStartupError(): Promise<string | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<string | null>("startup_error");
  } catch {
    return null;
  }
}

/** Restart the whole app (re-runs shell setup: sidecar + handshake). */
export async function restart(): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("restart");
  } catch {
    /* ignore */
  }
}

/** Report the persisted output folder to the shell (open-folder containment). */
export async function setOutputRoot(root: string | null): Promise<void> {
  if (!isTauri()) return;
  try {
    await invoke("set_output_root", { root });
  } catch {
    /* shell not ready yet */
  }
}
