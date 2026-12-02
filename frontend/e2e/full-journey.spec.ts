// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { test, expect } from "@playwright/test";
import { completeFirstRun } from "./helpers";

/**
 * I6 full end-to-end journey (hermetic): first-run -> create task -> start/monitor
 * run -> results -> review -> settings -> about.
 *
 * The task is created with empty discovery/retrieval source orders, so the run
 * performs no external scholarly-service I/O. A route guard fails the test on any
 * non-loopback egress.
 */
test("full journey: first-run through every screen", async ({ page }) => {
  // Fail closed on non-loopback egress.
  const outbound: string[] = [];
  await page.route("**/*", (route) => {
    const host = new URL(route.request().url()).hostname;
    if (host !== "127.0.0.1" && host !== "localhost" && host !== "::1") {
      outbound.push(route.request().url());
      void route.abort();
      return;
    }
    void route.continue();
  });

  // 1. Introduction -> Configuration.
  await completeFirstRun(page);

  // 2. Configuration — clear discovery/retrieval sources so the run is hermetic.
  await page.getByLabel("Name").fill("E2E task");
  await page.getByLabel("Keywords").fill("photocatalysis");
  await page.getByRole("button", { name: "Extended" }).click();
  await page.getByRole("button", { name: "Clear Discovery sources" }).click();
  await page.getByRole("button", { name: "Clear Retrieval sources" }).click();
  await page.getByRole("button", { name: "Save" }).click();

  // 3. New run: select the task (index 1 = first non-placeholder option) and start.
  await page.getByRole("button", { name: "New run" }).click();
  await page.getByLabel("Task").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByText(/Run \d+/)).toBeVisible();

  // 4. Results: empty states are explicit (no articles; review queue empty).
  await page.getByRole("button", { name: "Results" }).click();
  await expect(page.getByText("No articles yet.")).toBeVisible();
  await expect(page.getByText("Review queue is empty.")).toBeVisible();

  // 5. Settings: presets section is present.
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Presets" })).toBeVisible();

  // 6. About: exact identity line.
  await page.getByRole("button", { name: "About" }).click();
  await expect(page.getByText("Copyright © 2026 Artem Kosianchuk")).toBeVisible();

  // No non-loopback egress was attempted.
  expect(outbound).toEqual([]);
});


