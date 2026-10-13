// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { test, expect } from "@playwright/test";

/**
 * I6-CONFIG-01 fresh-install: a user can complete the first-run flow under the
 * approved I6 launch boundary (backend boots with a placeholder contact email).
 * The backend-offline state is covered by the Vitest state matrix, not here.
 */
test("first-run: enter contact email, accept licence, reach New task", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByText("First-run setup")).toBeVisible();
  await expect(page.getByText("Save and continue")).toBeDisabled();

  await page.getByLabel("Contact email").fill("researcher@example.com");
  await page.getByLabel(/I understand the licence and content-rights notice/).check();

  await page.getByRole("button", { name: "Save and continue" }).click();

  // The "New task" heading is unique (the nav button shares the label).
  await expect(page.getByRole("heading", { name: "New task" })).toBeVisible();
});

