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
 * I6-A11Y-01: axe scans of all six reachable screens.
 * Walks the hermetic introduction -> configuration -> new-run -> results ->
 * settings -> about journey and scans each stable screen.
 */
test("all six screens have no serious/critical axe violations", async ({ page }) => {
  // 1. Introduction (first run).
  await page.goto("/");
  await expect(page.getByText("A free software tool")).toBeVisible();
  await expectCleanA11y(page, "introduction");

  // 2. Configuration.
  await completeFirstRun(page);
  await expectCleanA11y(page, "configuration");

  // Create a hermetic task (empty source orders) and start a run.
  await page.getByLabel("Name").fill("A11y task");
  await page.getByLabel("Keywords").fill("photocatalysis");
  await page.getByRole("button", { name: "Extended" }).click();
  await page.getByRole("button", { name: "Clear Discovery sources" }).click();
  await page.getByRole("button", { name: "Clear Retrieval sources" }).click();
  await page.getByRole("button", { name: "Save" }).click();

  // 3. New run.
  await page.getByRole("button", { name: "New run" }).click();
  await page.getByLabel("Task").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByText(/Run \d+/)).toBeVisible();
  await expectCleanA11y(page, "new-run");

  // 4. Results (retrieved + review queue are united here).
  await page.getByRole("button", { name: "Results" }).click();
  await expect(page.getByText("No articles yet.")).toBeVisible();
  await expect(page.getByText("Review queue is empty.")).toBeVisible();
  await expectCleanA11y(page, "results");

  // 5. Settings.
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Presets" })).toBeVisible();
  await expectCleanA11y(page, "settings");

  // 6. About.
  await page.getByRole("button", { name: "About" }).click();
  await expect(page.getByText("Copyright © 2026 Artem Kosianchuk")).toBeVisible();
  await expectCleanA11y(page, "about");
});


