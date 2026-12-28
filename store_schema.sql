CREATE TABLE cases (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    origin_utc TEXT NOT NULL,
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1))
);

CREATE TABLE facilities (
    case_id TEXT NOT NULL REFERENCES cases(id),
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    model_enabled INTEGER NOT NULL CHECK (model_enabled IN (0, 1)),
    PRIMARY KEY (case_id, id)
);

CREATE TABLE products (
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id) REFERENCES facilities(case_id, id)
);

CREATE TABLE orders (
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id) REFERENCES facilities(case_id, id)
);

CREATE TABLE sources (
    case_id TEXT NOT NULL REFERENCES cases(id),
    id TEXT NOT NULL,
    facility_id TEXT,
    name TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    critical INTEGER NOT NULL CHECK (critical IN (0, 1)),
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (case_id, id),
    FOREIGN KEY (case_id, facility_id) REFERENCES facilities(case_id, id)
);

CREATE TABLE observations (
    case_id TEXT NOT NULL,
    id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    url TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('synthetic', 'observed', 'reported')),
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    version TEXT NOT NULL,
    content_digest TEXT NOT NULL CHECK (length(content_digest) = 64),
    effective_at TEXT,
    effective_date TEXT,
    published_at TEXT,
    publication_date TEXT,
    ingested_at TEXT,
    available_at TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    supersedes TEXT,
    PRIMARY KEY (case_id, id),
    UNIQUE (case_id, source_id, id),
    UNIQUE (case_id, source_id, supersedes),
    FOREIGN KEY (case_id, source_id) REFERENCES sources(case_id, id),
    FOREIGN KEY (case_id, source_id, supersedes) REFERENCES observations(case_id, source_id, id),
    CHECK (supersedes IS NULL OR supersedes != id)
);

CREATE TABLE source_checks (
    case_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    receipt_state TEXT NOT NULL CHECK (receipt_state IN ('received', 'offline', 'reference')),
    detail TEXT NOT NULL,
    PRIMARY KEY (case_id, source_id, available_hour),
    FOREIGN KEY (case_id, source_id) REFERENCES sources(case_id, id)
);

CREATE TABLE relationships (
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    order_id TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('manufactures', 'allocated to')),
    evidence_id TEXT NOT NULL,
    effective_at TEXT NOT NULL,
    effective_until TEXT,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    known_until_hour INTEGER,
    status TEXT NOT NULL CHECK (status IN ('declared', 'confirmed')),
    synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
    PRIMARY KEY (case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id, product_id) REFERENCES products(case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id, order_id) REFERENCES orders(case_id, facility_id, id),
    FOREIGN KEY (case_id, evidence_id) REFERENCES observations(case_id, id),
    CHECK ((kind = 'manufactures' AND order_id IS NULL)
        OR (kind = 'allocated to' AND order_id IS NOT NULL)),
    CHECK (effective_until IS NULL OR effective_until > effective_at),
    CHECK (known_until_hour IS NULL OR known_until_hour > available_hour)
);

CREATE TABLE scenarios (
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    id TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    model_version TEXT NOT NULL,
    content_digest TEXT NOT NULL CHECK (length(content_digest) = 64),
    snapshot TEXT NOT NULL,
    PRIMARY KEY (case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id) REFERENCES facilities(case_id, id)
);

CREATE TABLE decisions (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    case_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour >= 0),
    recorded_at TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('proposed', 'accepted', 'rejected')),
    actor TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('analyst', 'reviewer')),
    reason TEXT NOT NULL,
    proposal_id TEXT,
    supersedes TEXT,
    request_id TEXT NOT NULL,
    request_digest TEXT NOT NULL CHECK (length(request_digest) = 64),
    UNIQUE (case_id, facility_id, id),
    UNIQUE (case_id, request_id),
    UNIQUE (proposal_id),
    UNIQUE (supersedes),
    FOREIGN KEY (case_id, facility_id, scenario_id) REFERENCES scenarios(case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id, proposal_id) REFERENCES decisions(case_id, facility_id, id),
    FOREIGN KEY (case_id, facility_id, supersedes) REFERENCES decisions(case_id, facility_id, id),
    CHECK ((action = 'proposed' AND role = 'analyst' AND proposal_id IS NULL)
        OR (action IN ('accepted', 'rejected') AND role = 'reviewer'
            AND proposal_id IS NOT NULL AND supersedes IS NULL))
);

CREATE INDEX observation_replay ON observations(case_id, source_id, available_hour);
CREATE INDEX decision_replay ON decisions(case_id, facility_id, available_hour, seq);

CREATE TRIGGER observation_correction_order BEFORE INSERT ON observations
WHEN EXISTS (
    SELECT 1 FROM observations WHERE case_id = NEW.case_id AND source_id = NEW.source_id
        AND id = NEW.supersedes AND available_hour > NEW.available_hour
) BEGIN
    SELECT RAISE(ABORT, 'Corrections cannot precede the source record');
END;
CREATE TRIGGER immutable_observation_update BEFORE UPDATE ON observations BEGIN
    SELECT RAISE(ABORT, 'Observations are append-only');
END;
CREATE TRIGGER immutable_observation_delete BEFORE DELETE ON observations BEGIN
    SELECT RAISE(ABORT, 'Observations are append-only');
END;
CREATE TRIGGER immutable_scenario_update BEFORE UPDATE ON scenarios BEGIN
    SELECT RAISE(ABORT, 'Scenarios are append-only');
END;
CREATE TRIGGER immutable_scenario_delete BEFORE DELETE ON scenarios BEGIN
    SELECT RAISE(ABORT, 'Scenarios are append-only');
END;
CREATE TRIGGER immutable_decision_update BEFORE UPDATE ON decisions BEGIN
    SELECT RAISE(ABORT, 'Decisions are append-only');
END;
CREATE TRIGGER immutable_decision_delete BEFORE DELETE ON decisions BEGIN
    SELECT RAISE(ABORT, 'Decisions are append-only');
END;
