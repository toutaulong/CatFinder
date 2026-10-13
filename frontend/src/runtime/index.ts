// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { runtime } from "virtual:catfinder-runtime";
import { getTauriRuntime, isTauri } from "./tauri";

export interface RuntimeInfo {
  authority: string | null;
  token: string | null;
}

export const runtimeInfo: RuntimeInfo = runtime;

export function setRuntime(authority: string | null, token: string | null): void {
  runtimeInfo.authority = authority;
  runtimeInfo.token = token;
}

export function isReady(): boolean {
  return runtimeInfo.authority !== null && runtimeInfo.token !== null;
}

/** Load the runtime from the Tauri shell when packaged (no-op under Vite). */
export async function initRuntime(): Promise<void> {
  if (!isTauri()) return;
  const cfg = await getTauriRuntime();
  if (cfg) {
    setRuntime(cfg.baseUrl.replace(/^https?:\/\//, ""), cfg.token);
  }
}