// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { api, type Schemas } from "./api/client";
import { Button, Card, Spinner } from "./components/ui";
import { initRuntime, isReady } from "./runtime";
import {
  buildIdentity,
  closeWindow,
  getStartupError,
  isFullscreen,
  minimizeWindow,
  restart,
  setActiveRun,
  setPreventSleep,
  toggleFullscreen,
  toggleMaximize,
} from "./runtime/tauri";
import { openFolder, openLicense, openNotices, openSource } from "./lib/open";
import { IntroductionPage } from "./pages/IntroductionPage";
import { ConfigurationPage } from "./pages/ConfigurationPage";
import { RunMonitorPage } from "./pages/RunMonitorPage";
import { ResultsPage } from "./pages/ResultsPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { SettingsPage } from "./pages/SettingsPage";
import { AboutPage, type BuildInfo } from "./pages/AboutPage";

type Screen =
  | "introduction"
  | "configuration"
  | "new-run"
  | "results"
  | "settings"
  | "about";

const NAV: { key: Screen; label: string }[] = [
  { key: "introduction", label: "Introduction" },
  { key: "configuration", label: "Configuration" },
  { key: "new-run", label: "New run" },
  { key: "results", label: "Results" },
  { key: "settings", label: "Settings" },
  { key: "about", label: "About" },
];

const BUILD: BuildInfo = {
  version: "0.1.15",
  build: "Development build",
  commit: "Not available",
  api_version: "1",
  schema_version: "3",
  licence: "GPL-3.0-or-later",
};

