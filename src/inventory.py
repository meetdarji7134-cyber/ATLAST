"""Versioned local inventory intake, append-only positions and as-of model binding."""

import csv
import hashlib
import io
import json
import re
import secrets
import sqlite3
import time
import unicodedata
from collections import Counter
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path

from store import DEFAULT_SITE, StoreError

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "inventory.csv"
UPLOAD_SAMPLE = FIXTURE.with_name("inventory-upload-sample.csv")
FIELDS = ("record_id", "supplier", "part", "quantity", "unit")
POSITION_FIELDS = ("record_id", "facility", "product", "position_kind", "supplier",
                   "quantity", "unit", "effective_at")
POSITION_VERSION = "atlas.inventory.positions.v1"
POSITION_KINDS = {"on_hand", "backup_capacity"}
QUALIFIED_BACKUP = {("fab-a", "chip-x"): {
    "pacific backup": "Pacific Backup",
    "harbor alternate": "Harbor Alternate",
}}
SUPPLIERS = {"formosa foundry": "Formosa Foundry", "pacific backup": "Pacific Backup"}
AMBIGUOUS_SUPPLIERS = {"formosa", "pacific"}
MAX_FILE_BYTES = 256 * 1024
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 16 * 1024
MAX_ROWS = 2000
MAX_QUANTITY = 100_000
PREVIEW_SECONDS = 30 * 60
TYPED_RECORD = (*POSITION_FIELDS, "supplier_key", "line")
SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory_batches (
    case_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    available_hour INTEGER NOT NULL CHECK (available_hour BETWEEN 0 AND 8760),
    filename TEXT NOT NULL,
    accepted_count INTEGER NOT NULL CHECK (accepted_count > 0),
    quarantined_count INTEGER NOT NULL CHECK (quarantined_count >= 0),
    payload TEXT NOT NULL,
    PRIMARY KEY (case_id, site_id, digest),
    FOREIGN KEY (case_id, site_id) REFERENCES facilities(case_id, id)
)
"""


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _timestamp(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value):
        raise ValueError("Effective time must be an ISO 8601 timestamp with an explicit time zone")
    try:
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError) as exc:
        raise ValueError("Effective time must be a valid timestamp") from exc


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _reader(content):
    if len(content) > MAX_FILE_BYTES:
        raise StoreError(413, "Inventory CSV exceeds 256 KiB.")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeError as exc:
        raise StoreError(400, "Inventory CSV must be valid UTF-8 CSV.") from exc
    if "\0" in decoded:
        raise StoreError(400, "Inventory CSV contains a null byte.")
    return csv.reader(io.StringIO(decoded, newline=""), strict=True)


def _rows(reader, fields, *, flexible=False):
    try:
        header = tuple(column.strip().casefold() if flexible else column for column in next(reader, ()))
        if len(set(header)) != len(header):
            raise StoreError(400, "Inventory CSV contains duplicate column headers.")
        if (set(header) != set(fields) if flexible else header != fields):
            raise StoreError(400, "Inventory CSV headers must include exactly: " + ", ".join(fields) + ".")
        rows = []
        for cells in reader:
            if len(rows) == MAX_ROWS:
                raise StoreError(413, "Inventory CSV exceeds 2,000 data rows.")
            rows.append((reader.line_num, cells))
    except csv.Error as exc:
        raise StoreError(400, "Inventory CSV has malformed quoting or fields.") from exc
    return header, rows


def _record_id(value):
    return value.strip().upper()


def preview(content):
    """Validate the original exercise CSV. Untyped legacy rows are audit-only."""
    _, rows = _rows(_reader(content), FIELDS)
    ids = Counter(_record_id(cells[0]) for _, cells in rows if cells)
    accepted = []
    quarantined = []
    for line, raw in rows:
        cells = [cell.strip() for cell in raw]
        errors = []
        if len(cells) != len(FIELDS):
            errors.append("Wrong number of fields")
        else:
            record_id, supplier, part, quantity, unit = cells
            record_id = _record_id(record_id)
            supplier_key = supplier.casefold()
            if not all(cells):
                errors.append("Missing required field")
            if not re.fullmatch(r"INV-[0-9]{3,9}", record_id):
                errors.append("Invalid record ID")
            if ids[record_id] > 1:
                errors.append("Duplicate record ID")
            if supplier_key in AMBIGUOUS_SUPPLIERS:
                errors.append("Ambiguous supplier. Use its full canonical name.")
            elif supplier_key not in SUPPLIERS:
                errors.append("Unknown supplier")
            if part.upper() != "CHIP-X":
                errors.append("Unknown part")
            if unit.casefold() != "lots":
                errors.append("Unit must be lots")
            if not _valid_quantity(quantity):
                errors.append("Quantity must be a whole number from 0 to 100,000")
        if errors:
            quarantined.append(dict(line=line, values=cells, errors=errors))
        else:
            accepted.append(dict(line=line, record_id=record_id, supplier=SUPPLIERS[supplier_key],
                                 part=part.upper(), quantity=int(quantity), unit="lots"))
    return _preview(content, FIXTURE.name, "atlas.inventory.legacy.v1", rows, accepted, quarantined)


def _preview(content, filename, version, rows, accepted, quarantined):
    return dict(digest=hashlib.sha256(content).hexdigest(), filename=filename, version=version,
                total=len(rows), accepted=accepted, quarantined=quarantined)


def fixture_preview():
    return preview(FIXTURE.read_bytes())


def _valid_quantity(value):
    return re.fullmatch(r"[0-9]{1,6}", value) is not None and int(value) <= MAX_QUANTITY


def _formula(value):
    normalized = unicodedata.normalize("NFKC", value)
    return normalized.startswith(("\t", "\r", "\n")) or normalized.lstrip().startswith(("=", "+", "-", "@"))


def _safe_filename(filename, suffix=".csv"):
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    if len(name) > 120 or not name.isprintable() or not name.lower().endswith(suffix):
        raise StoreError(400, f"Choose a {suffix} file with a readable name.")
    return name


def _validated_position(raw, line, state, ids):
    values = {key: value.strip() for key, value in raw.items()}
    record_id = _record_id(values["record_id"])
    supplier = " ".join(values["supplier"].split())
    supplier_key = unicodedata.normalize("NFKC", supplier).casefold()
    position_kind = values["position_kind"].casefold()
    facility = values["facility"].casefold()
    product = values["product"].casefold()
    errors = []
    if not all(values.values()):
        errors.append("Missing required value")
    if any(_formula(cell) for cell in raw.values()):
        errors.append("Spreadsheet formula or control prefix")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,63}", record_id):
        errors.append("Invalid record ID")
    if ids[record_id] > 1:
        errors.append("Duplicate record ID")
    if facility != state["site"]["id"]:
        errors.append("Facility does not match the selected case site")
    if product not in {row["id"] for row in state["products"]}:
        errors.append("Unknown product at the selected site and cutoff")
    if position_kind not in POSITION_KINDS:
        errors.append("Position kind must be on_hand or backup_capacity")
    if len(supplier) > 100 or not supplier.isprintable() or not supplier:
        errors.append("Invalid supplier or inventory location")
    if position_kind == "backup_capacity":
        supplier = QUALIFIED_BACKUP.get((facility, product), {}).get(supplier_key)
        if supplier is None:
            errors.append("Supplier is not qualified for backup at this facility and product")
    if not _valid_quantity(values["quantity"]):
        errors.append("Quantity must be a whole number from 0 to 100,000")
    if values["unit"].casefold() != "lots":
        errors.append("Unit must be lots")
    try:
        effective_at = _timestamp(values["effective_at"])
        if effective_at > _timestamp(state["as_of"]):
            errors.append("Effective time is after the selected replay cutoff")
    except ValueError as exc:
        errors.append(str(exc))
    if errors:
        return None, errors
    return dict(record_id=record_id, supplier=supplier, supplier_key=supplier_key, product=product,
                facility=facility, position_kind=position_kind, quantity=int(values["quantity"]),
                unit="lots", effective_at=effective_at, line=line, part=product.upper()), []


def _position_key(row):
    return tuple(row[key] for key in ("product", "position_kind", "supplier_key", "effective_at"))


def preview_positions(content, filename, state):
    """Validate a user-selected typed CSV against the scope visible at cutoff."""
    filename = _safe_filename(filename)
    header, rows = _rows(_reader(content), POSITION_FIELDS, flexible=True)
    id_column = header.index("record_id")
    ids = Counter(_record_id(cells[id_column]) for _, cells in rows if len(cells) > id_column)
    raw_by_line = dict(rows)
    candidates = []
    quarantined = []
    for line, cells in rows:
        if len(cells) != len(header):
            quarantined.append(dict(line=line, values=cells, errors=["Wrong number of fields"]))
            continue
        record, errors = _validated_position(dict(zip(header, cells)), line, state, ids)
        if errors:
            quarantined.append(dict(line=line, values=cells, errors=errors))
        else:
            candidates.append(record)
    positions = Counter(map(_position_key, candidates))
    accepted = []
    for record in candidates:
        if positions[_position_key(record)] > 1:
            line = record["line"]
            quarantined.append(dict(line=line, values=raw_by_line[line],
                                    errors=["Duplicate position and effective time"]))
        else:
            accepted.append(record)
    quarantined.sort(key=lambda row: row["line"])
    return _preview(content, filename, POSITION_VERSION, rows, accepted, quarantined)


def upload_parts(content_type, body, *, allowed, suffix=".csv"):
    """Decode a bounded browser multipart form with one inventory file."""
    if len(body) > MAX_REQUEST_BYTES:
        raise StoreError(413, "Inventory upload exceeds the request limit.")
    if (len(content_type) > 200 or not content_type.isascii()
            or not content_type.startswith("multipart/form-data;") or "\r" in content_type or "\n" in content_type):
        raise StoreError(415, "Choose a CSV through the ATLAS inventory upload form.")
    header = ("Content-Type: " + content_type + "\r\nMIME-Version: 1.0\r\n\r\n").encode("ascii")
    message = BytesParser(policy=policy.default).parsebytes(header + body)
    if not message.is_multipart() or message.defects or message.get_content_type() != "multipart/form-data":
        raise StoreError(400, "Inventory upload has a malformed multipart boundary.")
    fields = {}
    file = None
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if (part.defects or part.is_multipart() or part.get_content_disposition() != "form-data"
                or part.get("Content-Transfer-Encoding") is not None or len(part.get_all("Content-Disposition", [])) != 1):
            raise StoreError(400, "Inventory upload contains a malformed form part.")
        payload = part.get_payload(decode=True)
        filename = part.get_filename()
        if name == "inventory_file" and filename is not None and file is None:
            if len(payload) > MAX_FILE_BYTES:
                raise StoreError(413, "Inventory CSV exceeds 256 KiB.")
            file = (_safe_filename(filename, suffix), payload)
        elif filename is not None or name not in allowed or name in fields or len(payload) > 1024:
            raise StoreError(400, "Inventory upload contains an unknown or duplicate form field.")
        else:
            try:
                fields[name] = payload.decode("utf-8")
            except UnicodeError as exc:
                raise StoreError(400, "Inventory form fields must be UTF-8.") from exc
    if file is None:
        raise StoreError(400, f"Choose a single {suffix} file.")
    return fields, *file


def initialize(store):
    """Apply this subsystem's additive migration under one SQLite writer lock."""
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(SCHEMA)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(inventory_batches)")}
        if "payload_digest" not in columns:
            db.execute("ALTER TABLE inventory_batches ADD COLUMN payload_digest TEXT")
        if "ingested_at" not in columns:
            db.execute("ALTER TABLE inventory_batches ADD COLUMN ingested_at TEXT")
        migration = Path(__file__).with_name("inventory_schema.sql").read_text(encoding="utf-8")
        statement = ""
        for line in migration.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""


