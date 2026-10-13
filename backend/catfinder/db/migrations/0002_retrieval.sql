-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 2: retrieval persistence (spec §11 v1.1).

ALTER TABLE fetch_candidates RENAME COLUMN format TO format_hint;

ALTER TABLE fetch_candidates ADD COLUMN adapter_id VARCHAR(64);
ALTER TABLE fetch_candidates ADD COLUMN route_id VARCHAR(64);
ALTER TABLE fetch_candidates ADD COLUMN landing_page_url VARCHAR;
ALTER TABLE fetch_candidates ADD COLUMN mime_hint VARCHAR(64);
ALTER TABLE fetch_candidates ADD COLUMN version_type VARCHAR(16);
ALTER TABLE fetch_candidates ADD COLUMN license_raw VARCHAR;
ALTER TABLE fetch_candidates ADD COLUMN access_basis VARCHAR(64);
ALTER TABLE fetch_candidates ADD COLUMN requires_entitlement BOOLEAN;
ALTER TABLE fetch_candidates ADD COLUMN declared_blocked BOOLEAN;
ALTER TABLE fetch_candidates ADD COLUMN block_reason_code VARCHAR(64);
ALTER TABLE fetch_candidates ADD COLUMN block_reason VARCHAR;
ALTER TABLE fetch_candidates ADD COLUMN discovered_from JSON;

ALTER TABLE fetch_attempts ADD COLUMN candidate_id INTEGER REFERENCES fetch_candidates (id);
ALTER TABLE fetch_attempts ADD COLUMN adapter_id VARCHAR(64);
ALTER TABLE fetch_attempts ADD COLUMN route_id VARCHAR(64);
ALTER TABLE fetch_attempts ADD COLUMN final_url VARCHAR;
ALTER TABLE fetch_attempts ADD COLUMN outcome VARCHAR(32);
ALTER TABLE fetch_attempts ADD COLUMN response_mime VARCHAR(64);
ALTER TABLE fetch_attempts ADD COLUMN content_length INTEGER;
ALTER TABLE fetch_attempts ADD COLUMN bytes_received INTEGER;
ALTER TABLE fetch_attempts ADD COLUMN redirect_count INTEGER;
ALTER TABLE fetch_attempts ADD COLUMN retry_after VARCHAR(64);
ALTER TABLE fetch_attempts ADD COLUMN validation_result VARCHAR(64);
ALTER TABLE fetch_attempts ADD COLUMN block_reason_code VARCHAR(64);
ALTER TABLE fetch_attempts ADD COLUMN block_reason VARCHAR;
ALTER TABLE fetch_attempts ADD COLUMN duration_ms INTEGER;

ALTER TABLE article_files ADD COLUMN final_url VARCHAR;
ALTER TABLE article_files ADD COLUMN version_type VARCHAR(16);
ALTER TABLE article_files ADD COLUMN adapter_id VARCHAR(64);
ALTER TABLE article_files ADD COLUMN route_id VARCHAR(64);
ALTER TABLE article_files ADD COLUMN license_raw VARCHAR;