export function App() {
  const [screen, setScreen] = useState<Screen>("introduction");
  const [taskId, setTaskId] = useState<number | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [runActive, setRunActive] = useState(false);
  const [tasks, setTasks] = useState<{ id: number; name: string }[]>([]);
  const [bootstrapVersion, setBootstrapVersion] = useState(0);
  const [checking, setChecking] = useState(true);
  const [startupError, setStartupError] = useState<string | null>(null);
  const [backendLost, setBackendLost] = useState(false);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);
  const [build, setBuild] = useState<BuildInfo>(BUILD);
  const [fullscreen, setFullscreen] = useState(false);
  const [displayIntroduction, setDisplayIntroduction] = useState(false);

  function refreshTasks() {
    api
      .listTasks()
      .then((d) => setTasks(d.items.map((t) => ({ id: t.id, name: t.name }))))
      .catch(() => undefined);
  }

  async function viewResultsFolder() {
    if (taskId === null) return;
    try {
      const settings = await api.getSettings();
      const root = settings.output_root;
      if (!root) return;
      void openFolder(`${root.replace(/\/$/, "")}/downloads`);
    } catch {
      /* ignore */
    }
  }

  function retry() {
    setRuntimeError(null);
    setChecking(true);
    setBootstrapVersion((v) => v + 1);
  }

  useEffect(() => {
    let cancelled = false;
    // Safety net: if the runtime never becomes ready (e.g. an IPC hang), show a
    // recoverable error instead of spinning forever.
    const timer = setTimeout(() => {
      if (!isReady()) {
        setRuntimeError("The backend did not respond. Check that it is running, then retry.");
      }
    }, 15000);
    void initRuntime().then(() => {
      if (cancelled) return;
      if (!isReady()) {
        setRuntimeError("The backend is not reachable. Check that it is running, then retry.");
        setChecking(false);
        return;
      }
      setRuntimeError(null);
      refreshTasks();
      void isFullscreen().then(setFullscreen);
      // Skip the first-run screen once the user has configured a real contact email.
      api
        .getSettings()
        .then((s) => {
          void setPreventSleep(s.prevent_sleep);
          setDisplayIntroduction(s.display_introduction);
          if (!s.configured || s.display_introduction) setScreen("introduction");
          else setScreen("configuration");
        })
        .catch(() => undefined)
        .finally(() => setChecking(false));
    });
    // Surface a fatal shell startup error instead of an indefinite spinner.
    void getStartupError().then((err) => setStartupError(err));
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [bootstrapVersion]);

  // F11 toggles fullscreen at runtime; the Settings checkbox controls the default.
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "F11") {
        e.preventDefault();
        void toggleFullscreen().then(setFullscreen);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Surface unexpected sidecar/backend loss as a recovery card.
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    void listen("backend-lost", () => setBackendLost(true)).then((fn) => {
      unlisten = fn;
    });
    return () => unlisten?.();
  }, []);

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
    <div className="flex h-screen w-screen flex-col items-center overflow-hidden bg-surface">
      {fullscreen ? (
        <div className="fixed right-4 top-4 z-50 flex gap-1">
          <button
            className="flex h-7 w-7 items-center justify-center rounded border border-functional-gold text-identity-gold hover:bg-panel"
            onClick={() => void minimizeWindow()}
            aria-label="Minimize"
          >
            —
          </button>
          <button
            className="flex h-7 w-7 items-center justify-center rounded border border-functional-gold text-identity-gold hover:bg-panel"
            onClick={() => void toggleMaximize()}
            aria-label="Maximize"
          >
            □
          </button>
          <button
            className="flex h-7 w-7 items-center justify-center rounded border border-functional-gold text-identity-gold hover:bg-panel"
            onClick={() => void closeWindow()}
            aria-label="Close"
          >
            ×
          </button>
        </div>
      ) : null}

      <header className="flex h-[10vw] w-[80%] shrink-0 items-center justify-center">
        <h1 className="tracking-wide text-white" style={{ fontSize: "min(6vw, 96px)" }}>
          CatFinder
        </h1>
      </header>

      <div className="flex w-full min-h-0 flex-1">
        <nav className="flex w-[10%] shrink-0 flex-col pl-4" aria-label="Primary">
          {NAV.filter((item) => item.key !== "introduction" || displayIntroduction).map((item) => (
            <button
              key={item.key}
              className={`block w-full rounded-l-[15%] border-b border-r border-rule px-3 py-4 text-left text-sm ${
                screen === item.key ? "bg-brand text-surface" : "bg-panel text-body hover:bg-panel-alt"
              }`}
              onClick={() => setScreen(item.key)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <main className="w-[80%] min-h-0 flex-1 overflow-auto p-6">
          {startupError ? (
            <Card title="CatFinder could not start">
              <p className="text-danger">{startupError}</p>
              <Button onClick={() => void restart()}>Restart</Button>
            </Card>
          ) : backendLost ? (
            <Card title="Backend stopped">
              <p className="text-danger">The backend process stopped unexpectedly.</p>
              <Button onClick={() => void restart()}>Restart</Button>
            </Card>
          ) : runtimeError ? (
            <Card title="Backend not reachable">
              <p className="text-danger">{runtimeError}</p>
              <Button onClick={retry}>Retry</Button>
            </Card>
          ) : checking ? (
            <Spinner label="Loading…" />
          ) : screen === "introduction" ? (
            <IntroductionPage version={build.version} onDone={() => setScreen("configuration")} />
          ) : screen === "configuration" ? (
            <ConfigurationPage
              onCreated={(id) => {
                setTaskId(id);
                refreshTasks();
              }}
            />
          ) : screen === "new-run" ? (
            <div className="space-y-4">
              <TaskPicker
                tasks={tasks}
                taskId={taskId}
                onChange={(id) => {
                  setTaskId(id);
                  setRunId(null);
                  setRunActive(false);
                }}
              />
              {taskId !== null ? (
                <RunControl
                  taskId={taskId}
                  runId={runId}
                  runActive={runActive}
                  onRun={(r) => {
                    setRunId(r);
                    setRunActive(true);
                  }}
                />
              ) : null}
              {runId !== null && taskId !== null ? (
                <RunMonitorPage
                  runId={runId}
                  taskId={taskId}
                  onFinished={() => setRunActive(false)}
                />
              ) : null}
            </div>
          ) : screen === "results" ? (
            <div className="space-y-4">
              <div className="flex items-end gap-3">
                <TaskPicker
                  tasks={tasks}
                  taskId={taskId}
                  onChange={(id) => {
                    setTaskId(id);
                    setRunId(null);
                    setRunActive(false);
                  }}
                />
                <Button variant="secondary" disabled={taskId === null} onClick={() => void viewResultsFolder()}>
                  📁 View results
                </Button>
              </div>
              {taskId !== null ? <ResultsPage taskId={taskId} /> : null}
              {taskId !== null ? <ReviewQueuePage taskId={taskId} /> : null}
            </div>
          ) : screen === "settings" ? (
            <SettingsPage
              onFullscreenChange={setFullscreen}
              onDisplayIntroductionChange={setDisplayIntroduction}
            />
          ) : (
            <AboutPage
              buildInfo={build}
              onViewLicence={() => void openLicense()}
              onViewNotices={() => void openNotices()}
              onViewSource={() => void openSource()}
            />
          )}
        </main>

        <div className="w-[10%] shrink-0" />
      </div>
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
            className="rounded bg-brand px-3 py-1.5 text-surface"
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
        <button className="rounded bg-brand px-3 py-1.5 text-surface" onClick={start}>
          Start run
        </button>
      )}
    </div>
  );
}