def _checked_payload(batch):
    try:
        payload = json.loads(batch["payload"])
        if (not isinstance(payload, dict) or payload.get("digest") != batch["digest"]
                or (batch["payload_digest"] is not None and _digest(payload) != batch["payload_digest"])):
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise StoreError(409, "Inventory ledger failed its payload integrity check.") from exc
    return payload


def confirmed(store, case_id, site_id, hours, *, db=None):
    manager = closing(store.connect()) if db is None else nullcontext(db)
    with manager as lookup:
        batches = lookup.execute(
            """SELECT digest, available_hour, filename, accepted_count, quarantined_count, payload,
                      payload_digest, ingested_at
               FROM inventory_batches WHERE case_id=? AND site_id=? AND available_hour<=?
               ORDER BY available_hour, digest""",
            (case_id, site_id, hours),
        ).fetchall()
    return [dict(batch) | {"payload": _checked_payload(batch)} for batch in batches]


def _existing_batch(db, case_id, site_id, hours, supplied_digest):
    existing = db.execute(
        "SELECT available_hour FROM inventory_batches WHERE case_id=? AND site_id=? AND digest=?",
        (case_id, site_id, supplied_digest),
    ).fetchone()
    if existing is not None and existing["available_hour"] > hours:
        raise StoreError(409, "This import cannot be confirmed at the selected checkpoint.")
    return existing is not None


