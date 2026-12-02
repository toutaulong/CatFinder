// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { WsStore, type WsEvent } from "../ws/client";
import { Badge, Button, Card, Spinner } from "../components/ui";
import { copyForErrorCode } from "../lib/errorCopy";
import { stageLabel } from "./stages";

export interface RunMonitorPageProps {
  runId: number;
  taskId: number;
  onReview?: () => void;
  onFinished?: () => void;
}

type Counters = {
  discovered: number;
  scored: number;
  downloaded: number;
  failed: number;
  blocked: number;
};
type SourceStatus = { source_id: string; state: string; message?: string | null };

const MAX_RECONNECT_ATTEMPTS = 5;

export function RunMonitorPage({ runId, taskId, onReview, onFinished }: RunMonitorPageProps) {
  const onFinishedRef = useRef(onFinished);
  useEffect(() => {
    onFinishedRef.current = onFinished;
  });
  const [run, setRun] = useState<Schemas["RunResponse"] | null>(null);
  const [task, setTask] = useState<Schemas["TaskResponse"] | null>(null);
  const [counters, setCounters] = useState<Counters>({
    discovered: 0,
    scored: 0,
    downloaded: 0,
    failed: 0,
    blocked: 0,
  });
  const [stages, setStages] = useState<string[]>([]);
  const [logLines, setLogLines] = useState<string[]>([]);
  const [sources, setSources] = useState<SourceStatus[]>([]);
  const [needsYou, setNeedsYou] = useState(0);
  const [logFilter, setLogFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);

  const attempts = counters.downloaded + counters.failed + counters.blocked;
  const limitCount = task?.config.limit_count ?? null;
  const terminalStatus =
    run != null && ["finished", "cancelled", "crashed", "failed"].includes(run.status);
  const done =
    terminalStatus ||
    (limitCount != null && limitCount > 0 && counters.downloaded >= limitCount);

  const running = attempts > 0 && !done;

  useEffect(() => {
    let active = true;
    let ws: WsStore | null = null;
    let off: (() => void) | null = null;
    let reconnectAttempts = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const terminal = (status: string) =>
      ["finished", "cancelled", "crashed", "failed"].includes(status);

    const applyEvent = (event: WsEvent) => {
      switch (event.type) {
        case "run_progress": {
          const label = stageLabel(event.payload.stage);
          setStages((prev) => (label && !prev.includes(label) ? [...prev, label] : prev));
          setCounters(event.payload.counters);
          break;
        }
        case "source_status":
          setSources((prev) => {
            const next = prev.filter((s) => s.source_id !== event.payload.source_id);
            return [
              ...next,
              {
                source_id: event.payload.source_id,
                state: event.payload.state,
                message: event.payload.message ?? null,
              },
            ];
          });
          break;
        case "queue_changed":
          setNeedsYou(event.payload.remaining_count);
          break;
        case "log_line":
          setLogLines((prev) => [...prev, event.payload.message].slice(-200));
          break;
        case "error": {
          const copy = copyForErrorCode(event.payload.error.code);
          setLogLines((prev) =>
            [...prev, `${copy.sentence} ${copy.nextAction}`].slice(-200),
          );
          break;
        }
        case "run_finished":
          setRun((prev) => (prev ? { ...prev, status: event.payload.state } : prev));
          // Notify the parent so the active run is cleared (and the shell's
          // active_run flag is released).
          onFinishedRef.current?.();
          break;
        default:
          break;
      }
    };

    const connect = () => {
      ws?.close();
      off?.();
      ws = new WsStore();
      let applied = 0;
      off = ws.onChange(() => {
        // Apply only newly received events, not the full accumulated history.
        const events = ws?.getEvents() ?? [];
        events.slice(applied).forEach(applyEvent);
        applied = events.length;
      });
      api
        .getSnapshot(runId)
        .then((s) => {
          if (!active) return;
          setRun(s.run);
          setCounters(s.run.counters);
          setLogLines(s.log_entries.map((e) => e.message).slice(-200));
          // An already-terminal snapshot never replays run_finished, so clear
          // the parent's active run here directly.
          if (terminal(s.run.status)) {
            onFinishedRef.current?.();
            return;
          }
          ws?.subscribe(
            runId,
            s.last_seq,
            () => {
              reconnectAttempts = 0;
              connect();
            },
            () => {
              if (!active || terminal(s.run.status)) return;
              if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
                setError("Connection lost. Reload to resume monitoring.");
                return;
              }
              reconnectAttempts += 1;
              const delay = Math.min(1000 * 2 ** (reconnectAttempts - 1), 15000);
              reconnectTimer = setTimeout(connect, delay);
            },
            () => {
              reconnectAttempts = 0;
              connect();
            },
          );
        })
        .catch((e: Error) =>
          active && setError(e instanceof ApiError ? e.message : String(e)),
        );
    };

    api.getTask(taskId).then((t) => active && setTask(t)).catch(() => undefined);
    api
      .getSourcesStatus()
      .then((s) => active && setSources(s.sources))
      .catch(() => undefined);
    api
      .listReview(taskId)
      .then((r) => active && setNeedsYou(r.meta.total_items))
      .catch(() => undefined);

    connect();

    return () => {
      active = false;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      off?.();
      ws?.close();
    };
  }, [runId, taskId]);

  // Tick the timer once per second while the run is active.
  useEffect(() => {
    if (!running) return;
    if (startedAtRef.current === null) {
      startedAtRef.current = Date.now();
    }
    const id = setInterval(() => {
      if (startedAtRef.current !== null) {
        setElapsedMs(Date.now() - startedAtRef.current);
      }
    }, 1000);
    return () => clearInterval(id);
  }, [running]);

  if (error) return <Card><p className="text-red-700">{error}</p></Card>;
  if (!run) return <Spinner label="Loading run…" />;

  const filteredLog = logLines.filter(
    (line) => !logFilter || line.toLowerCase().includes(logFilter.toLowerCase()),
  );

  const delay = task?.config.delay_ms ?? 0;
  const storage = task?.config.storage_mode ?? "link";

  return (
    <Card title={`Run ${runId}`}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Badge tone={run.status === "finished" ? "green" : "blue"}>{run.status}</Badge>
        {stages.map((s) => (
          <Badge key={s}>{s}</Badge>
        ))}
      </div>

      <dl className="mb-3 grid grid-cols-6 gap-2 text-sm">
        <div><dt className="text-gold-text">Discovered</dt><dd>{counters.discovered}</dd></div>
        <div><dt className="text-gold-text">Scored</dt><dd>{counters.scored}</dd></div>
        <div><dt className="text-gold-text">Downloaded</dt><dd>{counters.downloaded}</dd></div>
        <div><dt className="text-gold-text">Failed</dt><dd>{counters.failed}</dd></div>
        <div><dt className="text-gold-text">Blocked</dt><dd>{counters.blocked}</dd></div>
        <div><dt className="text-gold-text">Needs you</dt><dd>{needsYou}</dd></div>
      </dl>

      <dl className="mb-3 flex gap-6 text-sm">
        <div><dt className="text-gold-text">Storage</dt><dd>{storage}</dd></div>
        <div><dt className="text-gold-text">Delay</dt><dd>{delay} ms</dd></div>
        <div>
          <dt className="text-gold-text">Estimate</dt>
          <dd>
            {estimateLabel(
              limitCount,
              delay,
              counters.discovered,
              counters.downloaded,
              counters.failed,
              counters.blocked,
            )}
          </dd>
        </div>
        <div>
          <dt className="text-gold-text">Timer</dt>
          <dd className={done ? "text-success" : "text-body"}>
            {attempts > 0 ? formatDuration(elapsedMs) : "00:00:00"}
          </dd>
        </div>
      </dl>

      <div className="mb-3">
        <span className="text-sm text-gold-text">Sources</span>
        <div className="mt-1 flex flex-wrap gap-1">
          {sources.map((s) => (
            <Badge key={s.source_id} tone={s.state === "reachable" ? "green" : "amber"}>
              {s.source_id}: {s.state}
              {s.message ? ` — ${s.message}` : ""}
            </Badge>
          ))}
        </div>
      </div>

      <div className="mb-3 flex gap-2">
        <Button variant="secondary" onClick={() => void api.pauseRun(runId).then(setRun)}>
          Pause
        </Button>
        <Button variant="danger" onClick={() => void api.cancelRun(runId).then(setRun)}>
          Cancel
        </Button>
        <Button variant="secondary" onClick={() => void api.resumeRun(runId).then(setRun)}>
          Resume
        </Button>
        {onReview ? (
          <Button variant="secondary" onClick={onReview}>
            Review queue ({needsYou})
          </Button>
        ) : null}
      </div>

      <label className="mb-2 block text-sm">
        Filter log
        <input
          className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
          value={logFilter}
          onChange={(e) => setLogFilter(e.target.value)}
        />
      </label>
      <pre className="max-h-64 overflow-auto rounded bg-panel p-3 text-xs text-body">
        {filteredLog.length === 0 ? "No log entries yet." : filteredLog.join("\n")}
      </pre>
    </Card>
  );
}

function estimateLabel(
  limitCount: number | null,
  delayMs: number,
  discovered: number,
  downloaded: number,
  failed: number,
  blocked: number,
): string {
  const secondsPerArticle = Math.max(delayMs, 1000) / 1000;
  if (limitCount == null || limitCount <= 0) {
    // Unlimited target: all discovered articles × delay.
    if (discovered === 0) return "—";
    return `~${Math.ceil(discovered * secondsPerArticle)}s`;
  }
  const attempts = downloaded + failed + blocked;
  const p = attempts <= 10 ? 0.3 : (0.3 + downloaded / attempts) / 2;
  return `~${Math.ceil((limitCount * secondsPerArticle) / p)}s`;
}

function formatDuration(ms: number): string {
  const total = Math.floor(ms / 1000);
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(days)}:${pad(hours)}:${pad(minutes)}`;
}


