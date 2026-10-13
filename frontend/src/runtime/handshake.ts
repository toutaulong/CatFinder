// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

export const HANDSHAKE_FIELDS = ["port", "pid", "token", "started_at"] as const;

export interface ValidHandshake {
  port: number;
  token: string;
}

/** Validate the exact four-field handshake; unknown/missing/invalid fields fail closed. */
export function validateHandshake(data: unknown): ValidHandshake | null {
  if (typeof data !== "object" || data === null) return null;
  const record = data as Record<string, unknown>;
  if (Object.keys(record).length !== HANDSHAKE_FIELDS.length) return null;
  for (const field of HANDSHAKE_FIELDS) {
    if (!(field in record)) return null;
  }
  if (typeof record.port !== "number" || record.port < 1 || record.port > 65535) return null;
  if (typeof record.pid !== "number" || record.pid <= 0) return null;
  if (typeof record.token !== "string" || record.token.length < 32) return null;
  if (typeof record.started_at !== "string" || !record.started_at.endsWith("Z")) return null;
  return { port: record.port, token: record.token };
}

/**
 * Verify the backend is reachable and the handshake token authenticates against
 * the typed /health endpoint. Fails closed: any network/parse/status failure
 * returns false so the runtime is never exposed on an unverified backend.
 */
export async function verifyHealth(
  authority: string,
  token: string,
  fetchImpl: typeof fetch = fetch,
): Promise<boolean> {
  try {
    const response = await fetchImpl(`http://${authority}/health`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) return false;
    const body = (await response.json()) as { status?: unknown; api_version?: unknown };
    return body.status === "ok" && body.api_version === "1";
  } catch {
    return false;
  }
}
