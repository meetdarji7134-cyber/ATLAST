"""Regression tests for defects reproduced with the ATLAS 1.2 baseline."""

from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ontology import graph_at
from store import CASE_ID, DEFAULT_SITE, Store


class CoreAudit(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "audit.sqlite3")

    def test_effective_and_expired_relationships_are_gated(self):
        with closing(self.store.connect()) as db, db:
            db.execute(
                """UPDATE relationships SET effective_at=?, effective_until=?
                   WHERE case_id=? AND facility_id=? AND kind='manufactures'""",
                ("2024-04-03T20:00:00-04:00", "2024-04-04T03:00:00Z", CASE_ID, DEFAULT_SITE),
            )
        def active(hour):
            view = self.store.view(CASE_ID, hour, DEFAULT_SITE)
            rows = [edge for edge in view["relationships"] if edge["kind"] == "manufactures"]
            graph = [edge for edge in graph_at(view)["relationships"] if edge["kind"] == "manufactures"]
            self.assertEqual(len(rows), len(graph))
            return bool(rows)
        self.assertFalse(active(24))
        self.assertTrue(active(25))
        self.assertFalse(active(28))

    def test_unrelated_synthetic_case_has_no_borrowed_ontology(self):
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO cases VALUES ('separate', 'Separate case', '2024-04-02T23:58:12Z', 1)")
            db.execute("INSERT INTO facilities VALUES ('separate', 'fab-a', 'Harbor Warehouse', 'A different site', 0, 1, 0)")
        site = graph_at(self.store.view("separate", 24, DEFAULT_SITE))
        labels = {item["label"] for item in site["objects"]}
        self.assertIn("Harbor Warehouse", labels)
        self.assertNotIn("Atlas Semiconductor", labels)
        self.assertNotIn("Chip X", labels)

    def test_incomplete_migration_rolls_back(self):
        with closing(self.store.connect()) as db:
            with self.assertRaises(RuntimeError), db, patch("store.Path") as sql:
                sql.return_value.with_name.return_value.read_text.return_value = (
                    "CREATE TABLE audit_good (id INTEGER);\nCREATE TABLE audit_truncated (\n"
                )
                db.execute("BEGIN IMMEDIATE")
                Store._apply_schema(db, "migration.sql")
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='audit_good'").fetchone())