def _save_batch(db, case_id, site_id, hours, data):
    db.execute(
        """INSERT INTO inventory_batches
           (case_id,site_id,digest,available_hour,filename,accepted_count,quarantined_count,payload,
            payload_digest,ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (case_id, site_id, data["digest"], hours, data["filename"], len(data["accepted"]),
         len(data["quarantined"]), _json(data), _digest(data), _utc_now()),
    )


def confirm(store, case_id, site_id, hours, supplied_digest):
    """Keep the exercise fixture workflow for existing demonstrations and tests."""
    if site_id != DEFAULT_SITE:
        raise StoreError(400, "This fixture belongs to Fab A.")
    store.view(case_id, hours, site_id)
    data = fixture_preview()
    if supplied_digest != data["digest"] or not data["accepted"]:
        raise StoreError(409, "The inventory fixture changed or contains no accepted rows. Preview it again.")
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if _existing_batch(db, case_id, site_id, hours, supplied_digest):
            return False
        _save_batch(db, case_id, site_id, hours, data)
    return True


def _check_visible_collisions(db, case_id, site_id, hours, preview):
    confirmed_rows = db.execute(
        """SELECT p.record_id, p.product, p.position_kind, p.supplier_key, p.effective_at
           FROM inventory_positions p JOIN inventory_batches b
             ON (p.case_id, p.site_id, p.batch_digest) = (b.case_id, b.site_id, b.digest)
           WHERE p.case_id=? AND p.site_id=? AND b.available_hour<=? AND p.batch_digest!=?""",
        (case_id, site_id, hours, preview["digest"]),
    ).fetchall()
    ids = {row["record_id"] for row in confirmed_rows}
    keys = {_position_key(row) for row in confirmed_rows}
    accepted = []
    for row in preview["accepted"]:
        if row["record_id"] in ids or _position_key(row) in keys:
            preview["quarantined"].append(dict(line=row["line"], values=[str(row[key]) for key in POSITION_FIELDS],
                                               errors=["Record or effective position is already confirmed"]))
        else:
            accepted.append(row)
    preview["accepted"] = accepted
    preview["quarantined"].sort(key=lambda row: row["line"])


def stage(store, case_id, site_id, hours, filename, content):
    state = store.view(case_id, hours, site_id)
    data = preview_positions(content, filename, state)
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _check_visible_collisions(db, case_id, site_id, hours, data)
        db.execute("DELETE FROM inventory_previews WHERE expires_at <= ?", (now,))
        if data["accepted"]:
            db.execute(
                "INSERT INTO inventory_previews VALUES (?,?,?,?,?,?,?,?)",
                (token, case_id, site_id, hours, data["digest"], _json(data), _digest(data),
                 now + PREVIEW_SECONDS),
            )
            db.execute(
                """DELETE FROM inventory_previews WHERE token IN (
                       SELECT token FROM inventory_previews WHERE case_id=? AND site_id=?
                       ORDER BY expires_at DESC, rowid DESC LIMIT -1 OFFSET 16
                   )""",
                (case_id, site_id),
            )
    return data | {"staging_token": token if data["accepted"] else None}


def _save_position(db, case_id, site_id, batch_digest, row):
    records = {key: row[key] for key in TYPED_RECORD}
    db.execute(
        """INSERT INTO inventory_positions
           (case_id,site_id,batch_digest,record_id,position_kind,product,supplier,supplier_key,quantity,unit,
            effective_at,line,record_digest) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (case_id, site_id, batch_digest, row["record_id"], row["position_kind"], row["product"],
         row["supplier"], row["supplier_key"], row["quantity"], row["unit"], row["effective_at"], row["line"],
         _digest(records)),
    )


