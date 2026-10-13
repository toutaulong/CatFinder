// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import logoUrl from "../assets/logo.jpg";

/**
 * Shared header: the approved logo (240 px wide) 16 px above the text wordmark.
 * A missing logo falls back to the wordmark alone (no placeholder).
 */
export function Header() {
  return (
    <header className="border-b border-rule bg-panel px-6 py-3">
      {logoUrl ? (
        <div className="flex flex-col items-start">
          <img src={logoUrl} alt="" width={240} className="h-auto" />
          <h1 className="mt-4 text-lg font-semibold tracking-tight text-body">CatFinder</h1>
        </div>
      ) : (
        <h1 className="text-lg font-semibold tracking-tight text-body">CatFinder</h1>
      )}
    </header>
  );
}
