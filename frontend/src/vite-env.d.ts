// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

/// <reference types="vite/client" />

declare module "virtual:catfinder-runtime" {
  export const runtime: { authority: string | null; token: string | null };
}