def confirm_staged(store, case_id, site_id, hours, staging_token, digest):
    """Confirm exactly the reviewed data and checkpoint, or preserve the prior write on retry."""
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        preview_row = db.execute(
            """SELECT digest, payload, payload_digest FROM inventory_previews
               WHERE token=? AND case_id=? AND site_id=? AND available_hour=? AND digest=? AND expires_at>?""",
            (staging_token, case_id, site_id, hours, digest, int(time.time())),
        ).fetchone()
        if preview_row is None:
            raise StoreError(409, "Preview this CSV at the selected checkpoint before confirming it.")
        if _existing_batch(db, case_id, site_id, hours, digest):
            return False
        data = _checked_payload(preview_row)
        if data.get("version") != POSITION_VERSION:
            raise StoreError(409, "This inventory preview uses an unsupported version. Preview it again.")
        try:
            _save_batch(db, case_id, site_id, hours, data)
            for row in data["accepted"]:
                _save_position(db, case_id, site_id, digest, row)
        except sqlite3.IntegrityError as exc:
            raise StoreError(409, "Inventory positions changed since preview. Review the CSV again.") from exc
    return True


def _active_positions(db, case_id, site_id, hours, product, cutoff):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_positions'").fetchone():
        return []
    rows = db.execute(
        """WITH eligible AS (
               SELECT p.*, b.available_hour, b.ingested_at,
                      row_number() OVER (
                          PARTITION BY p.position_kind, p.supplier_key
                          ORDER BY p.effective_at DESC, b.available_hour DESC, p.record_id
                      ) AS rank
               FROM inventory_positions p JOIN inventory_batches b
                 ON (p.case_id, p.site_id, p.batch_digest) = (b.case_id, b.site_id, b.digest)
               WHERE p.case_id=? AND p.site_id=? AND p.product=? AND p.effective_at<=? AND b.available_hour<=?
           )
           SELECT * FROM eligible WHERE rank=1 ORDER BY position_kind, supplier_key""",
        (case_id, site_id, product, cutoff, hours),
    ).fetchall()
    records = []
    for row in rows:
        record = {key: row["site_id"] if key == "facility" else row[key] for key in TYPED_RECORD}
        if _digest(record) != row["record_digest"]:
            raise StoreError(409, "Inventory position failed its record integrity check.")
        records.append(record | {key: row[key] for key in ("batch_digest", "available_hour", "ingested_at", "record_digest")})
    return records


