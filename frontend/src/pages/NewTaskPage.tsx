// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useId, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { Button, Card, ErrorBanner } from "../components/ui";

export interface NewTaskPageProps {
  onCreated: (taskId: number) => void;
}

const DISCOVERY_DEFAULT = ["openalex", "crossref", "core", "europepmc", "doaj"];
const RETRIEVAL_DEFAULT = ["unpaywall", "crossref", "core", "europepmc", "pmc", "springer_oa", "elsevier", "mdpi", "openaire", "preprints", "publisher_http"];

export function NewTaskPage({ onCreated }: NewTaskPageProps) {
  const [name, setName] = useState("");
  const [profile, setProfile] = useState("literature_archive");
  const [keywords, setKeywords] = useState("");
  const [oaOnly, setOaOnly] = useState(true);
  const [excludeDatasets, setExcludeDatasets] = useState(true);
  const [discovery, setDiscovery] = useState<string[]>(DISCOVERY_DEFAULT);
  const [retrieval, setRetrieval] = useState<string[]>(RETRIEVAL_DEFAULT);
  const [weightAge, setWeightAge] = useState("0.34");
  const [ignoreAge, setIgnoreAge] = useState(false);
  const [weightMetric, setWeightMetric] = useState("0.28");
  const [ignoreMetric, setIgnoreMetric] = useState(false);
  const [weightCitations, setWeightCitations] = useState("0.19");
  const [ignoreCitations, setIgnoreCitations] = useState(false);
  const [delayMs, setDelayMs] = useState("5000");
  const [limitCount, setLimitCount] = useState("");
  const [datasetExport, setDatasetExport] = useState(false);
  const [exportScope, setExportScope] = useState("downloaded");
  const [scoreThreshold, setScoreThreshold] = useState("");
  const [doiList, setDoiList] = useState("");
  const [storageMode, setStorageMode] = useState("link");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function weight(value: string, ignore: boolean): number | null {
    if (ignore) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function buildScope(): string {
    if (!datasetExport) return "downloaded";
    if (exportScope === "score") return `score:${scoreThreshold || "0"}`;
    if (exportScope === "doi") return `doi:${doiList}`;
    return exportScope;
  }

  async function submit() {
    setBusy(true);
    setError(null);
    const terms = keywords
      .split(/[\n,;]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    const body: Schemas["TaskCreate"] = {
      name,
      config: {
        profile,
        keyword_groups: terms.length
          ? [
              {
                operator: "and",
                field: "title_abstract",
                terms,
                oa_only: oaOnly,
                ...(excludeDatasets ? { work_types: ["article", "preprint"] } : {}),
              },
            ]
          : [],
        discovery_source_order: discovery,
        retrieval_source_order: retrieval,
        weight_age: weight(weightAge, ignoreAge),
        weight_metric: weight(weightMetric, ignoreMetric),
        weight_citations: weight(weightCitations, ignoreCitations),
        delay_ms: Number(delayMs) || 0,
        limit_count: limitCount.trim() ? Number(limitCount) : null,
        dataset_export: datasetExport,
        export_scope: buildScope(),
        storage_mode: storageMode as "link" | "copy" | "move",
      },
    };
    try {
      const task = await api.createTask(body);
      onCreated(task.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="New task">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
        className="space-y-3"
      >
        <label className="block text-sm">
          Task name
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
        </label>
        <label className="block text-sm">
          Profile
          <select
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
            value={profile}
            onChange={(e) => setProfile(e.target.value)}
          >
            <option value="literature_archive">Literature archive</option>
            <option value="dataset_for_extraction">Dataset for extraction</option>
          </select>
        </label>

        <label className="block text-sm">
          Keywords (one per line, or comma-separated)
          <textarea
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            rows={3}
          />
        </label>

        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={oaOnly} onChange={(e) => setOaOnly(e.target.checked)} />
          Open-access only
        </label>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={excludeDatasets}
            onChange={(e) => setExcludeDatasets(e.target.checked)}
          />
          Exclude datasets (articles & preprints only)
        </label>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <span className="text-sm">Discovery source order (drag to reorder)</span>
            <ReorderableList
              items={discovery}
              onChange={setDiscovery}
              label="Discovery sources"
              defaults={DISCOVERY_DEFAULT}
              available={DISCOVERY_DEFAULT}
            />
          </div>
          <div>
            <span className="text-sm">Retrieval source order (drag to reorder)</span>
            <ReorderableList
              items={retrieval}
              onChange={setRetrieval}
              label="Retrieval sources"
              defaults={RETRIEVAL_DEFAULT}
              available={RETRIEVAL_DEFAULT}
            />
          </div>
        </div>

        <div className="grid grid-cols-3 gap-4 text-sm">
          <WeightInput label="Weight — age" value={weightAge} onChange={setWeightAge} ignore={ignoreAge} onIgnore={setIgnoreAge} />
          <WeightInput label="Weight — metric" value={weightMetric} onChange={setWeightMetric} ignore={ignoreMetric} onIgnore={setIgnoreMetric} />
          <WeightInput label="Weight — citations" value={weightCitations} onChange={setWeightCitations} ignore={ignoreCitations} onIgnore={setIgnoreCitations} />
        </div>

        <div className="grid grid-cols-2 gap-4 text-sm">
          <label className="block">
            Delay (ms)
            <input
              className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
              type="number"
              value={delayMs}
              onChange={(e) => setDelayMs(e.target.value)}
            />
          </label>
          <label className="block">
            Limit (articles)
            <input
              className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
              type="number"
              value={limitCount}
              onChange={(e) => setLimitCount(e.target.value)}
            />
          </label>
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={datasetExport}
            onChange={(e) => setDatasetExport(e.target.checked)}
          />
          Export dataset
        </label>

        {datasetExport ? (
          <div className="grid grid-cols-2 gap-4 text-sm">
            <label className="block">
              Export scope
              <select
                className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
                value={exportScope}
                onChange={(e) => setExportScope(e.target.value)}
              >
                <option value="downloaded">Downloaded</option>
                <option value="with_si">With supporting information</option>
                <option value="score">Score threshold</option>
                <option value="doi">DOI list</option>
              </select>
            </label>
            {exportScope === "score" ? (
              <label className="block">
                Score threshold
                <input
                  className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
                  value={scoreThreshold}
                  onChange={(e) => setScoreThreshold(e.target.value)}
                />
              </label>
            ) : null}
            {exportScope === "doi" ? (
              <label className="block col-span-2">
                DOIs (comma-separated)
                <input
                  className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
                  value={doiList}
                  onChange={(e) => setDoiList(e.target.value)}
                />
              </label>
            ) : null}
          </div>
        ) : null}

        <label className="block text-sm">
          Storage mode
          <select
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
            value={storageMode}
            onChange={(e) => setStorageMode(e.target.value)}
          >
            <option value="link">Link (hardlink)</option>
            <option value="copy">Copy</option>
            <option value="move">Move</option>
          </select>
        </label>

        {error ? <ErrorBanner message={error} /> : null}
        <Button type="submit" disabled={busy || !name.trim()}>
          {busy ? "Creating…" : "Create task"}
        </Button>
      </form>
    </Card>
  );
}

function WeightInput({
  label,
  value,
  onChange,
  ignore,
  onIgnore,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  ignore: boolean;
  onIgnore: (v: boolean) => void;
}) {
  const inputId = useId();
  const ignoreId = useId();
  return (
    <div className="block">
      <label htmlFor={inputId} className="block text-sm">
        {label}
      </label>
      <input
        id={inputId}
        className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-sm"
        type="number"
        step="0.01"
        disabled={ignore}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <label htmlFor={ignoreId} className="mt-1 flex items-center gap-1 text-xs">
        <input
          id={ignoreId}
          type="checkbox"
          checked={ignore}
          onChange={(e) => onIgnore(e.target.checked)}
        />
        ignore
      </label>
    </div>
  );
}

function ReorderableList({
  items,
  onChange,
  label,
  defaults = [],
  available = [],
}: {
  items: string[];
  onChange: (items: string[]) => void;
  label: string;
  defaults?: string[];
  available?: string[];
}) {
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [addValue, setAddValue] = useState("");

  function move(index: number, delta: number) {
    const target = index + delta;
    if (target < 0 || target >= items.length) return;
    const next = [...items];
    const [moved] = next.splice(index, 1);
    next.splice(target, 0, moved);
    onChange(next);
  }

  function drop(target: number) {
    if (dragIndex === null || dragIndex === target) {
      setDragIndex(null);
      return;
    }
    const next = [...items];
    const [moved] = next.splice(dragIndex, 1);
    next.splice(target, 0, moved);
    onChange(next);
    setDragIndex(null);
  }

  return (
    <div className="mt-1">
      <ul className="space-y-1">
        {items.map((item, i) => (
          <li
            key={item}
            draggable
            onDragStart={() => setDragIndex(i)}
            onDragOver={(e) => e.preventDefault()}
            onDrop={() => drop(i)}
            className="flex items-center gap-1 rounded border border-rule bg-panel px-2 py-1 text-sm"
          >
            <span className="flex-1">
              {i + 1}. {item}
            </span>
            <button
              type="button"
              className="rounded border border-functional-gold px-1 text-xs text-body"
              onClick={() => move(i, -1)}
              aria-label={`Move ${item} up`}
              disabled={i === 0}
            >
              ↑
            </button>
            <button
              type="button"
              className="rounded border border-functional-gold px-1 text-xs text-body"
              onClick={() => move(i, 1)}
              aria-label={`Move ${item} down`}
              disabled={i === items.length - 1}
            >
              ↓
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        {available.filter((s) => !items.includes(s)).length > 0 ? (
          <>
            <select
              className="rounded border border-functional-gold bg-panel px-2 py-1 text-xs"
              value={addValue}
              onChange={(e) => setAddValue(e.target.value)}
              aria-label={`Add ${label}`}
            >
              <option value="">Add source…</option>
              {available.filter((s) => !items.includes(s)).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="rounded border border-functional-gold px-2 py-1 text-xs text-body"
              onClick={() => {
                if (addValue && !items.includes(addValue)) {
                  onChange([...items, addValue]);
                  setAddValue("");
                }
              }}
              disabled={!addValue}
            >
              Add
            </button>
          </>
        ) : null}
        {defaults.length > 0 ? (
          <button
            type="button"
            className="text-xs text-gold-text underline"
            onClick={() => onChange([...defaults])}
          >
            Restore defaults
          </button>
        ) : null}
        {items.length > 0 ? (
          <button
            type="button"
            className="text-xs text-gold-text underline"
            onClick={() => onChange([])}
            aria-label={`Clear ${label}`}
          >
            Clear all
          </button>
        ) : (
          <span className="text-xs text-gold-text">No sources selected.</span>
        )}
      </div>
    </div>
  );
}
