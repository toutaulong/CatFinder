// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useId, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { Button, Card, ErrorBanner } from "../components/ui";

const DISCOVERY_DEFAULT = ["openalex", "crossref", "core", "europepmc", "doaj"];
const RETRIEVAL_DEFAULT = [
  "unpaywall",
  "crossref",
  "core",
  "europepmc",
  "pmc",
  "springer_oa",
  "elsevier",
  "mdpi",
  "openaire",
  "preprints",
  "publisher_http",
];

export interface ConfigurationPageProps {
  onCreated: (taskId: number) => void;
}

export function ConfigurationPage({ onCreated }: ConfigurationPageProps) {
  const [configs, setConfigs] = useState<{ id: number; name: string }[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [profile, setProfile] = useState("literature_archive");
  const [keywords, setKeywords] = useState("");
  const [limitCount, setLimitCount] = useState("");
  const [showExtended, setShowExtended] = useState(false);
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
  const [datasetExport, setDatasetExport] = useState(false);
  const [exportScope, setExportScope] = useState("downloaded");
  const [scoreThreshold, setScoreThreshold] = useState("");
  const [doiList, setDoiList] = useState("");
  const [storageMode, setStorageMode] = useState("link");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listTasks()
      .then((d) => setConfigs(d.items.map((t) => ({ id: t.id, name: t.name }))))
      .catch(() => undefined);
  }, []);

  function resetToStock() {
    setName("");
    setProfile("literature_archive");
    setKeywords("");
    setLimitCount("");
    setOaOnly(true);
    setExcludeDatasets(true);
    setDiscovery([...DISCOVERY_DEFAULT]);
    setRetrieval([...RETRIEVAL_DEFAULT]);
    setWeightAge("0.34");
    setIgnoreAge(false);
    setWeightMetric("0.28");
    setIgnoreMetric(false);
    setWeightCitations("0.19");
    setIgnoreCitations(false);
    setDelayMs("5000");
    setDatasetExport(false);
    setExportScope("downloaded");
    setScoreThreshold("");
    setDoiList("");
    setStorageMode("link");
    setSaved(false);
  }

  function selectConfig(value: string) {
    setError(null);
    if (!value) {
      setSelectedId(null);
      resetToStock();
      return;
    }
    const id = Number(value);
    setSelectedId(id);
    api
      .getTask(id)
      .then((t) => {
        const c = t.config;
        const group = ((c.keyword_groups ?? [])[0] ?? {}) as {
          terms?: string[];
          oa_only?: boolean;
          work_types?: string[];
        };
        setName(t.name);
        setProfile(c.profile ?? "literature_archive");
        setKeywords(group.terms ? group.terms.join("\n") : "");
        setOaOnly(group.oa_only ?? true);
        const wt = group.work_types ?? null;
        setExcludeDatasets(wt ? wt.includes("article") && wt.includes("preprint") : true);
        setLimitCount(c.limit_count != null ? String(c.limit_count) : "");
        setDiscovery(c.discovery_source_order ?? [...DISCOVERY_DEFAULT]);
        setRetrieval(c.retrieval_source_order ?? [...RETRIEVAL_DEFAULT]);
        setWeightAge(c.weight_age != null ? String(c.weight_age) : "0.34");
        setIgnoreAge(c.weight_age == null);
        setWeightMetric(c.weight_metric != null ? String(c.weight_metric) : "0.28");
        setIgnoreMetric(c.weight_metric == null);
        setWeightCitations(c.weight_citations != null ? String(c.weight_citations) : "0.19");
        setIgnoreCitations(c.weight_citations == null);
        setDelayMs(String(c.delay_ms ?? 5000));
        setDatasetExport(c.dataset_export ?? false);
        setExportScope(c.export_scope ?? "downloaded");
        setStorageMode(c.storage_mode ?? "link");
        setSaved(true);
      })
      .catch(() => setError("Could not load configuration"));
  }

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

  function buildConfig(): Schemas["TaskConfigSnapshot"] {
    const terms = keywords
      .split(/[\n,;]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    return {
      profile: profile as "literature_archive" | "dataset_for_extraction",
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
      delay_ms: Number(delayMs) || 5000,
      limit_count: limitCount.trim() ? Number(limitCount) : null,
      dataset_export: datasetExport,
      export_scope: buildScope(),
      storage_mode: storageMode as "link" | "copy" | "move",
    };
  }

  const canSave = name.trim() !== "" && keywords.trim() !== "";

  async function save() {
    setBusy(true);
    setError(null);
    const config = buildConfig();
    try {
      let id: number;
      if (selectedId === null) {
        const created = await api.createTask({ name: name.trim(), config });
        id = created.id;
        setConfigs((prev) => [...prev, { id, name: name.trim() }]);
      } else {
        await api.patchTask(selectedId, { name: name.trim(), config });
        id = selectedId;
        setConfigs((prev) => prev.map((c) => (c.id === id ? { ...c, name: name.trim() } : c)));
      }
      setSelectedId(id);
      setSaved(true);
      onCreated(id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function markDirty() {
    setSaved(false);
  }

  return (
    <Card title="Configuration">
      <div className="mb-4 flex items-end gap-3">
        <label className="block text-sm">
          <span className="text-gold-text">Config</span>
          <select
            className="mt-1 block rounded border border-functional-gold bg-panel px-2 py-1.5"
            value={selectedId ?? ""}
            onChange={(e) => selectConfig(e.target.value)}
            aria-label="Config"
          >
            <option value="">New</option>
            {configs.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label className="block flex-1 text-sm">
          <span className="text-gold-text">Name</span>
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              markDirty();
            }}
            placeholder="…"
            aria-label="Name"
          />
        </label>
        <Button onClick={() => void save()} disabled={busy || !canSave}>
          {saved ? "Saved" : "Save"}
        </Button>
      </div>

      <div className="space-y-3">
        <label className="block text-sm">
          <span className="text-gold-text">Profile</span>
          <select
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
            value={profile}
            onChange={(e) => {
              setProfile(e.target.value);
              markDirty();
            }}
          >
            <option value="literature_archive">Literature archive</option>
            <option value="dataset_for_extraction">Dataset for extraction</option>
          </select>
        </label>

        <label className="block text-sm">
          <span className="text-gold-text">Keywords (one per line, or comma-separated)</span>
          <textarea
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
            value={keywords}
            onChange={(e) => {
              setKeywords(e.target.value);
              markDirty();
            }}
            rows={3}
            aria-label="Keywords"
          />
        </label>

        <label className="block text-sm">
          <span className="text-gold-text">Limit (articles)</span>
          <input
            className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
            type="number"
            value={limitCount}
            onChange={(e) => {
              setLimitCount(e.target.value);
              markDirty();
            }}
            placeholder="optional"
            aria-label="Limit (articles)"
          />
        </label>

        <div>
          <Button variant="secondary" onClick={() => setShowExtended((v) => !v)}>
            {showExtended ? "Collapse" : "Extended"}
          </Button>
        </div>
        {showExtended ? (
          <div className="space-y-3">
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={oaOnly}
                onChange={(e) => {
                  setOaOnly(e.target.checked);
                  markDirty();
                }}
              />
              Open-access only
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={excludeDatasets}
                onChange={(e) => {
                  setExcludeDatasets(e.target.checked);
                  markDirty();
                }}
              />
              Exclude datasets (articles & preprints only)
            </label>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <span className="text-sm">Discovery source order</span>
                <ReorderableList
                  items={discovery}
                  onChange={(v) => {
                    setDiscovery(v);
                    markDirty();
                  }}
                  label="Discovery sources"
                  defaults={DISCOVERY_DEFAULT}
                  available={DISCOVERY_DEFAULT}
                />
              </div>
              <div>
                <span className="text-sm">Retrieval source order</span>
                <ReorderableList
                  items={retrieval}
                  onChange={(v) => {
                    setRetrieval(v);
                    markDirty();
                  }}
                  label="Retrieval sources"
                  defaults={RETRIEVAL_DEFAULT}
                  available={RETRIEVAL_DEFAULT}
                />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-4 text-sm">
              <WeightInput
                label="Weight — age"
                value={weightAge}
                onChange={(v) => {
                  setWeightAge(v);
                  markDirty();
                }}
                ignore={ignoreAge}
                onIgnore={setIgnoreAge}
              />
              <WeightInput
                label="Weight — metric"
                value={weightMetric}
                onChange={(v) => {
                  setWeightMetric(v);
                  markDirty();
                }}
                ignore={ignoreMetric}
                onIgnore={setIgnoreMetric}
              />
              <WeightInput
                label="Weight — citations"
                value={weightCitations}
                onChange={(v) => {
                  setWeightCitations(v);
                  markDirty();
                }}
                ignore={ignoreCitations}
                onIgnore={setIgnoreCitations}
              />
            </div>
            <label className="block text-sm">
              <span className="text-gold-text">Delay (ms)</span>
              <input
                className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
                type="number"
                value={delayMs}
                onChange={(e) => {
                  setDelayMs(e.target.value);
                  markDirty();
                }}
              />
            </label>

            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={datasetExport}
                onChange={(e) => {
                  setDatasetExport(e.target.checked);
                  markDirty();
                }}
              />
              Export dataset
            </label>

            {datasetExport ? (
              <div className="grid grid-cols-2 gap-4 text-sm">
                <label className="block">
                  <span className="text-gold-text">Export scope</span>
                  <select
                    className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
                    value={exportScope}
                    onChange={(e) => {
                      setExportScope(e.target.value);
                      markDirty();
                    }}
                  >
                    <option value="downloaded">Downloaded</option>
                    <option value="with_si">With supporting information</option>
                    <option value="score">Score threshold</option>
                    <option value="doi">DOI list</option>
                  </select>
                </label>
                {exportScope === "score" ? (
                  <label className="block">
                    <span className="text-gold-text">Score threshold</span>
                    <input
                      className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
                      value={scoreThreshold}
                      onChange={(e) => setScoreThreshold(e.target.value)}
                    />
                  </label>
                ) : null}
                {exportScope === "doi" ? (
                  <label className="block col-span-2">
                    <span className="text-gold-text">DOIs (comma-separated)</span>
                    <input
                      className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
                      value={doiList}
                      onChange={(e) => setDoiList(e.target.value)}
                    />
                  </label>
                ) : null}
              </div>
            ) : null}

            <label className="block text-sm">
              <span className="text-gold-text">Storage mode</span>
              <select
                className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5"
                value={storageMode}
                onChange={(e) => {
                  setStorageMode(e.target.value);
                  markDirty();
                }}
              >
                <option value="link">Link (hardlink)</option>
                <option value="copy">Copy</option>
                <option value="move">Move</option>
              </select>
            </label>
          </div>
        ) : null}
        {error ? <ErrorBanner message={error} /> : null}
      </div>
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
              {available
                .filter((s) => !items.includes(s))
                .map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
            </select>
            <button
              type="button"
              className="rounded border border-functional-gold px-2 py-1 text-xs text-body"
              disabled={!addValue}
              onClick={() => {
                if (addValue) {
                  onChange([...items, addValue]);
                  setAddValue("");
                }
              }}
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

