// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { runtimeInfo } from "../runtime";
import type { components } from "../types/api";

export type Schemas = components["schemas"];

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly detail?: string,
    public readonly retryable?: boolean,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const BASE = () => `http://${runtimeInfo.authority ?? "127.0.0.1:0"}`;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${runtimeInfo.token ?? ""}`);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${BASE()}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { code?: string; message?: string; detail?: string; retryable?: boolean };
    } | null;
    const error = body?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "internal_error",
      error?.message ?? "Request failed",
      error?.detail,
      error?.retryable,
    );
  }
  // 204 No Content (and any other empty success body) has no JSON to parse.
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function qs(params: Record<string, string | number | undefined>): string {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined);
  if (entries.length === 0) return "";
  return "?" + entries.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");
}

async function requestText(path: string): Promise<string> {
  const headers = new Headers();
  headers.set("Authorization", `Bearer ${runtimeInfo.token ?? ""}`);
  const response = await fetch(`${BASE()}${path}`, { headers });
  if (!response.ok) {
    throw new ApiError(response.status, "internal_error", "Request failed");
  }
  return await response.text();
}

export async function download(path: string, filename: string): Promise<void> {
  const headers = new Headers();
  headers.set("Authorization", `Bearer ${runtimeInfo.token ?? ""}`);
  const response = await fetch(`${BASE()}${path}`, { headers });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { message?: string };
    } | null;
    throw new ApiError(
      response.status,
      "internal_error",
      body?.error?.message ?? "Download failed",
    );
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export const api = {
  health: () => request<Schemas["HealthResponse"]>("/health"),
  getTask: (taskId: number) => request<Schemas["TaskResponse"]>(`/tasks/${taskId}`),
  listTasks: (page = 1, pageSize = 50) =>
    request<Schemas["TaskListResponse"]>(`/tasks${qs({ page, page_size: pageSize })}`),
  createTask: (body: Schemas["TaskCreate"]) =>
    request<Schemas["TaskResponse"]>("/tasks", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  patchTask: (taskId: number, body: Schemas["TaskUpdate"]) =>
    request<Schemas["TaskResponse"]>(`/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  startRun: (taskId: number) =>
    request<Schemas["RunResponse"]>(`/tasks/${taskId}/runs`, { method: "POST" }),
  listRuns: (taskId: number) =>
    request<Schemas["RunListResponse"]>(`/tasks/${taskId}/runs`),
  getRun: (runId: number) => request<Schemas["RunResponse"]>(`/runs/${runId}`),
  getSnapshot: (runId: number) => request<Schemas["RunSnapshot"]>(`/runs/${runId}/snapshot`),
  pauseRun: (runId: number) =>
    request<Schemas["RunResponse"]>(`/runs/${runId}/pause`, { method: "POST" }),
  cancelRun: (runId: number) =>
    request<Schemas["RunResponse"]>(`/runs/${runId}/cancel`, { method: "POST" }),
  resumeRun: (runId: number) =>
    request<Schemas["RunResponse"]>(`/runs/${runId}/resume`, { method: "POST" }),
  listArticles: (
    taskId: number,
    opts: { page?: number; page_size?: number; filter?: string; sort?: string } = {},
  ) =>
    request<Schemas["ArticleListResponse"]>(`/articles${qs({ task_id: taskId, ...opts })}`),
  retryArticle: (articleId: number) =>
    request<Schemas["RunResponse"]>(`/articles/${articleId}/retry`, { method: "POST" }),
  listReview: (
    taskId: number,
    opts: { page?: number; page_size?: number; status?: string } = {},
  ) =>
    request<Schemas["ReviewListResponse"]>(`/review${qs({ task_id: taskId, ...opts })}`),
  resolveReview: (articleId: number, body: Schemas["ResolveRequest"]) =>
    request<Schemas["ReviewResponse"]>(`/review/${articleId}/resolve`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  skipReview: (articleId: number, body: Schemas["SkipRequest"]) =>
    request<Schemas["ReviewResponse"]>(`/review/${articleId}/skip`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  matchFile: (taskId: number, file: File) => {
    const form = new FormData();
    form.append("task_id", String(taskId));
    form.append("file", file);
    return request<Schemas["FileMatchResponse"]>("/review/match-file", {
      method: "POST",
      body: form,
    });
  },
  attachArticle: (articleId: number, role: string, file: File) => {
    const form = new FormData();
    form.append("role", role);
    form.append("file", file);
    return request<Schemas["AttachResponse"]>(`/articles/${articleId}/attach`, {
      method: "POST",
      body: form,
    });
  },
  attachArticleUrl: (articleId: number, role: string, sourceUrl: string) => {
    const form = new FormData();
    form.append("role", role);
    form.append("source_url", sourceUrl);
    return request<Schemas["AttachResponse"]>(`/articles/${articleId}/attach`, {
      method: "POST",
      body: form,
    });
  },
  getDiagnosticsText: () => requestText("/diagnostics/text"),
  getSettings: () => request<Schemas["SettingsResponse"]>("/settings"),
  getSourcesStatus: () => request<Schemas["SourcesStatusResponse"]>("/sources/status"),
  getRateLimits: () => request<Schemas["RateLimitsResponse"]>("/sources/rate-limits"),
  patchSettings: (body: Schemas["SettingsPatch"]) =>
    request<Schemas["SettingsResponse"]>("/settings", {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  listPresets: () => request<Schemas["PresetListResponse"]>("/presets"),
  createPreset: (body: Schemas["PresetCreate"]) =>
    request<Schemas["PresetResponse"]>("/presets", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  patchPreset: (presetId: number, body: Schemas["PresetPatch"]) =>
    request<Schemas["PresetResponse"]>(`/presets/${presetId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deletePreset: (presetId: number) =>
    request<void>(`/presets/${presetId}`, { method: "DELETE" }),
  listDatasets: () => request<Schemas["DatasetListResponse"]>("/datasets"),
  exportDataset: (name: string, body: Schemas["DatasetExportRequest"]) =>
    request<Schemas["OperationResponse"]>(`/datasets/${name}/export`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  verifyDataset: (name: string) =>
    request<Schemas["OperationResponse"]>(`/datasets/${name}/verify`, { method: "POST" }),
  getOperation: (id: string) => request<Schemas["OperationResponse"]>(`/operations/${id}`),
  refreshCatalogue: () =>
    request<Schemas["OperationResponse"]>("/catalogue/refresh", { method: "POST" }),
  importCatalogue: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Schemas["CatalogueImportResponse"]>("/catalogue/import", {
      method: "POST",
      body: form,
    });
  },
  selfTest: (sourceIds: string[]) =>
    request<Schemas["NetworkTestResponse"]>("/network/self-test", {
      method: "POST",
      body: JSON.stringify({ source_ids: sourceIds }),
    }),
};
