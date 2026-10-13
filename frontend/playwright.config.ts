// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { defineConfig, devices } from "@playwright/test";

/**
 * Iteration 6 browser suite.
 *
 * The single webServer command starts an isolated backend + Vite that share one
 * runtime directory (see e2e/serve.sh), so the frontend resolves the real
 * handshake token/authority instead of the backend-offline state.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 1, // at most one evidence-collection retry (original failure preserved)
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // exec replaces the sh wrapper so the shell (and its cleanup trap) is the
      // direct child that receives Playwright's termination signal.
      command: "exec bash ./e2e/serve.sh",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
