-- SPDX-FileCopyrightText: 2026 Artem Kosianchuk
-- SPDX-License-Identifier: GPL-3.0-or-later

-- CatFinder schema version 3: nullable task-scoped DOI + operations + run events.

CREATE TABLE IF NOT EXISTS articles_new (
    id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    doi VARCHAR(255),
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
    FOREIGN KEY(duplicate_of_article_id) REFERENCES articles (id)
);

INSERT INTO articles_new (id, task_id, doi, doi_display, doi_source, title, abstract, journal,
    journal_issn, publisher, license, language, type, year, publication_date, date_precision,
    authors, citation_count, citation_count_as_of, citations_per_year, impact_metric_value,
    impact_metric_type, impact_metric_year, impact_metric_source, age_factor, score,
    scoring_version, t_age, t_metric, t_cite, data_missing, is_oa, oa_status, version_type,
    is_retracted, source_found, retrieval_source, landing_page_url, pdf_url_used, folder_path,
    folder_name, download_status, si_status, review_status, fail_reason,
    duplicate_of_article_id, discovered_at, downloaded_at, updated_at)
SELECT id, task_id, doi, doi_display, doi_source, title, abstract, journal, journal_issn,
    publisher, license, language, type, year, publication_date, date_precision, authors,
    citation_count, citation_count_as_of, citations_per_year, impact_metric_value,
    impact_metric_type, impact_metric_year, impact_metric_source, age_factor, score,
    scoring_version, t_age, t_metric, t_cite, data_missing, is_oa, oa_status, version_type,
    is_retracted, source_found, retrieval_source, landing_page_url, pdf_url_used, folder_path,
    folder_name, download_status, si_status, review_status, fail_reason,
    duplicate_of_article_id, discovered_at, downloaded_at, updated_at
FROM articles;

DROP TABLE articles;

ALTER TABLE articles_new RENAME TO articles;

CREATE UNIQUE INDEX IF NOT EXISTS uq_articles_task_doi ON articles(task_id, doi) WHERE doi IS NOT NULL;

CREATE TABLE IF NOT EXISTS operations (
    id VARCHAR(36) NOT NULL,
    type VARCHAR(32) NOT NULL,
    state VARCHAR(16) NOT NULL,
    target VARCHAR(255) NOT NULL,
    progress JSON,
    created_at VARCHAR(24) NOT NULL,
    started_at VARCHAR(24),
    finished_at VARCHAR(24),
    error JSON,
    result JSON,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    kind VARCHAR(32) NOT NULL,
    payload JSON,
    created_at VARCHAR(24) NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_run_events_seq UNIQUE (run_id, seq),
    FOREIGN KEY(run_id) REFERENCES task_runs (id)
);
