// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { isReady } from "../runtime";
import { setOutputRoot as reportOutputRoot } from "../runtime/tauri";
import { Button, Card, ErrorBanner, Spinner } from "../components/ui";

export interface FirstRunPageProps {
  onStart: () => void;
}

const KNOWN_SOURCES = ["openalex", "crossref", "core", "europepmc", "doaj", "unpaywall"];

export function FirstRunPage({ onStart }: FirstRunPageProps) {
  const [backend, setBackend] = useState<"loading" | "ready" | "offline">(() =>
    isReady() ? "loading" : "offline",
  );
  const [email, setEmail] = useState("");
  const [outputRoot, setOutputRoot] = useState("");
  const [coreKey, setCoreKey] = useState("");
  const [openalexKey, setOpenalexKey] = useState("");
  const [springerKey, setSpringerKey] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selfTest, setSelfTest] = useState<Schemas["SourceTestResult"][] | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (!isReady()) return;
    api
      .health()
      .then(() => setBackend("ready"))
      .catch(() => setBackend("offline"));
  }, []);

  async function runSelfTest() {
    setTesting(true);
    setError(null);
    try {
      const res = await api.selfTest(KNOWN_SOURCES);
      setSelfTest(res.results);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setTesting(false);
    }
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      // Keys are omitted when blank (absent = preserve, non-empty = replace).
      const body: Schemas["SettingsPatch"] = {
        contact_email: email.trim(),
        output_root: outputRoot.trim() || null,
      };
      if (coreKey.trim()) body.core_api_key = coreKey.trim();
      if (openalexKey.trim()) body.openalex_api_key = openalexKey.trim();
      if (springerKey.trim()) body.springer_nature_api_key = springerKey.trim();
      await api.patchSettings(body);
      void reportOutputRoot(body.output_root ?? null);
      onStart();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (backend === "loading") return <Spinner label="Checking backend…" />;
  if (backend === "offline")
    return (
      <Card title="CatFinder">
        <ErrorBanner message="The backend is not running. Start the CatFinder backend, then restart Vite." />
        <Button onClick={() => window.location.reload()}>Retry</Button>
      </Card>
    );

  return (
    <Card title="First-run setup">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <label className="block text-sm">
          Contact email
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <span className="mt-1 block text-xs text-gold-text">
            Used for scholarly-service requests (for example Crossref polite-pool contact). It
            is a configuration value and is never shown publicly.
          </span>
        </label>

        <label className="block text-sm">
          Output folder
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            value={outputRoot}
            placeholder="Optional — leave empty for the platform default"
            onChange={(e) => setOutputRoot(e.target.value)}
          />
        </label>

        <label className="block text-sm">
          CORE API key (optional)
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            type="password"
            value={coreKey}
            onChange={(e) => setCoreKey(e.target.value)}
          />
        </label>

        <label className="block text-sm">
          OpenAlex API key (optional, recommended)
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            type="password"
            value={openalexKey}
            onChange={(e) => setOpenalexKey(e.target.value)}
          />
          <span className="mt-1 block text-xs text-gold-text">
            Works without a key at a lower rate budget.
          </span>
        </label>

        <label className="block text-sm">
          Springer Nature API key (optional)
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
            type="password"
            value={springerKey}
            onChange={(e) => setSpringerKey(e.target.value)}
          />
        </label>

        <div>
          <Button type="button" variant="secondary" onClick={() => void runSelfTest()} disabled={testing}>
            {testing ? "Testing…" : "Run network self-test"}
          </Button>
          {selfTest ? (
            <ul className="mt-2 space-y-1 text-sm">
              {selfTest.map((r) => (
                <li key={r.source_id} className="flex justify-between">
                  <span>{r.source_id}</span>
                  <span>{r.state}{r.latency_ms !== null ? ` (${r.latency_ms} ms)` : ""}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        <div className="rounded border border-rule bg-panel p-3 text-xs text-body">
          <p>
            CatFinder is free software and may be redistributed and/or modified under the GNU
            General Public License, version 3 or later. It is provided without warranty, to the
            extent permitted by law.
          </p>
          <p className="mt-1">
            The CatFinder program licence does not license downloaded articles or Supporting
            Information. Those files remain under their original terms.
          </p>
        </div>

        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={accepted}
            onChange={(e) => setAccepted(e.target.checked)}
          />
          I understand the licence and content-rights notice.
        </label>

        {error ? <ErrorBanner message={error} /> : null}
        <Button type="submit" disabled={busy || !accepted || !email.trim()}>
          {busy ? "Saving…" : "Save and continue"}
        </Button>
      </form>
    </Card>
  );
}

