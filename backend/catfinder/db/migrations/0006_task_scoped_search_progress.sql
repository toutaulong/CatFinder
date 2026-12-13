-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 6: scope the discovery stop/resume watermark to a
-- task. Previously the (source, keyword_group_hash) key was global, so a new
-- task reusing the same keywords inherited the previous task's watermark and
-- its fresh scan was truncated to the 14-day lookback.

DROP TABLE search_progress;

CREATE TABLE IF NOT EXISTS search_progress (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    source VARCHAR(64) NOT NULL,
    keyword_group_hash VARCHAR(64) NOT NULL,
    newest_seen VARCHAR(32),
    oldest_seen VARCHAR(32),
    watermark VARCHAR(32),
    counter INTEGER NOT NULL,
    stop_reason VARCHAR(64),
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE,
    CONSTRAINT uq_search_progress UNIQUE (task_id, source, keyword_group_hash)
);