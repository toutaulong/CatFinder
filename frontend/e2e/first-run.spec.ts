// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { test, expect } from "@playwright/test";

/**
 * I6-CONFIG-01 fresh-install: a user can complete the first-run flow under the
 * approved I6 launch boundary (backend boots with a placeholder contact email).
 * The backend-offline state is covered by the Vitest state matrix, not here.
 */
test("first-run: enter email, reach Configuration", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByText("A free software tool")).toBeVisible();

  await page.getByLabel("Email").fill("researcher@example.com");
  await page.getByRole("button", { name: "Save credentials" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  // The "Configuration" heading is unique (the nav button shares the label).
  await expect(page.getByRole("heading", { name: "Configuration" })).toBeVisible();
});

