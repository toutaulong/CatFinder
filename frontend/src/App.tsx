// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { api, type Schemas } from "./api/client";
import { Header } from "./components/Header";
import { Button, Card, Spinner } from "./components/ui";
import { initRuntime, isReady } from "./runtime";
import { buildIdentity, getStartupError, restart, setActiveRun, setPreventSleep } from "./runtime/tauri";
import { openLicense, openNotices, openSource } from "./lib/open";
import { FirstRunPage } from "./pages/FirstRunPage";
import { NewTaskPage } from "./pages/NewTaskPage";
import { RunMonitorPage } from "./pages/RunMonitorPage";
import { ResultsPage } from "./pages/ResultsPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { SettingsPage } from "./pages/SettingsPage";
import { AboutPage, type BuildInfo } from "./pages/AboutPage";

type Screen =
  | "first-run"
  | "new-task"
  | "run-monitor"
  | "results"
  | "review"
  | "settings"
  | "about";

const NAV: { key: Screen; label: string }[] = [
  { key: "new-task", label: "New task" },
  { key: "run-monitor", label: "Run" },
  { key: "results", label: "Results" },
  { key: "review", label: "Review" },
  { key: "settings", label: "Settings" },
  { key: "about", label: "About" },
];

const BUILD: BuildInfo = {
  version: "0.1.10",
  build: "Development build",
  commit: "Not available",
  api_version: "1",
  schema_version: "3",
  licence: "GPL-3.0-or-later",
};

