-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 1 (matches catfinder.db.models).

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER NOT NULL,
    name VARCHAR(255) NOT NULL,
    created_at VARCHAR(24) NOT NULL,
    updated_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (name)
);

CREATE TABLE IF NOT EXISTS task_runs (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    status VARCHAR(16) NOT NULL,
    started_at VARCHAR(24) NOT NULL,
    finished_at VARCHAR(24),
    stop_reason VARCHAR(255),
    discovered_count INTEGER NOT NULL,
    scored_count INTEGER NOT NULL,
    downloaded_count INTEGER NOT NULL,
    failed_count INTEGER NOT NULL,
    created_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES tasks (id)
);

CREATE TABLE IF NOT EXISTS task_config (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    profile VARCHAR(32) NOT NULL,
    keyword_groups JSON,
    discovery_source_order JSON,
    retrieval_source_order JSON,
    weight_age FLOAT,
    weight_metric FLOAT,
    weight_citations FLOAT,
    delay_ms INTEGER NOT NULL,
    limit_count INTEGER,
    dataset_export BOOLEAN NOT NULL,
    export_scope VARCHAR(32) NOT NULL,
    storage_mode VARCHAR(8) NOT NULL,
    schema_version INTEGER NOT NULL,
    scoring_version VARCHAR(32),
    notes VARCHAR,
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES tasks (id)
);

CREATE TABLE IF NOT EXISTS files (
    sha256 VARCHAR(64) NOT NULL,
    size_bytes INTEGER,
    mime VARCHAR(128),
    format VARCHAR(32),
    first_seen_path VARCHAR,
    first_seen_at VARCHAR(24),
    PRIMARY KEY (sha256)
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    doi VARCHAR(255) NOT NULL,
    doi_display VARCHAR(255),
    doi_source VARCHAR(64),
    title VARCHAR,
    abstract VARCHAR,
    journal VARCHAR(255),
    journal_issn VARCHAR(32),
    publisher VARCHAR(255),
    license VARCHAR(64),
    language VARCHAR(16),
    type VARCHAR(32),
    year INTEGER,
    publication_date VARCHAR(32),
    date_precision VARCHAR(8),
    authors JSON,
    citation_count INTEGER,
    citation_count_as_of VARCHAR(24),
    citations_per_year FLOAT,
    impact_metric_value FLOAT,
    impact_metric_type VARCHAR(32),
    impact_metric_year INTEGER,
    impact_metric_source VARCHAR(32),
    age_factor FLOAT,
    score FLOAT,
    scoring_version VARCHAR(32),
    t_age FLOAT,
    t_metric FLOAT,
    t_cite FLOAT,
    data_missing INTEGER NOT NULL,
    is_oa BOOLEAN,
    oa_status VARCHAR(16),
    version_type VARCHAR(16),
    is_retracted BOOLEAN,
    source_found VARCHAR(64),
    retrieval_source VARCHAR(64),
    landing_page_url VARCHAR,
    pdf_url_used VARCHAR,
    folder_path VARCHAR,
    folder_name VARCHAR(255),
    download_status VARCHAR(16) NOT NULL,
    si_status VARCHAR(16) NOT NULL,
    review_status VARCHAR(16) NOT NULL,
    fail_reason VARCHAR(64),
    duplicate_of_article_id INTEGER,
    discovered_at VARCHAR(24),
    downloaded_at VARCHAR(24),
    updated_at VARCHAR(24),
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES tasks (id),
    UNIQUE (doi),
    FOREIGN KEY(duplicate_of_article_id) REFERENCES articles (id)
);

CREATE TABLE IF NOT EXISTS article_files (
    id INTEGER NOT NULL,
    article_id INTEGER NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    role VARCHAR(16) NOT NULL,
    ordinal INTEGER NOT NULL,
    source VARCHAR(64),
    source_url VARCHAR,
    original_filename VARCHAR,
    format VARCHAR(32),
    size_bytes INTEGER,
    status VARCHAR(32),
    validation_result VARCHAR(64),
    downloaded_at VARCHAR(24),
    PRIMARY KEY (id),
    CONSTRAINT uq_article_files_role_ordinal UNIQUE (article_id, role, ordinal),
    CONSTRAINT uq_article_files_sha256 UNIQUE (article_id, sha256),
    FOREIGN KEY(article_id) REFERENCES articles (id) ON DELETE CASCADE,
    FOREIGN KEY(sha256) REFERENCES files (sha256) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS journals (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    name VARCHAR(255) NOT NULL,
    issn VARCHAR(32),
    publisher VARCHAR(255),
    metric_type VARCHAR(32),
    metric_value FLOAT,
    metric_year INTEGER,
    metric_source VARCHAR(32),
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES tasks (id)
);

CREATE TABLE IF NOT EXISTS fetch_candidates (
    id INTEGER NOT NULL,
    article_id INTEGER,
    role VARCHAR(16),
    source VARCHAR(64),
    url VARCHAR,
    format VARCHAR(32),
    priority INTEGER NOT NULL,
    status VARCHAR(32),
    created_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(article_id) REFERENCES articles (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS fetch_attempts (
    id INTEGER NOT NULL,
    article_id INTEGER,
    role VARCHAR(16),
    source VARCHAR(64),
    url_tried VARCHAR,
    http_status INTEGER,
    error_message VARCHAR,
    retryable BOOLEAN,
    attempt_no INTEGER NOT NULL,
    attempted_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(article_id) REFERENCES articles (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS review_actions (
    id INTEGER NOT NULL,
    article_id INTEGER NOT NULL,
    action VARCHAR(16) NOT NULL,
    reason VARCHAR,
    created_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(article_id) REFERENCES articles (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS search_progress (
    id INTEGER NOT NULL,
    source VARCHAR(64) NOT NULL,
    keyword_group_hash VARCHAR(64) NOT NULL,
    newest_seen VARCHAR(32),
    oldest_seen VARCHAR(32),
    watermark VARCHAR(32),
    counter INTEGER NOT NULL,
    stop_reason VARCHAR(64),
    PRIMARY KEY (id),
    CONSTRAINT uq_search_progress UNIQUE (source, keyword_group_hash)
);

CREATE TABLE IF NOT EXISTS match_log (
    id INTEGER NOT NULL,
    article_id INTEGER,
    field VARCHAR(32) NOT NULL,
    source_value VARCHAR,
    matched_value VARCHAR,
    similarity FLOAT,
    created_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(article_id) REFERENCES articles (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS export_history (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    dataset_name VARCHAR(255) NOT NULL,
    run_id INTEGER,
    exported_at VARCHAR(24) NOT NULL,
    counts JSON,
    PRIMARY KEY (id),
    FOREIGN KEY(task_id) REFERENCES tasks (id)
);


