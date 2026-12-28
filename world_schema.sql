CREATE TABLE IF NOT EXISTS world_records (
    id TEXT PRIMARY KEY,
    layer TEXT NOT NULL CHECK (layer IN ('entity','relationship')),
    kind TEXT NOT NULL,
    domain TEXT NOT NULL,
    available_at TEXT NOT NULL,
    access TEXT NOT NULL CHECK (access IN ('public','restricted')),
    supersedes TEXT UNIQUE REFERENCES world_records(id),
    payload TEXT NOT NULL,
    digest TEXT NOT NULL CHECK (length(digest)=64)
);
CREATE INDEX IF NOT EXISTS world_replay ON world_records(available_at,domain,access);
CREATE TABLE IF NOT EXISTS world_registry_imports (
    digest TEXT PRIMARY KEY,
    record_count INTEGER NOT NULL CHECK (record_count>=0),
    ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS world_proposals (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    identity TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES world_records(id),
    model_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    as_of TEXT NOT NULL,
    rationale TEXT NOT NULL,
    supersedes TEXT UNIQUE REFERENCES world_proposals(id),
    result TEXT NOT NULL,
    digest TEXT NOT NULL,
    evidence TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS world_reviews (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    identity TEXT NOT NULL,
    proposal_id TEXT NOT NULL UNIQUE REFERENCES world_proposals(id),
    as_of TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('accepted','rejected','comparison')),
    rationale TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS world_outcomes (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    identity TEXT NOT NULL,
    proposal_id TEXT NOT NULL UNIQUE REFERENCES world_proposals(id),
    as_of TEXT NOT NULL,
    observed TEXT NOT NULL,
    rationale TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS world_records_no_update BEFORE UPDATE ON world_records
BEGIN SELECT RAISE(ABORT, 'World records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_records_no_delete BEFORE DELETE ON world_records
BEGIN SELECT RAISE(ABORT, 'World records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_proposals_no_update BEFORE UPDATE ON world_proposals
BEGIN SELECT RAISE(ABORT, 'World scenarios are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_proposals_no_delete BEFORE DELETE ON world_proposals
BEGIN SELECT RAISE(ABORT, 'World scenarios are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_reviews_no_update BEFORE UPDATE ON world_reviews
BEGIN SELECT RAISE(ABORT, 'World reviews are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_reviews_no_delete BEFORE DELETE ON world_reviews
BEGIN SELECT RAISE(ABORT, 'World reviews are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_outcomes_no_update BEFORE UPDATE ON world_outcomes
BEGIN SELECT RAISE(ABORT, 'World outcomes are append-only'); END;
CREATE TRIGGER IF NOT EXISTS world_outcomes_no_delete BEFORE DELETE ON world_outcomes
BEGIN SELECT RAISE(ABORT, 'World outcomes are append-only'); END;
