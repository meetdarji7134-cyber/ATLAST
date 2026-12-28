CREATE TABLE IF NOT EXISTS inventory_positions (
    case_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    batch_digest TEXT NOT NULL,
    record_id TEXT NOT NULL,
    position_kind TEXT NOT NULL CHECK (position_kind IN ('on_hand', 'backup_capacity')),
    product TEXT NOT NULL,
    supplier TEXT NOT NULL,
    supplier_key TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity BETWEEN 0 AND 100000),
    unit TEXT NOT NULL CHECK (unit = 'lots'),
    effective_at TEXT NOT NULL,
    line INTEGER NOT NULL CHECK (line > 1),
    record_digest TEXT NOT NULL CHECK (length(record_digest) = 64),
    PRIMARY KEY (case_id, site_id, record_id),
    UNIQUE (case_id, site_id, product, position_kind, supplier_key, effective_at),
    FOREIGN KEY (case_id, site_id, batch_digest) REFERENCES inventory_batches(case_id, site_id, digest),
    FOREIGN KEY (case_id, site_id, product) REFERENCES products(case_id, facility_id, id)
);

CREATE INDEX IF NOT EXISTS inventory_positions_replay
    ON inventory_positions (case_id, site_id, product, position_kind, supplier_key, effective_at DESC);

CREATE TABLE IF NOT EXISTS inventory_previews (
    token TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour BETWEEN 0 AND 8760),
    digest TEXT NOT NULL CHECK (length(digest) = 64),
    payload TEXT NOT NULL,
    payload_digest TEXT NOT NULL CHECK (length(payload_digest) = 64),
    expires_at INTEGER NOT NULL,
    FOREIGN KEY (case_id, site_id) REFERENCES facilities(case_id, id)
);

CREATE INDEX IF NOT EXISTS inventory_previews_scope
    ON inventory_previews (case_id, site_id, expires_at DESC);

CREATE TRIGGER IF NOT EXISTS inventory_batch_immutable_update
BEFORE UPDATE ON inventory_batches
BEGIN
    SELECT RAISE(ABORT, 'Inventory batches are immutable');
END;
CREATE TRIGGER IF NOT EXISTS inventory_batch_immutable_delete
BEFORE DELETE ON inventory_batches
BEGIN
    SELECT RAISE(ABORT, 'Inventory batches are immutable');
END;
CREATE TRIGGER IF NOT EXISTS inventory_position_immutable_update
BEFORE UPDATE ON inventory_positions
BEGIN
    SELECT RAISE(ABORT, 'Inventory positions are immutable');
END;
CREATE TRIGGER IF NOT EXISTS inventory_position_immutable_delete
BEFORE DELETE ON inventory_positions
BEGIN
    SELECT RAISE(ABORT, 'Inventory positions are immutable');
END;
