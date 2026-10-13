// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { expect, type Page } from "@playwright/test";

/** Complete first-run so the app transitions to the New task screen. */
export async function completeFirstRun(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByText("First-run setup")).toBeVisible();
  await page.getByLabel("Contact email").fill("researcher@example.com");
  await page.getByLabel(/I understand the licence and content-rights notice/).check();
  await page.getByRole("button", { name: "Save and continue" }).click();
  await expect(page.getByRole("heading", { name: "New task" })).toBeVisible();
}
