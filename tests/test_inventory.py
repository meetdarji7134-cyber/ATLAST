"""Regression coverage for cutoff-scoped uploaded inventory and model binding."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from engine import simulate
import inventory
from store import CASE_ID, DEFAULT_SITE, Store, StoreError

PRODUCT = "chip-x"
MANUAL = {"days": 14, "stock": 600, "capacity": 800}
HEADER = ",".join(inventory.POSITION_FIELDS) + "\n"
EFFECTIVE = "2024-04-02T23:00:00Z"


def csv_data(*rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(inventory.POSITION_FIELDS)
    writer.writerows(rows)
    return output.getvalue().encode()


def position(id_, *, kind="on_hand", quantity=450, supplier="Fab A stores", when=EFFECTIVE,
             site=DEFAULT_SITE, product=PRODUCT, unit="lots"):
    return id_, site, product, kind, supplier, quantity, unit, when


def multipart(fields, file_fragments):
    boundary = "atlas-test-boundary"
    body = bytearray()
    for name, value in fields:
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                    f'{value}\r\n'.encode())
    for name, filename, content in file_fragments:
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                    f'filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n'.encode())
        body.extend(content + b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return "multipart/form-data; boundary=" + boundary, bytes(body)


class InventoryIntakeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "inventory.db"
        self.store = Store(self.db_path)
        inventory.initialize(self.store)

    def stage(self, *rows, hours=24):
        return inventory.stage(self.store, CASE_ID, DEFAULT_SITE, hours, "uploaded.csv", csv_data(*rows))

    def confirm(self, preview, hours=24):
        return inventory.confirm_staged(self.store, CASE_ID, DEFAULT_SITE, hours,
                                        preview["staging_token"], preview["digest"])

    def binding(self, hours=24, mode="inventory"):
        return inventory.reconcile(self.store, CASE_ID, DEFAULT_SITE, hours, PRODUCT, MANUAL, mode)

    def test_unseen_browser_csv_bytes_have_a_typed_model_effect(self):
        content = csv_data(position("NEW-11", quantity=125),
                           position("NEW-12", kind="backup_capacity", quantity=400, supplier="Pacific Backup"))
        content_type, body = multipart([("hours", "24"), ("csrf", "token")],
                                       [("inventory_file", "unseen.csv", content)])
        fields, filename, uploaded = inventory.upload_parts(content_type, body, allowed={"hours", "csrf"})
        self.assertEqual(fields, {"hours": "24", "csrf": "token"})
        self.assertEqual(uploaded, content)
        staged = inventory.stage(self.store, CASE_ID, DEFAULT_SITE, 24, filename, uploaded)
        self.assertEqual(len(staged["accepted"]), 2)
        self.assertTrue(self.confirm(staged))
        bound = self.binding()
        self.assertEqual(bound["inputs"], {"days": 14, "stock": 125, "capacity": 400})
        self.assertNotEqual(simulate(**bound["inputs"]), simulate(**MANUAL))
        self.assertEqual(bound["fields"]["stock"]["records"][0]["record_id"], "NEW-11")
        self.assertEqual(bound["fields"]["stock"]["records"][0]["batch_digest"], staged["digest"])
        self.assertEqual(bound["fields"]["capacity"]["records"][0]["position_kind"], "backup_capacity")
        self.assertEqual(bound["fields"]["capacity"]["source"], "confirmed_inventory")
        manual = self.binding(mode="manual")
        self.assertEqual(manual["inputs"], MANUAL)
        self.assertEqual(manual["fields"]["stock"]["source"], "manual_override")
        self.assertEqual(manual["fields"]["stock"]["confirmed_quantity"], 125)
        self.assertEqual(self.binding(hours=0)["inputs"], MANUAL)
        self.assertEqual(self.binding(hours=0)["fields"]["stock"]["source"], "manual_assumption")

    def test_preview_quarantines_bad_rows_and_requires_explicit_meaning(self):
        data = csv_data(
            position("GOOD"),
            position("ZERO", kind="backup_capacity", supplier="Harbor Alternate", quantity=0),
            position("DUP", supplier="Warehouse 2"),
            position("dup", supplier="Warehouse 3"),
            position("BAD-UNIT", unit="wafers"),
            position("BAD-QTY", quantity=-2),
            position("BIG", quantity=100001),
            position("DECIMAL", quantity="3.5"),
            position("WRONG-FAB", site="fab-b"),
            position("WRONG-PRODUCT", product="chip-y"),
            position("PLANNED", when="2024-04-05T00:00:00Z"),
            position("NO-ZONE", when="2024-04-02T23:00:00"),
            position("UNKNOWN-BACKUP", kind="backup_capacity", supplier="Inland Candidate"),
            position("FORMULA", supplier="\t=8+4"),
            position("POSITION-1", supplier="Dup location"),
            position("POSITION-2", supplier="dup LOCATION"),
        )
        staged = inventory.stage(self.store, CASE_ID, DEFAULT_SITE, 24, "typed.csv", data)
        self.assertEqual([row["record_id"] for row in staged["accepted"]], ["GOOD", "ZERO"])
        reasons = " ".join(error for row in staged["quarantined"] for error in row["errors"])
        for phrase in ("Duplicate record ID", "Unit must be lots", "Quantity must be a whole number",
                       "selected case site", "Unknown product", "after the selected replay cutoff",
                       "with an explicit time zone", "Supplier is not qualified",
                       "Spreadsheet formula", "Duplicate position and effective time"):
            self.assertIn(phrase, reasons, phrase)
        self.confirm(staged)
        self.assertEqual(self.binding()["inputs"]["capacity"], 0)
        self.assertEqual(self.binding()["fields"]["capacity"]["source"], "confirmed_inventory")

    def test_invalid_multipart_and_csv_bounds(self):
        state = self.store.view(CASE_ID, 24, DEFAULT_SITE)
        for invalid, message, status in (
            (b"\xff", "UTF-8", 400),
            (b"\x00", "null byte", 400),
            (HEADER.replace("facility", "record_id").encode(), "duplicate column", 400),
            (HEADER.encode() + b'"unterminated', "malformed quoting", 400),
            (b"x" * (inventory.MAX_FILE_BYTES + 1), "256 KiB", 413),
            (HEADER.encode() + b"X\n" * (inventory.MAX_ROWS + 1), "2,000 data rows", 413),
        ):
            with self.subTest(message=message):
                with self.assertRaisesRegex(StoreError, message) as failure:
                    inventory.preview_positions(invalid, "test.csv", state)
                self.assertEqual(failure.exception.status, status)
        staged = inventory.preview_positions(HEADER.encode() + b"ONLY-A-RECORD-ID\n", "test.csv", state)
        self.assertEqual(staged["quarantined"][0]["errors"], ["Wrong number of fields"])
        bom = inventory.preview_positions(b"\xef\xbb\xbf" + csv_data(position("BOM")), "test.csv", state)
        self.assertEqual(bom["accepted"][0]["record_id"], "BOM")
        content_type, body = multipart([("hours", "0"), ("hours", "24")],
                                       [("inventory_file", "test.csv", HEADER.encode())])
        with self.assertRaisesRegex(StoreError, "duplicate"):
            inventory.upload_parts(content_type, body, allowed={"hours"})
        with self.assertRaisesRegex(StoreError, "malformed multipart"):
            inventory.upload_parts(content_type, b"x", allowed={"hours"})
        with self.assertRaisesRegex(StoreError, "request limit"):
            inventory.upload_parts(content_type, b"x" * (inventory.MAX_REQUEST_BYTES + 1), allowed={"hours"})

    def test_staging_is_checkpoint_bound_persistent_and_idempotent(self):
        old = self.stage(position("STOCK-1", quantity=500), hours=0)
        with self.assertRaisesRegex(StoreError, "selected checkpoint"):
            self.confirm(old, hours=24)
        self.store = Store(self.db_path)
        inventory.initialize(self.store)
        self.assertTrue(self.confirm(old, hours=0))
        self.assertFalse(self.confirm(old, hours=0))
        repeat = self.stage(position("STOCK-1", quantity=500))
        self.assertFalse(self.confirm(repeat))
        later = self.stage(position("STOCK-2", quantity=130, when="2024-04-03T18:00:00+08:00"),
                           position("BACK-2", kind="backup_capacity", quantity=810, supplier="Pacific Backup"))
        self.assertTrue(self.confirm(later))
        self.assertEqual(self.binding(hours=0)["inputs"]["stock"], 500)
        self.assertEqual(self.binding(hours=0)["fields"]["capacity"]["source"], "manual_assumption")
        self.assertEqual(self.binding()["inputs"], {"days": 14, "stock": 130, "capacity": 810})
        self.assertEqual(self.binding()["fields"]["stock"]["records"][0]["effective_at"],
                         "2024-04-03T10:00:00.000000Z")
        self.assertEqual(len(inventory.confirmed(self.store, CASE_ID, DEFAULT_SITE, 24)), 2)
        collision = self.stage(position("STOCK-2", quantity=900))
        self.assertEqual(collision["accepted"], [])
        self.assertIn("already confirmed", collision["quarantined"][0]["errors"][0])

    def test_racing_overlapping_batches_roll_back_entire_loser(self):
        first = self.stage(position("POS-A1"), position("POS-A2", supplier="Secondary A"))
        second = self.stage(position("POS-B1"), position("POS-B2", supplier="Secondary B"))

        def attempt(preview):
            try:
                return self.confirm(preview)
            except StoreError as error:
                return error.status

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertCountEqual(workers.map(attempt, (first, second)), [True, 409])
        batches = inventory.confirmed(self.store, CASE_ID, DEFAULT_SITE, 24)
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]["payload"]["accepted"]), 2)
        self.assertEqual(len(self.binding()["fields"]["stock"]["records"]), 2)

    def test_legacy_database_migration_preserves_audit_only_rows(self):
        legacy_path = self.db_path.with_name("legacy.db")
        data = inventory.fixture_preview()
        with closing(sqlite3.connect(legacy_path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            Store._migrate_v1(db)
            db.execute(inventory.SCHEMA)
            db.execute("INSERT INTO inventory_batches VALUES (?,?,?,?,?,?,?,?)",
                       (CASE_ID, DEFAULT_SITE, data["digest"], 24, data["filename"], 2, 10, json.dumps(data)))
        legacy = Store(legacy_path)
        inventory.initialize(legacy)
        inventory.initialize(legacy)
        batch = inventory.confirmed(legacy, CASE_ID, DEFAULT_SITE, 24)[0]
        self.assertIsNone(batch["ingested_at"])
        self.assertEqual(batch["accepted_count"], 2)
        result = inventory.reconcile(legacy, CASE_ID, DEFAULT_SITE, 24, PRODUCT, MANUAL, "inventory")
        self.assertEqual(result["inputs"], MANUAL)
        self.assertFalse(inventory.confirm(legacy, CASE_ID, DEFAULT_SITE, 24, data["digest"]))
        exported = inventory.spreadsheet([batch])
        self.assertIn("INV-100", exported)
        self.assertNotIn("=7+3", exported)
        for value in ("+3", "\tplain", "  @SUM(1)", "＝2"):
            self.assertEqual(inventory.spreadsheet_cell(value), "'" + value)

    def test_integrity_failures_are_not_used_as_inputs(self):
        self.confirm(self.stage(position("TAMPER")))
        with closing(self.store.connect()) as db, db:
            db.execute("DROP TRIGGER inventory_position_immutable_update")
            db.execute("UPDATE inventory_positions SET quantity=7 WHERE record_id='TAMPER'")
        with self.assertRaisesRegex(StoreError, "record integrity"):
            self.binding()
        with closing(self.store.connect()) as db, db:
            db.execute("DROP TRIGGER inventory_batch_immutable_update")
            db.execute("UPDATE inventory_batches SET payload=json_set(payload,'$.filename','changed.csv')")
        with self.assertRaisesRegex(StoreError, "payload integrity"):
            inventory.confirmed(self.store, CASE_ID, DEFAULT_SITE, 24)


if __name__ == "__main__":
    unittest.main()
