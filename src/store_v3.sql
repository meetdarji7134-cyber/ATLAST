CREATE TABLE correlation_reviews (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    case_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour BETWEEN 0 AND 8760),
    recorded_at TEXT NOT NULL,
    request_id TEXT NOT NULL,
    request_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('confirmed_relevance','rejected_relevance')),
    reason TEXT NOT NULL,
    supersedes_id TEXT UNIQUE REFERENCES correlation_reviews(id),
    UNIQUE (case_id, request_id),
    FOREIGN KEY (case_id, site_id) REFERENCES facilities(case_id, id)
);
CREATE INDEX correlation_cutoff ON correlation_reviews(case_id,site_id,available_hour,seq);
CREATE TRIGGER correlation_no_update BEFORE UPDATE ON correlation_reviews
BEGIN SELECT RAISE(ABORT, 'Correlation reviews are append-only'); END;
CREATE TRIGGER correlation_no_delete BEFORE DELETE ON correlation_reviews
BEGIN SELECT RAISE(ABORT, 'Correlation reviews are append-only'); END;
