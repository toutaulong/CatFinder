// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({
  api: {
    health: vi.fn(() => new Promise(() => {})),
    getTask: vi.fn(() => new Promise(() => {})),
    getSourcesStatus: vi.fn(() => new Promise(() => {})),
    getSnapshot: vi.fn(() => new Promise(() => {})),
    listReview: vi.fn(() => new Promise(() => {})),
    listArticles: vi.fn(() => new Promise(() => {})),
    getSettings: vi.fn(() => new Promise(() => {})),
    getRateLimits: vi.fn(() => new Promise(() => {})),
    listPresets: vi.fn(() => new Promise(() => {})),
    listTasks: vi.fn(() => new Promise(() => {})),
    selfTest: vi.fn(() => new Promise(() => {})),
    patchSettings: vi.fn(() => new Promise(() => {})),
  },
  ApiError: class extends Error {},
  download: vi.fn(),
}));

import { api } from "../api/client";
import { FirstRunPage } from "./FirstRunPage";
import { ResultsPage } from "./ResultsPage";
import { ReviewQueuePage } from "./ReviewQueuePage";
import { RunMonitorPage } from "./RunMonitorPage";
import { SettingsPage } from "./SettingsPage";

vi.mock("../ws/client", () => ({
  WsStore: class {
    subscribe() {}
    onChange() {
      return () => {};
    }
    getEvents() {
      return [];
    }
    close() {}
  },
}));

const PENDING = new Promise<never>(() => {});

function setApi(name: keyof typeof api, impl: () => Promise<unknown>) {
  (api[name] as ReturnType<typeof vi.fn>) = vi.fn(impl);
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("I6-STATE-01: distinct empty/loading/error states per screen", () => {
  it("Results: loading", () => {
    setApi("listArticles", () => PENDING);
    render(<ResultsPage taskId={1} />);
    expect(screen.getByText("Loading results…")).toBeInTheDocument();
  });

  it("Results: empty", async () => {
    setApi("listArticles", () =>
      Promise.resolve({ items: [], meta: { page: 1, page_size: 50, total_items: 0, total_pages: 0 } }),
    );
    render(<ResultsPage taskId={1} />);
    expect(await screen.findByText("No articles yet.")).toBeInTheDocument();
  });

  it("Results: error", async () => {
    setApi("listArticles", () => Promise.reject(new Error("boom")));
    render(<ResultsPage taskId={1} />);
    expect(await screen.findByText(/boom/)).toBeInTheDocument();
  });

  it("Review: loading", () => {
    setApi("listReview", () => PENDING);
    render(<ReviewQueuePage taskId={1} />);
    expect(screen.getByText("Loading review queue…")).toBeInTheDocument();
  });

  it("Review: empty", async () => {
    setApi("listReview", () =>
      Promise.resolve({ items: [], meta: { page: 1, page_size: 50, total_items: 0, total_pages: 0 } }),
    );
    render(<ReviewQueuePage taskId={1} />);
    expect(await screen.findByText("Review queue is empty.")).toBeInTheDocument();
  });

  it("Review: error", async () => {
    setApi("listReview", () => Promise.reject(new Error("boom")));
    render(<ReviewQueuePage taskId={1} />);
    expect(await screen.findByText(/boom/)).toBeInTheDocument();
  });

  it("Settings: loading", () => {
    setApi("getSettings", () => PENDING);
    render(<SettingsPage />);
    expect(screen.getByText("Loading settings…")).toBeInTheDocument();
  });

  it("Settings: error", async () => {
    setApi("getSettings", () => Promise.reject(new Error("boom")));
    render(<SettingsPage />);
    expect(await screen.findByText(/boom/)).toBeInTheDocument();
  });

  it("Run monitor: loading", () => {
    setApi("getSnapshot", () => PENDING);
    render(<RunMonitorPage runId={1} taskId={1} />);
    expect(screen.getByText("Loading run…")).toBeInTheDocument();
  });

  it("Run monitor: error", async () => {
    setApi("getSnapshot", () => Promise.reject(new Error("boom")));
    render(<RunMonitorPage runId={1} taskId={1} />);
    expect(await screen.findByText(/boom/)).toBeInTheDocument();
  });

  it("Run monitor: running state with throttled/blocked source status", async () => {
    setApi("getSnapshot", () =>
      Promise.resolve({
        run: {
          id: 1,
          task_id: 1,
          status: "running",
          stage: "discovery",
          started_at: null,
          finished_at: null,
          stop_reason: null,
          counters: { discovered: 0, scored: 0, downloaded: 0, failed: 0, blocked: 0 },
        },
        last_seq: 0,
        log_entries: [],
      }),
    );
    setApi("getSourcesStatus", () =>
      Promise.resolve({
        sources: [
          { source_id: "openalex", state: "reachable" },
          { source_id: "crossref", state: "blocked" },
        ],
      }),
    );
    setApi("listReview", () =>
      Promise.resolve({ items: [], meta: { total_items: 0 } }),
    );
    render(<RunMonitorPage runId={1} taskId={1} />);
    expect(await screen.findByText("running")).toBeInTheDocument();
    expect(await screen.findByText("crossref: blocked")).toBeInTheDocument();
  });

  it("Run monitor: finished terminal state", async () => {
    setApi("getSnapshot", () =>
      Promise.resolve({
        run: {
          id: 1,
          task_id: 1,
          status: "finished",
          stage: "finalise",
          started_at: null,
          finished_at: null,
          stop_reason: null,
          counters: { discovered: 3, scored: 3, downloaded: 2, failed: 1, blocked: 0 },
        },
        last_seq: 0,
        log_entries: [],
      }),
    );
    render(<RunMonitorPage runId={1} taskId={1} />);
    expect(await screen.findByText("finished")).toBeInTheDocument();
  });

  it("First-run: offline state when the backend is not running", async () => {
    setApi("health", () => Promise.reject(new Error("down")));
    render(<FirstRunPage onStart={() => {}} />);
    expect(await screen.findByText(/The backend is not running/)).toBeInTheDocument();
  });
});

