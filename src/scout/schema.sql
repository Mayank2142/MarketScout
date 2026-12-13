PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY,
    created_utc TEXT NOT NULL,
    as_of_utc TEXT,
    manifest_json TEXT NOT NULL DEFAULT '{}',
    brief_json TEXT
);
CREATE TABLE pages (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    query_key TEXT NOT NULL,
    page INTEGER NOT NULL CHECK(page > 0),
    receipt_json TEXT NOT NULL,
    PRIMARY KEY(run_id, provider, query_key, page)
);
CREATE TABLE postings (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    source_id TEXT NOT NULL,
    posting_id TEXT NOT NULL,
    disposition TEXT NOT NULL CHECK(disposition IN (
        'candidate','accepted','excluded','duplicate','analysis_incomplete','over_cap'
    )),
    posting_json TEXT NOT NULL,
    analysis_json TEXT,
    PRIMARY KEY(run_id, posting_id),
    UNIQUE(run_id, provider, source_id)
);
CREATE INDEX postings_by_run_and_disposition ON postings(run_id, disposition);
CREATE TABLE api_calls (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    call_key TEXT NOT NULL,
    service TEXT NOT NULL CHECK(service IN ('jobs','model')),
    started_utc TEXT NOT NULL,
    finished_utc TEXT,
    outcome TEXT CHECK(outcome IN ('ok','error')),
    receipt_json TEXT,
    PRIMARY KEY(run_id, call_key),
    CHECK((finished_utc IS NULL AND outcome IS NULL) OR
          (finished_utc IS NOT NULL AND outcome IS NOT NULL))
);
CREATE TABLE report_revisions (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    number INTEGER NOT NULL CHECK(number > 0),
    brief_json TEXT NOT NULL,
    reviews_json TEXT NOT NULL,
    PRIMARY KEY (run_id, number)
);
PRAGMA user_version = 2;
COMMIT;
