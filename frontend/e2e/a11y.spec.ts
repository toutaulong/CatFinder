// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { completeFirstRun } from "./helpers";

async function expectCleanA11y(page: Page, screen: string): Promise<void> {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const serious = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(serious, `${screen} axe violations:\n${JSON.stringify(serious, null, 2)}`).toEqual([]);
}

/**
 * I6-A11Y-01: axe scans of all seven reachable screens.
 * Walks the hermetic first-run -> new-task -> run-monitor -> results -> review ->
 * settings -> about journey and scans each stable screen.
 */
test("all seven screens have no serious/critical axe violations", async ({ page }) => {
  // 1. First-run.
  await page.goto("/");
  await expect(page.getByText("First-run setup")).toBeVisible();
  await expectCleanA11y(page, "first-run");

  // 2. New task.
  await completeFirstRun(page);
  await expectCleanA11y(page, "new-task");

  // Create a hermetic task (empty source orders) and start a run.
  await page.getByLabel("Task name").fill("A11y task");
  await page.getByLabel(/Keywords/).fill("photocatalysis");
  await page.getByRole("button", { name: "Clear Discovery sources" }).click();
  await page.getByRole("button", { name: "Clear Retrieval sources" }).click();
  await page.getByRole("button", { name: "Create task" }).click();

  // 3. Run monitor.
  await page.getByRole("button", { name: "Run" }).click();
  await page.getByLabel("Task").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByText(/Run \d+/)).toBeVisible();
  await expectCleanA11y(page, "run-monitor");

  // 4. Results.
  await page.getByRole("button", { name: "Results" }).click();
  await expect(page.getByText("No articles yet.")).toBeVisible();
  await expectCleanA11y(page, "results");

  // 5. Review.
  await page.getByRole("button", { name: "Review" }).click();
  await expect(page.getByText("Review queue is empty.")).toBeVisible();
  await expectCleanA11y(page, "review");

  // 6. Settings.
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByText("Presets")).toBeVisible();
  await expectCleanA11y(page, "settings");

  // 7. About.
  await page.getByRole("button", { name: "About" }).click();
  await expect(page.getByText("Copyright © 2026 Artem Kosianchuk")).toBeVisible();
  await expectCleanA11y(page, "about");
});


