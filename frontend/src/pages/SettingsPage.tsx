// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useRef, useState } from "react";
import { api, ApiError, download } from "../api/client";
import type { Schemas } from "../api/client";
import { pickFolder } from "../lib/open";
import { setFullscreen, setOutputRoot as reportOutputRoot, setPreventSleep } from "../runtime/tauri";
import { Button, Card, ErrorBanner, Spinner } from "../components/ui";

export interface SettingsPageProps {
  onFullscreenChange?: (enabled: boolean) => void;
  onDisplayIntroductionChange?: (enabled: boolean) => void;
}

export function SettingsPage({ onFullscreenChange, onDisplayIntroductionChange }: SettingsPageProps) {
  const [settings, setSettings] = useState<Schemas["SettingsResponse"] | null>(null);
  const [logLevel, setLogLevel] = useState("info");
  const [coreKey, setCoreKey] = useState("");
  const [openalexKey, setOpenalexKey] = useState("");
  const [springerKey, setSpringerKey] = useState("");
  const [elsevierKey, setElsevierKey] = useState("");
  const [email, setEmail] = useState("");
  const [outputRoot, setOutputRoot] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [op, setOp] = useState<string | null>(null);
  const [opState, setOpState] = useState<string | null>(null);
  const [rateLimits, setRateLimits] = useState<Schemas["RateLimitsResponse"] | null>(null);
  const [presets, setPresets] = useState<Schemas["PresetResponse"][]>([]);
  const [newPresetName, setNewPresetName] = useState("");
  const [importResult, setImportResult] = useState<string | null>(null);
  const [logText, setLogText] = useState<string | null>(null);
  const [logLoading, setLogLoading] = useState(false);
  const importInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .getSettings()
      .then((s) => {
        setSettings(s);
        setLogLevel(s.log_level);
        setOutputRoot(s.output_root ?? "");
      })
      .catch((e: Error) => setError(e instanceof ApiError ? e.message : String(e)));
    api.getRateLimits().then(setRateLimits).catch(() => undefined);
    api.listPresets().then((p) => setPresets(p.items)).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!op) return;
    const timer = setInterval(() => {
      void api
        .getOperation(op)
        .then((current) => {
          setOpState(current.state);
          if (["succeeded", "failed", "cancelled"].includes(current.state)) {
            clearInterval(timer);
          }
        })
        .catch((e: Error) => {
          clearInterval(timer);
          setError(e instanceof ApiError ? e.message : String(e));
        });
    }, 1000);
    return () => clearInterval(timer);
  }, [op]);

  if (error) return <ErrorBanner message={error} />;
  if (!settings) return <Spinner label="Loading settings…" />;

  async function patch() {
    setError(null);
    try {
      const next = await api.patchSettings({ log_level: logLevel });
      setSettings(next);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function patchSettingsOnly(body: Schemas["SettingsPatch"]) {
    setError(null);
    try {
      const next = await api.patchSettings(body);
      setSettings(next);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function patchCredential(
    field: "core_api_key" | "openalex_api_key" | "springer_nature_api_key" | "elsevier_api_key",
    value: string | null,
  ) {
    setError(null);
    try {
      const next = await api.patchSettings({ [field]: value });
      setSettings(next);
      if (value === null) {
        if (field === "core_api_key") setCoreKey("");
        if (field === "openalex_api_key") setOpenalexKey("");
        if (field === "springer_nature_api_key") setSpringerKey("");
        if (field === "elsevier_api_key") setElsevierKey("");
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function patchContact() {
    setError(null);
    try {
      await patchSettingsOnly({ contact_email: email.trim() });
      setEmail("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function patchOutput() {
    setError(null);
    try {
      const value = outputRoot.trim() || null;
      await patchSettingsOnly({ output_root: value });
      void reportOutputRoot(value);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function chooseFolder() {
    setError(null);
    const path = await pickFolder();
    if (!path) return;
    setOutputRoot(path);
    try {
      await patchSettingsOnly({ output_root: path });
      void reportOutputRoot(path);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function refreshCatalogue() {
    setError(null);
    setOp(null);
    setOpState(null);
    try {
      const operation = await api.refreshCatalogue();
      setOp(operation.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function importCsv(file: File) {
    setError(null);
    setImportResult(null);
    try {
      const result = await api.importCatalogue(file);
      setImportResult(`Imported ${result.imported}, skipped ${result.skipped}.`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function clonePreset(presetId: number, name: string) {
    setError(null);
    try {
      const created = await api.createPreset({ name, source_preset_id: presetId });
      setPresets((prev) => [...prev, created]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function deletePreset(presetId: number) {
    setError(null);
    try {
      await api.deletePreset(presetId);
      setPresets((prev) => prev.filter((p) => p.id !== presetId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function downloadDiagnostics() {
    setError(null);
    try {
      await download("/diagnostics", "diagnostics.zip");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function loadDiagnosticsLog() {
    setError(null);
    setLogLoading(true);
    try {
      setLogText(await api.getDiagnosticsText());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLogLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card title="Contact & storage">
        <label className="block text-sm">
          Contact email
          <span className="ml-2 text-xs text-body">
            {settings.configured ? "configured" : "not configured"}
          </span>
          <input
            type="email"
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            value={email}
            placeholder="Enter a new email to change it"
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="off"
            aria-label="Contact email"
          />
          <Button variant="secondary" disabled={!email.trim()} onClick={() => void patchContact()}>
            Update email
          </Button>
        </label>
        <label className="mt-3 block text-sm">
          Output folder
          <div className="mt-1 flex gap-2">
            <input
              className="block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
              value={outputRoot}
              placeholder="Optional — platform default"
              onChange={(e) => setOutputRoot(e.target.value)}
              aria-label="Output folder"
            />
            <Button variant="secondary" onClick={() => void chooseFolder()}>
              📁
            </Button>
          </div>
          <Button variant="secondary" onClick={() => void patchOutput()}>
            Update folder
          </Button>
        </label>
      </Card>

      <Card title="Settings">
        <div className="mb-3 space-y-2">
          {(
            [
              ["core_api_key", "CORE API key", coreKey, setCoreKey],
              ["openalex_api_key", "OpenAlex API key", openalexKey, setOpenalexKey],
              ["springer_nature_api_key", "Springer Nature API key", springerKey, setSpringerKey],
              ["elsevier_api_key", "Elsevier ScienceDirect API key", elsevierKey, setElsevierKey],
            ] as const
          ).map(([field, label, value, setValue]) => (
            <label key={field} className="block text-sm">
              <span className="text-gold-text">{label}</span>
              <span className="ml-2 text-xs text-body">
                {settings.credentials_configured[field] ? "configured" : "not set"}
              </span>
              <input
                type="password"
                className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
                placeholder={settings.credentials_configured[field] ? "•••••••• (unchanged)" : "enter key"}
                value={value}
                onChange={(e) => setValue(e.target.value)}
                autoComplete="off"
                aria-label={label}
              />
              <div className="mt-1 flex gap-2">
                <Button
                  variant="secondary"
                  disabled={!value}
                  onClick={() => void patchCredential(field, value)}
                >
                  Update
                </Button>
                {settings.credentials_configured[field] ? (
                  <Button variant="danger" onClick={() => void patchCredential(field, null)}>
                    Remove
                  </Button>
                ) : null}
              </div>
              {field === "elsevier_api_key" ? (
                <p className="mt-1 text-xs text-body">
                  Key is free, but full-text is gated by institutional entitlement.
                </p>
              ) : null}
            </label>
          ))}
        </div>
        <label className="mb-3 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={settings.prevent_sleep}
            onChange={(e) => {
              const enabled = e.target.checked;
              void setPreventSleep(enabled);
              void patchSettingsOnly({ prevent_sleep: enabled });
            }}
            aria-label="Prevent sleep"
          />
          Prevent sleep
        </label>
        <label className="mb-3 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={settings.fullscreen}
            onChange={(e) => {
              const enabled = e.target.checked;
              void setFullscreen(enabled);
              void patchSettingsOnly({ fullscreen: enabled });
              onFullscreenChange?.(enabled);
            }}
            aria-label="Open in fullscreen"
          />
          Open in fullscreen
        </label>
        <label className="mb-3 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={settings.display_introduction}
            onChange={(e) => {
              const enabled = e.target.checked;
              void patchSettingsOnly({ display_introduction: enabled });
              onDisplayIntroductionChange?.(enabled);
            }}
            aria-label="Display Introduction"
          />
          Display Introduction?
        </label>
        <label className="block text-sm">
          Log level
          <select
            className="mt-1 block rounded border border-functional-gold bg-panel px-2 py-1.5"
            value={logLevel}
            onChange={(e) => setLogLevel(e.target.value)}
          >
            <option value="debug">debug</option>
            <option value="info">info</option>
            <option value="warning">warning</option>
            <option value="error">error</option>
          </select>
        </label>
        <div className="mt-3">
          <Button onClick={() => void patch()}>Save settings</Button>
        </div>
      </Card>

      <Card title="Presets">
        <p className="mb-3 text-sm text-body">
          Built-in official presets will appear in the list once they pass a separate scientific
          review. Clone it into a distinctly identified custom preset to edit and reuse your own
          configuration.
        </p>
        <ul className="mb-3 space-y-2">
          {presets.map((preset) => (
            <li
              key={preset.id}
              className="flex items-center justify-between rounded border border-rule p-2 text-sm"
            >
              <span>
                <span className="font-semibold">{preset.name}</span>{" "}
                {preset.is_official ? (
                  <span className="ml-1 text-xs text-gold-text">built-in · disabled</span>
                ) : (
                  <span className="ml-1 text-xs text-gold-text">custom</span>
                )}
              </span>
              <span className="flex gap-2">
                {preset.is_official ? (
                  <Button
                    variant="secondary"
                    disabled={!newPresetName.trim()}
                    onClick={() => void clonePreset(preset.id, newPresetName.trim())}
                  >
                    Clone as custom
                  </Button>
                ) : (
                  <Button variant="danger" onClick={() => void deletePreset(preset.id)}>
                    Delete
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
        <label className="block text-sm">
          Custom preset name (for cloning)
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            value={newPresetName}
            onChange={(e) => setNewPresetName(e.target.value)}
            placeholder="e.g. My photocatalysis preset"
            aria-label="Custom preset name"
          />
        </label>
      </Card>

      <Card title="Catalogue">
        <input
          ref={importInput}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void importCsv(file);
            e.target.value = "";
          }}
        />
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => void refreshCatalogue()}>
            Refresh catalogue
          </Button>
          <Button variant="secondary" onClick={() => importInput.current?.click()}>
            Import CSV
          </Button>
        </div>
        {op ? (
          <p className="mt-2 text-sm text-body">
            Operation: {op}
            {opState ? ` — ${opState}` : ""}
          </p>
        ) : null}
        {importResult ? <p className="mt-2 text-sm text-body">{importResult}</p> : null}
      </Card>

      <Card title="Rate limits">
        {rateLimits ? (
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-rule text-gold-text">
                <th className="py-1">Source</th>
                <th>Min interval</th>
                <th>Max concurrency</th>
              </tr>
            </thead>
            <tbody>
              {rateLimits.sources.map((r) => (
                <tr key={r.source_id} className="border-b border-rule">
                  <td className="py-1">{r.source_id}</td>
                  <td>{r.min_interval_ms} ms</td>
                  <td>{r.max_concurrency}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </Card>

      <Card title="Diagnostics">
        <Button variant="secondary" onClick={() => void downloadDiagnostics()}>
          Download diagnostics
        </Button>
        <div className="mt-2">
          <Button variant="secondary" onClick={() => void loadDiagnosticsLog()}>
            {logLoading ? "Loading…" : logText === null ? "View text log" : "Refresh text log"}
          </Button>
        </div>
        {logText !== null ? (
          <pre className="mt-3 max-h-96 overflow-auto rounded bg-panel p-3 text-xs text-body whitespace-pre-wrap">
            {logText}
          </pre>
        ) : null}
      </Card>
    </div>
  );
}

