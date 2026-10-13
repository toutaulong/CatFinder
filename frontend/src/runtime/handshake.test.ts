// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it, vi } from "vitest";
import { validateHandshake, verifyHealth } from "./handshake";

const TOKEN = "a".repeat(43); // >= 32 chars, base64url-safe length

describe("validateHandshake (Vite-bootstrap)", () => {
  it("accepts the exact four-field handshake", () => {
    const result = validateHandshake({
      port: 49152,
      pid: 123,
      token: TOKEN,
      started_at: "2026-01-01T00:00:00Z",
    });
    expect(result).toEqual({ port: 49152, token: TOKEN });
  });

  it("rejects missing fields", () => {
    expect(validateHandshake({ port: 49152, pid: 123, token: TOKEN })).toBeNull();
  });

  it("rejects extra fields", () => {
    expect(
      validateHandshake({
        port: 49152,
        pid: 123,
        token: TOKEN,
        started_at: "2026-01-01T00:00:00Z",
        extra: true,
      }),
    ).toBeNull();
  });

  it("rejects a malformed timestamp", () => {
    expect(
      validateHandshake({
        port: 49152,
        pid: 123,
        token: TOKEN,
        started_at: "2026-01-01T00:00:00",
      }),
    ).toBeNull();
  });

  it("rejects invalid port/pid/token", () => {
    expect(
      validateHandshake({ port: 0, pid: 123, token: TOKEN, started_at: "2026-01-01T00:00:00Z" }),
    ).toBeNull();
    expect(
      validateHandshake({
        port: 49152,
        pid: -1,
        token: TOKEN,
        started_at: "2026-01-01T00:00:00Z",
      }),
    ).toBeNull();
    expect(
      validateHandshake({
        port: 49152,
        pid: 123,
        token: "short",
        started_at: "2026-01-01T00:00:00Z",
      }),
    ).toBeNull();
  });

  it("rejects non-object input", () => {
    expect(validateHandshake(null)).toBeNull();
    expect(validateHandshake("x")).toBeNull();
    expect(validateHandshake(42)).toBeNull();
  });
});

function okHealth(): { ok: boolean; json: () => Promise<unknown> } {
  return {
    ok: true,
    json: async () => ({ status: "ok", api_version: "1", started_at: "2026-01-01T00:00:00Z" }),
  };
}

describe("verifyHealth (Vite-bootstrap)", () => {
  it("accepts an authenticated ok health response", async () => {
    const fetchImpl = vi.fn(async () => okHealth()) as unknown as typeof fetch;
    await expect(verifyHealth("127.0.0.1:49152", "token", fetchImpl)).resolves.toBe(true);
  });

  it("rejects a non-ok status", async () => {
    const fetchImpl = vi.fn(async () => ({ ok: false, json: async () => ({}) })) as unknown as typeof fetch;
    await expect(verifyHealth("127.0.0.1:49152", "token", fetchImpl)).resolves.toBe(false);
  });

  it("rejects a non-ok body", async () => {
    const fetchImpl = vi.fn(async () => ({
      ok: true,
      json: async () => ({ status: "degraded", api_version: "1" }),
    })) as unknown as typeof fetch;
    await expect(verifyHealth("127.0.0.1:49152", "token", fetchImpl)).resolves.toBe(false);
  });

  it("fails closed on a network error", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new Error("backend down");
    }) as unknown as typeof fetch;
    await expect(verifyHealth("127.0.0.1:49152", "token", fetchImpl)).resolves.toBe(false);
  });

  it("sends the bearer token to the exact authority", async () => {
    const fetchImpl = vi.fn(async () => okHealth()) as unknown as typeof fetch;
    await verifyHealth("127.0.0.1:49152", "secret-token", fetchImpl);
    expect(fetchImpl).toHaveBeenCalledWith("http://127.0.0.1:49152/health", {
      headers: { Authorization: "Bearer secret-token" },
    });
  });
});
