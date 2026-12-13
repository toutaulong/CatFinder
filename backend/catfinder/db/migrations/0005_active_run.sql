-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 5: enforce a single active run per task atomically.
-- Reconcile historical active rows first: a pre-upgrade database can already
-- hold multiple active runs for one task (the very race this index prevents),
-- so creating the index immediately would abort the migration before the app
-- lifespan reaches RunManager.reconcile_runs(). A fresh backend cannot own the
-- old rows, so they are terminalised as crashed here, in the same transaction.

UPDATE task_runs
   SET status = 'crashed',
       stop_reason = 'interrupted by backend restart',
       finished_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
 WHERE status IN ('running', 'paused');

CREATE UNIQUE INDEX IF NOT EXISTS uq_task_runs_active ON task_runs(task_id)
    WHERE status NOT IN ('cancelled', 'crashed', 'finished');
