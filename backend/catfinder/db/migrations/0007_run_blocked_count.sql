-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 7: track publisher bot-blocked articles separately
-- from genuine retrieval failures in the run counters.

ALTER TABLE task_runs ADD COLUMN blocked_count INTEGER NOT NULL DEFAULT 0;
