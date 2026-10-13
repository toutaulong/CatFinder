// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import type { components } from "../types/api";
import { runtimeInfo } from "../runtime";

export type WsEvent = components["schemas"]["WsEventFrame"];
export type WsServerFrame = components["schemas"]["WsServerFrame"];
export type GapDetected = components["schemas"]["WsGapFrame"];

const EVENT_TYPES = new Set([
  "run_progress",
  "article_updated",
  "source_status",
  "log_line",
  "queue_changed",
  "run_finished",
  "error",
]);

export function isWsEvent(frame: WsServerFrame): frame is WsEvent {
  return EVENT_TYPES.has(frame.type);
}

const SUBPROTOCOL = "catfinder.v1";

export class WsClient {
  private socket: WebSocket | null = null;
  private listeners = new Set<(event: WsEvent) => void>();
  private onGap: ((gap: GapDetected) => void) | null = null;
  private onClose: (() => void) | null = null;
  private closed = false;

  onEvent(listener: (event: WsEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  onGapDetected(listener: (gap: GapDetected) => void): () => void {
    this.onGap = listener;
    return () => {
      this.onGap = null;
    };
  }

  onUnexpectedClose(listener: () => void): () => void {
    this.onClose = listener;
    return () => {
      this.onClose = null;
    };
  }

  connect(runId: number, afterSeq = 0): Promise<void> {
    return new Promise((resolve, reject) => {
      const authority = runtimeInfo.authority ?? "127.0.0.1:0";
      const socket = new WebSocket(`ws://${authority}/ws`, SUBPROTOCOL);
      this.socket = socket;
      this.closed = false;

      socket.onopen = () => {
        socket.send(
          JSON.stringify({ type: "auth", protocol_version: 1, token: runtimeInfo.token ?? "" }),
        );
      };

      socket.onmessage = (message) => {
        const frame = JSON.parse(message.data as string) as WsServerFrame;
        if (frame.type === "auth_ok") {
          socket.send(
            JSON.stringify({ type: "subscribe_run", run_id: runId, after_seq: afterSeq }),
          );
          return;
        }
        if (frame.type === "subscribed") {
          resolve();
          return;
        }
        if (frame.type === "gap_detected") {
          this.onGap?.(frame);
          return;
        }
        if (isWsEvent(frame)) {
          this.listeners.forEach((listener) => listener(frame));
        }
      };

      socket.onerror = () => {
        if (!this.closed) reject(new Error("websocket error"));
      };
      socket.onclose = () => {
        const unexpected = !this.closed;
        this.closed = true;
        if (unexpected) this.onClose?.();
      };
    });
  }

  close(): void {
    this.closed = true;
    this.socket?.close(1000);
    this.socket = null;
  }
}

export class WsStore {
  private client: WsClient | null = null;
  private events: WsEvent[] = [];
  private runId = 0;
  private lastSeq = 0;
  private subscribers = new Set<() => void>();

  subscribe(
    runId: number,
    afterSeq = 0,
    onGap?: (gap: GapDetected) => void,
    onClose?: () => void,
    onSequenceGap?: (expected: number, received: number) => void,
  ): void {
    this.runId = runId;
    this.lastSeq = afterSeq;
    this.events = [];
    this.client = new WsClient();
    this.client.onEvent((event) => {
      // Ignore events for other runs and duplicate/older sequences.
      if (event.run_id !== this.runId) return;
      if (event.seq <= this.lastSeq) return;
      // A forward jump means events were lost between lastSeq and event.seq.
      // Reconcile via snapshot instead of silently applying a non-contiguous tail.
      if (event.seq > this.lastSeq + 1) {
        onSequenceGap?.(this.lastSeq, event.seq);
        return;
      }
      this.lastSeq = event.seq;
      this.events = [...this.events, event].slice(-1000);
      this.subscribers.forEach((notify) => notify());
    });
    this.client.onGapDetected((gap) => onGap?.(gap));
    this.client.onUnexpectedClose(() => onClose?.());
    void this.client.connect(runId, afterSeq);
  }

  getEvents(): WsEvent[] {
    return this.events;
  }

  onChange(notify: () => void): () => void {
    this.subscribers.add(notify);
    return () => this.subscribers.delete(notify);
  }

  close(): void {
    this.client?.close();
    this.client = null;
  }
}