def reconcile(store, case_id, site_id, hours, product, manual_inputs, mode="manual", *, db=None, state=None):
    """Resolve stock and capacity from one cutoff, with immutable references for snapshots."""
    if mode not in ("manual", "inventory"):
        raise StoreError(400, "Choose manual inputs or confirmed inventory.")
    if state is None:
        state = store.view(case_id, hours, site_id)
    if product not in {item["id"] for item in state["products"]}:
        raise StoreError(404, "Product is unavailable at the selected site and cutoff.")
    cutoff = _timestamp(state["as_of"])
    manager = closing(store.connect()) if db is None else nullcontext(db)
    with manager as lookup:
        positions = _active_positions(lookup, case_id, site_id, hours, product, cutoff)
    inputs = dict(manual_inputs)
    fields = {}
    for field, kind in (("stock", "on_hand"), ("capacity", "backup_capacity")):
        records = [row for row in positions if row["position_kind"] == kind]
        quantity = sum(row["quantity"] for row in records) if records else None
        value = quantity if mode == "inventory" and quantity is not None else inputs[field]
        if not 0 <= value <= MAX_QUANTITY:
            raise StoreError(409, f"Combined {field} exceeds the model range. Enter an explicit manual value.")
        source = "confirmed_inventory" if mode == "inventory" and records else "manual_assumption"
        if mode == "manual" and quantity is not None:
            source = "manual_override"
        fields[field] = dict(value=value, unit="lots", source=source,
                             confirmed_quantity=quantity, records=records)
        inputs[field] = value
    return dict(inputs=inputs, mode=mode, product=product, fields=fields, cutoff=state["as_of"],
                aggregation="latest effective snapshot for each qualified supplier or stock location")


def spreadsheet_cell(value):
    return "'" + value if isinstance(value, str) and _formula(value) else value


def spreadsheet(batches):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    extras = ("facility", "product", "position_kind", "effective_at")
    writer.writerow((*FIELDS, *extras, "batch_digest", "ingested_at", "exercise_hour"))
    for batch in batches:
        for row in batch["payload"]["accepted"]:
            cells = [spreadsheet_cell(row.get(name, "")) for name in (*FIELDS, *extras)]
            writer.writerow([*cells, batch["digest"], batch["ingested_at"], batch["available_hour"]])
    return output.getvalue()