export function App() {
  const [screen, setScreen] = useState<Screen>("first-run");
  const [taskId, setTaskId] = useState<number | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [runActive, setRunActive] = useState(false);
  const [tasks, setTasks] = useState<{ id: number; name: string }[]>([]);
  const [ready, setReady] = useState(false);
  const [checking, setChecking] = useState(true);
  const [startupError, setStartupError] = useState<string | null>(null);
  const [backendLost, setBackendLost] = useState(false);
  const [build, setBuild] = useState<BuildInfo>(BUILD);

  function refreshTasks() {
    api
      .listTasks()
      .then((d) => setTasks(d.items.map((t) => ({ id: t.id, name: t.name }))))
      .catch(() => undefined);
  }

  useEffect(() => {
    void initRuntime().then(() => setReady(true));
    // Surface a fatal shell startup error instead of an indefinite spinner.
    void getStartupError().then((err) => setStartupError(err));
  }, []);

  // Surface unexpected sidecar/backend loss as a recovery card.
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    void listen("backend-lost", () => setBackendLost(true)).then((fn) => {
      unlisten = fn;
    });
    return () => unlisten?.();
  }, []);

  useEffect(() => {
    if (!ready || !isReady()) return;
    refreshTasks();
    // Skip the first-run screen once the user has configured a real contact email.
    api
      .getSettings()
      .then((s) => {
        void setPreventSleep(s.prevent_sleep);
        if (s.configured) setScreen("new-task");
      })
      .catch(() => undefined)
      .finally(() => setChecking(false));
  }, [ready]);

  // Report the active (non-terminal) run to the shell (run-start / finish).
  useEffect(() => {
    void setActiveRun(runActive ? runId : null);
  }, [runId, runActive]);

  // Replace the dev BUILD stub with the real packaged build identity.
  useEffect(() => {
    void buildIdentity().then((id) => {
      if (id) {
        setBuild({
          version: id.version,
          build: "Packaged build",
          commit: id.commit,
          api_version: "1",
          schema_version: id.schema_version,
          licence: "GPL-3.0-or-later",
        });
      }
    });
  }, []);

  return (
    <div className="min-h-screen">
      <Header />
      {startupError ? (
        <main className="mx-auto max-w-3xl p-6">
          <Card title="CatFinder could not start">
            <p className="text-red-700">{startupError}</p>
            <Button onClick={() => void restart()}>Restart</Button>
          </Card>
        </main>
      ) : backendLost ? (
        <main className="mx-auto max-w-3xl p-6">
          <Card title="Backend stopped">
            <p className="text-red-700">The backend process stopped unexpectedly.</p>
            <Button onClick={() => void restart()}>Restart</Button>
          </Card>
        </main>
      ) : !ready || !isReady() || checking ? (
        <main className="mx-auto max-w-3xl p-6">
          <Spinner label="Loading…" />
        </main>
      ) : screen === "first-run" ? (
        <main className="mx-auto max-w-3xl p-6">
          <FirstRunPage
            onStart={() => {
              refreshTasks();
              setScreen("new-task");
            }}
          />
        </main>
      ) : (
        <div className="mx-auto flex max-w-5xl gap-6 p-6">
      <nav className="w-48 shrink-0 space-y-1" aria-label="Primary">
        {NAV.map((item) => (
          <button
            key={item.key}
            className={`block w-full rounded px-3 py-2 text-left text-sm ${
              screen === item.key ? "bg-brand text-white" : "text-body hover:bg-panel"
            }`}
            onClick={() => setScreen(item.key)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      <section className="flex-1">
        {screen === "new-task" ? (
          <NewTaskPage
            onCreated={(id) => {
              setTaskId(id);
              refreshTasks();
            }}
          />
        ) : null}

        {screen === "run-monitor" ? (
          <div className="space-y-4">
            <TaskPicker tasks={tasks} taskId={taskId} onChange={(id) => { setTaskId(id); setRunId(null); setRunActive(false); }} />
            {taskId !== null ? (
              <RunControl
                taskId={taskId}
                runId={runId}
                runActive={runActive}
                onRun={(r) => { setRunId(r); setRunActive(true); }}
              />
            ) : null}
            {runId !== null && taskId !== null ? (
              <RunMonitorPage
                runId={runId}
                taskId={taskId}
                onReview={() => setScreen("review")}
                onFinished={() => setRunActive(false)}
              />
            ) : null}
          </div>
        ) : null}

        {screen === "results" ? (
          <div className="space-y-4">
            <TaskPicker tasks={tasks} taskId={taskId} onChange={(id) => { setTaskId(id); setRunId(null); setRunActive(false); }} />
            {taskId !== null ? <ResultsPage taskId={taskId} /> : null}
          </div>
        ) : null}

        {screen === "review" ? (
          <div className="space-y-4">
            <TaskPicker tasks={tasks} taskId={taskId} onChange={(id) => { setTaskId(id); setRunId(null); setRunActive(false); }} />
            {taskId !== null ? <ReviewQueuePage taskId={taskId} /> : null}
          </div>
        ) : null}

        {screen === "settings" ? <SettingsPage /> : null}
        {screen === "about" ? (
          <AboutPage
            buildInfo={build}
            onViewLicence={() => void openLicense()}
            onViewNotices={() => void openNotices()}
            onViewSource={() => void openSource()}
          />
        ) : null}
      </section>
        </div>
      )}
    </div>
  );
}

function TaskPicker({
  tasks,
  taskId,
  onChange,
}: {
  tasks: { id: number; name: string }[];
  taskId: number | null;
  onChange: (id: number) => void;
}) {
  return (
    <label className="block text-sm">
      Task
      <select
        className="mt-1 block rounded border border-functional-gold bg-panel px-2 py-1.5"
        value={taskId ?? ""}
        onChange={(e) => onChange(Number(e.target.value))}
      >
        <option value="" disabled>
          Select a task
        </option>
        {tasks.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name} (#{t.id})
          </option>
        ))}
      </select>
    </label>
  );
}

function RunControl({
  taskId,
  runId,
  runActive,
  onRun,
}: {
  taskId: number;
  runId: number | null;
  runActive: boolean;
  onRun: (id: number) => void;
}) {
  const [resumable, setResumable] = useState<Schemas["RunResponse"] | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listRuns(taskId)
      .then((d) => {
        if (!active) return;
        const run = d.items.find((r) =>
          ["paused", "cancelled", "crashed"].includes(r.status),
        );
        setResumable(run ?? null);
      })
      .catch(() => {
        if (active) setResumable(null);
      });
    return () => {
      active = false;
    };
  }, [taskId, runId, runActive]);

  function start() {
    void api.startRun(taskId).then((r) => onRun(r.id));
  }

  function resume(id: number) {
    void api.resumeRun(id).then((r) => onRun(r.id));
  }

  if (runId !== null && runActive) {
    return <div className="flex items-center gap-2 text-sm">Watching run #{runId}</div>;
  }

  return (
    <div className="flex items-center gap-2 text-sm">
      {resumable ? (
        <>
          <button
            className="rounded bg-brand px-3 py-1.5 text-white"
            onClick={() => resume(resumable.id)}
          >
            Resume run #{resumable.id}
          </button>
          <button
            className="rounded border border-functional-gold px-3 py-1.5 text-body"
            onClick={start}
          >
            Start new run
          </button>
        </>
      ) : (
        <button className="rounded bg-brand px-3 py-1.5 text-white" onClick={start}>
          Start run
        </button>
      )}
    </div>
  );
}
