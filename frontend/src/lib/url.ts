// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

/** Return the URL only when it is a safe http(s) link; otherwise null (hostile-URL boundary). */
export function safeHttpUrl(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}
