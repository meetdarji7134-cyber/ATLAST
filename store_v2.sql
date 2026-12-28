-- Independently reviewed operational action, distinct from scenario acceptance.
CREATE TABLE operational_authorizations (
    review_seq INTEGER PRIMARY KEY REFERENCES decisions(seq),
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    proposal_id TEXT NOT NULL,
    replaced_id TEXT,
    available_hour INTEGER NOT NULL,
    UNIQUE (case_id, facility_id, proposal_id),
    FOREIGN KEY (case_id, facility_id, proposal_id) REFERENCES decisions(case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id, replaced_id) REFERENCES decisions(case_id, facility_id, id)
);
CREATE INDEX operational_replay ON operational_authorizations(case_id, facility_id, scope_id,
    available_hour DESC, review_seq DESC);
CREATE TRIGGER immutable_operational_update BEFORE UPDATE ON operational_authorizations BEGIN
    SELECT RAISE(ABORT, 'Operational authorizations are append-only');
END;
CREATE TRIGGER immutable_operational_delete BEFORE DELETE ON operational_authorizations BEGIN
    SELECT RAISE(ABORT, 'Operational authorizations are append-only');
END;

CREATE TABLE recorded_outcomes (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    proposal_id TEXT NOT NULL,
    available_hour INTEGER NOT NULL,
    recorded_at TEXT NOT NULL,
    resulting_days INTEGER NOT NULL CHECK (resulting_days BETWEEN 0 AND 90),
    reason TEXT NOT NULL,
    request_id TEXT NOT NULL,
    request_digest TEXT NOT NULL,
    UNIQUE (case_id, request_id),
    UNIQUE (case_id, facility_id, proposal_id),
    FOREIGN KEY (case_id, facility_id, proposal_id)
        REFERENCES operational_authorizations(case_id, facility_id, proposal_id)
);
CREATE TRIGGER immutable_outcomes_update BEFORE UPDATE ON recorded_outcomes BEGIN
    SELECT RAISE(ABORT, 'Outcomes are append-only');
END;
CREATE TRIGGER immutable_outcomes_delete BEFORE DELETE ON recorded_outcomes BEGIN
    SELECT RAISE(ABORT, 'Outcomes are append-only');
END;
