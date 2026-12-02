// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { homedir } from "node:os";
import { join } from "node:path";
import { readFileSync } from "node:fs";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { validateHandshake, verifyHealth } from "./src/runtime/handshake.ts";

/** Resolve the backend runtime dir the same way the backend's ipc.runtime_dir() does. */
function backendRuntimeDir(): string {
  if (process.env.CATFINDER_RUNTIME_DIR) return process.env.CATFINDER_RUNTIME_DIR;
  if (process.platform === "win32") {
    const base = process.env.APPDATA ?? homedir();
    return join(base, "CatFinder", "runtime");
  }
  const base = process.env.XDG_DATA_HOME ?? join(homedir(), ".local", "share");
  return join(base, "CatFinder", "runtime");
}

/**
 * Expose the in-memory runtime (authority + token) as a virtual module.
 * In production builds no token is emitted: the bundle must be secret-free.
 */
function catfinderRuntime(): Plugin {
  const virtualId = "virtual:catfinder-runtime";
  const resolved = "\0" + virtualId;
  return {
    name: "catfinder-runtime",
    resolveId(id) {
      if (id === virtualId) return resolved;
    },
    async load(id) {
      if (id !== resolved) return;
      let authority: string | null = null;
      let token: string | null = null;
      if (process.env.NODE_ENV !== "production") {
        try {
          const data = JSON.parse(
            readFileSync(join(backendRuntimeDir(), "port.json"), "utf-8"),
          );
          const handshake = validateHandshake(data);
          if (handshake) {
            const candidate = `127.0.0.1:${handshake.port}`;
            // Fail closed: only expose the runtime after an authenticated /health
            // check confirms the backend is reachable with this exact token.
            if (await verifyHealth(candidate, handshake.token)) {
              authority = candidate;
              token = handshake.token;
            }
          }
        } catch {
          /* backend not running yet — the UI shows the disconnected state */
        }
      }
      return `export const runtime = ${JSON.stringify({ authority, token })};\n`;
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), catfinderRuntime()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  build: {
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      input: {
        main: "index.html",
        splash: "splash.html",
      },
    },
  },
});
