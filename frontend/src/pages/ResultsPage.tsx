// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { Badge, Button, Card, EmptyState, ErrorBanner, Spinner } from "../components/ui";
import { safeHttpUrl } from "../lib/url";

export interface ResultsPageProps {
  taskId: number;
}

type Article = Schemas["ArticleResponse"];

function scoreText(a: Article): string {
  const age = a.t_age ?? 0;
  const metric = a.t_metric ?? 0;
  const cite = a.t_cite ?? 0;
  return `${(a.score ?? 0).toFixed(3)} = ${age.toFixed(2)} + ${metric.toFixed(2)} + ${cite.toFixed(2)}`;
}

function statusTone(status: string): "green" | "amber" | "red" | "blue" | "slate" {
  switch (status) {
    case "downloaded":
      return "green";
    case "pending":
      return "amber";
    case "blocked":
    case "failed":
      return "red";
    case "duplicate":
      return "blue";
    default:
      return "slate";
  }
}

function scopeToDatasetScope(scope: string): Schemas["DatasetScope"] {
  if (scope === "with_si") return { kind: "with_si" };
  if (scope.startsWith("score:")) {
    const value = Number(scope.slice("score:".length));
    return {
      kind: "score_threshold",
      score_threshold: Number.isFinite(value) ? value : null,
    };
  }
  if (scope.startsWith("doi:")) {
    return {
      kind: "doi_list",
      dois: scope
        .slice("doi:".length)
        .split(",")
        .map((d) => d.trim())
        .filter(Boolean),
    };
  }
  return { kind: "downloaded" };
}

export function ResultsPage({ taskId }: ResultsPageProps) {
  const [data, setData] = useState<Schemas["ArticleListResponse"] | null>(null);
  const [task, setTask] = useState<Schemas["TaskResponse"] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState<string>("-year");
  const [filter, setFilter] = useState("");
  const [op, setOp] = useState<string | null>(null);

  useEffect(() => {
    api.getTask(taskId).then(setTask).catch(() => undefined);
    api
      .listArticles(taskId, { sort, filter: filter ? `text:${filter}` : undefined })
      .then(setData)
      .catch((e: Error) => setError(e instanceof ApiError ? e.message : String(e)));
  }, [taskId, sort, filter]);

  async function exportDataset() {
    if (!task) return;
    setError(null);
    try {
      const config = task.config;
      const operation = await api.exportDataset(task.name, {
        scope: scopeToDatasetScope(config.export_scope ?? "downloaded"),
        source_task_ids: [taskId],
        mode: (config.storage_mode ?? "link") as "link" | "copy" | "move",
        confirm_replace: false,
      });
      setOp(operation.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  function copyDoi(doi: string | null) {
    if (doi) void navigator.clipboard?.writeText(doi);
  }

  function openLanding(url: string | null) {
    const href = safeHttpUrl(url);
    if (href) window.open(href, "_blank", "noopener,noreferrer");
  }

  if (error) return <ErrorBanner message={error} />;
  if (!data) return <Spinner label="Loading results…" />;
  if (data.items.length === 0) return <EmptyState message="No articles yet." />;

  return (
    <Card title="Results">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="block text-sm">
          Sort
          <select
            className="ml-2 rounded border border-functional-gold bg-panel px-2 py-1"
            value={sort}
            onChange={(e) => setSort(e.target.value)}
          >
            <option value="-score">Score (high first)</option>
            <option value="score">Score (low first)</option>
            <option value="-year">Year (newest)</option>
            <option value="-citation_count">Citations</option>
          </select>
        </label>
        <label className="block text-sm">
          Filter
          <input
            className="ml-2 rounded border border-functional-gold bg-panel px-2 py-1"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </label>
        <Button variant="secondary" onClick={() => void exportDataset()}>
          Export dataset
        </Button>
        {op ? <span className="text-sm text-body">Operation {op}</span> : null}
      </div>

      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-rule text-gold-text">
            <th className="py-1">Title</th>
            <th>Year</th>
            <th>Status</th>
            <th>Journal</th>
            <th>Version/OA</th>
            <th>Licence</th>
            <th>SI</th>
            <th>Score</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {data.items.map((a) => (
            <tr key={a.id} className="border-b border-rule align-top">
              <td className="py-1 pr-2">
                {a.title ?? <span className="italic text-gold-text">Untitled</span>}
                {a.doi_source ? <Badge tone="blue">DOI recovered</Badge> : null}
              </td>
              <td className="pr-2">{a.year ?? "—"}</td>
              <td className="pr-2">
                <Badge tone={statusTone(a.download_status)}>{a.download_status}</Badge>
              </td>
              <td className="pr-2">{a.journal ?? "—"}</td>
              <td className="pr-2">
                {a.version_type ? <Badge tone="blue">{a.version_type}</Badge> : null}
                {a.oa_status ? <Badge tone="green">{a.oa_status}</Badge> : null}
              </td>
              <td className="pr-2">{a.license ?? "—"}</td>
              <td className="pr-2">
                <Badge tone={a.si_status === "found" ? "green" : "amber"}>{a.si_status}</Badge>
              </td>
              <td className="pr-2">{scoreText(a)}</td>
              <td className="flex flex-wrap gap-1">
                <Button variant="secondary" onClick={() => void api.retryArticle(a.id)}>
                  Retry
                </Button>
                <Button variant="secondary" onClick={() => copyDoi(a.doi)}>
                  Copy DOI
                </Button>
                {a.landing_page_url ? (
                  <Button variant="secondary" onClick={() => openLanding(a.landing_page_url)}>
                    Landing page
                  </Button>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

