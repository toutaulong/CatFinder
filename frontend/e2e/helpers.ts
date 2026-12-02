// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { expect, type Page } from "@playwright/test";

/** Complete the Introduction (first run) so the app transitions to Configuration. */
export async function completeFirstRun(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByText("A free software tool")).toBeVisible();
  await page.getByLabel("Email").fill("researcher@example.com");
  await page.getByRole("button", { name: "Save credentials" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Configuration" })).toBeVisible();
}
