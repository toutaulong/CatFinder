// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { beforeEach, describe, expect, it, vi } from "vitest";
import { isWsEvent, WsStore, type WsEvent } from "./client";

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  url: string;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(): void {
    this.onclose?.();
  }
}

function event(seq: number, runId = 1): WsEvent {
  return {
    type: "log_line",
    run_id: runId,
    seq,
    ts: "2026-01-01T00:00:00Z",
    payload: { level: "info", message: `line ${seq}`, timestamp: "2026-01-01T00:00:00Z" },
  };
}

function frame(obj: unknown): { data: string } {
  return { data: JSON.stringify(obj) };
}

function handshake(socket: MockWebSocket, runId: number): void {
  socket.onopen?.();
  socket.onmessage?.(
    frame({
      type: "auth_ok",
      protocol_version: 1,
      connection_id: "c1",
      authenticated_at: "2026-01-01T00:00:00Z",
    }),
  );
  socket.onmessage?.(
    frame({
      type: "subscribed",
      run_id: runId,
      requested_after_seq: 0,
      replay_from_seq: 1,
      replay_through_seq: 0,
    }),
  );
}

function subscribeStore(
  store: WsStore,
  runId: number,
  afterSeq = 0,
): { socket: MockWebSocket; gaps: [number, number][] } {
  const gaps: [number, number][] = [];
  store.subscribe(runId, afterSeq, undefined, undefined, (expected, received) =>
    gaps.push([expected, received]),
  );
  const socket = MockWebSocket.instances[MockWebSocket.instances.length - 1];
  handshake(socket, runId);
  return { socket, gaps };
}

beforeEach(() => {
  MockWebSocket.instances = [];
  vi.stubGlobal("WebSocket", MockWebSocket);
});

describe("WsStore sequence handling", () => {
  it("applies contiguous events in order", () => {
    const store = new WsStore();
    const { socket } = subscribeStore(store, 1);
    socket.onmessage?.(frame(event(1)));
    socket.onmessage?.(frame(event(2)));
    expect(store.getEvents().map((e) => e.seq)).toEqual([1, 2]);
    store.close();
  });

  it("ignores duplicate and older events", () => {
    const store = new WsStore();
    const { socket } = subscribeStore(store, 1);
    socket.onmessage?.(frame(event(1)));
    socket.onmessage?.(frame(event(1)));
    socket.onmessage?.(frame(event(0)));
    expect(store.getEvents().map((e) => e.seq)).toEqual([1]);
    store.close();
  });

  it("ignores events for other runs", () => {
    const store = new WsStore();
    const { socket } = subscribeStore(store, 1);
    socket.onmessage?.(frame(event(1, 2)));
    expect(store.getEvents()).toEqual([]);
    store.close();
  });

  it("detects a forward sequence gap and does not apply it", () => {
    const store = new WsStore();
    const { socket, gaps } = subscribeStore(store, 1);
    socket.onmessage?.(frame(event(1)));
    socket.onmessage?.(frame(event(3)));
    expect(gaps).toEqual([[1, 3]]);
    expect(store.getEvents().map((e) => e.seq)).toEqual([1]);
    store.close();
  });

  it("accepts the first contiguous event after the resume boundary", () => {
    const store = new WsStore();
    const { socket, gaps } = subscribeStore(store, 1, 2);
    socket.onmessage?.(frame(event(3)));
    expect(gaps).toEqual([]);
    expect(store.getEvents().map((e) => e.seq)).toEqual([3]);
    store.close();
  });
});

describe("isWsEvent", () => {
  it("accepts the seven event types and rejects control frames", () => {
    expect(
      isWsEvent({
        type: "run_progress",
        run_id: 1,
        seq: 1,
        ts: "2026-01-01T00:00:00Z",
        payload: {
          state: "running",
          stage: "a",
          counters: { discovered: 0, scored: 0, downloaded: 0, failed: 0, blocked: 0 },
          estimate: { label: "" },
          storage: { mode: "link" },
        },
      }),
    ).toBe(true);
    expect(
      isWsEvent({
        type: "log_line",
        run_id: 1,
        seq: 2,
        ts: "2026-01-01T00:00:00Z",
        payload: { level: "info", message: "x", timestamp: "2026-01-01T00:00:00Z" },
      }),
    ).toBe(true);
    expect(
      isWsEvent({
        type: "subscribed",
        run_id: 1,
        requested_after_seq: 1,
        replay_from_seq: 2,
        replay_through_seq: 2,
      }),
    ).toBe(false);
    expect(
      isWsEvent({
        type: "gap_detected",
        run_id: 1,
        requested_after_seq: 1,
        earliest_available_seq: 2,
        current_seq: 3,
      }),
    ).toBe(false);
  });
});


