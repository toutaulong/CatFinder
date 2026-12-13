-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 4: user-defined presets (official_PC stays disabled).

CREATE TABLE IF NOT EXISTS presets (
    id INTEGER NOT NULL,
    name VARCHAR(255) NOT NULL,
    is_official BOOLEAN NOT NULL DEFAULT 0,
    config JSON,
    created_at VARCHAR(24) NOT NULL,
    updated_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (name)
);

INSERT OR IGNORE INTO presets (name, is_official, config, created_at, updated_at)
VALUES ('official_PC', 1, NULL, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
