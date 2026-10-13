// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

export const STAGE_LABELS: Record<string, string> = {
  preflight: "A · Preflight",
  discovery: "B · Discovery",
  scoring: "C · Scoring",
  retrieval: "D · Retrieval",
  finalise: "E · Finalise",
};

export function stageLabel(stage: string | null | undefined): string | null {
  if (!stage) return null;
  return STAGE_LABELS[stage] ?? stage;
}
