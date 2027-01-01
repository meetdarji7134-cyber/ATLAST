"""Regression coverage across the V1 route and database boundaries."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.parse import urlencode

from engine import simulate
from evidence import digest
from inventory import UPLOAD_SAMPLE
from ontology import traverse
from store import CASE_ID, DEFAULT_SITE, Store, StoreError
from tests.test_app import running_server


class V1Routes(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        service = running_server(Path(tmp.name) / "case.sqlite3")
        self.server = service.__enter__()
        self.addCleanup(service.__exit__, None, None, None)

    def request(self, path, status=200, *, form=None, file=None):
        headers = {}
        body = None
        if form is not None:
            fields = {"csrf": self.server.csrf, "hours": "24", **form}
            headers = {"Origin": self.server.origin}
            if file is not None:
                boundary = "ATLAS-test-boundary"
                headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
                body = b"".join(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                    for key, value in fields.items()
                )
                body += (f'--{boundary}\r\nContent-Disposition: form-data; name="inventory_file"; '
                         f'filename="test.csv"\r\nContent-Type: text/csv\r\n\r\n').encode()
                body += file + f"\r\n--{boundary}--\r\n".encode()
            else:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                body = urlencode(fields)
        connection = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            connection.request("POST" if form is not None else "GET", path, body, headers)
            response = connection.getresponse()
            data = response.read().decode("utf-8")
            self.assertEqual(response.status, status, (path, data[:440]))
            return data
        finally:
            connection.close()

    def state(self, suffix=""):
        return json.loads(self.request("/api/case" + suffix))

    def test_genuine_upload_changes_only_the_explicit_bound_inputs(self):
        html = self.request("/inventory/upload", form={}, file=UPLOAD_SAMPLE.read_bytes())
        self.assertIn("Confirm 3 accepted rows", html)
        fields = {key: re.search(rf'name="{key}" value="([^"]+)"', html).group(1)
                  for key in ("digest", "staging_token")}
        self.request("/inventory/confirm", 303, form=fields)
        resolved = self.state("?hours=24&mode=inventory")
        self.assertEqual(resolved["scenario_inputs"], {"days": 14, "stock": 450, "capacity": 590})
        self.assertEqual(resolved["plan"], simulate(14, 450, 590))
        self.assertEqual(self.state("?hours=0&mode=inventory")["plan"], simulate())
        self.assertEqual(self.state("?hours=24&mode=manual")["plan"], simulate())
        self.request("/propose", 303, form={"mode": "inventory", "request_id": "bound", "reason": "Use reconciled positions"})
        snapshot = self.state("?hours=24")["decisions"][0]["snapshot"]
        self.assertEqual(snapshot["inputs"], resolved["scenario_inputs"])
        self.assertEqual(snapshot["inventory_binding"]["fields"]["stock"]["source"], "confirmed_inventory")
        self.assertTrue(snapshot["inventory_binding"]["fields"]["stock"]["records"][0]["batch_digest"])

    def test_scope_creation_outcome_and_rewind(self):
        self.request("/case/create", 303, form={"new_case": "release-exercise", "title": "Release exercise",
                                               "request_id": "create-v1"})
        self.assertEqual(self.state("?case=release-exercise")["case"]["template_id"], CASE_ID)
        self.request("/propose", 303, form={"case": "release-exercise", "request_id": "exercise-propose",
                                             "reason": "Compare modeled losses"})
        new_case = "?case=release-exercise&hours="
        proposal_id = self.state(new_case + "24")["decisions"][0]["id"]
        self.assertEqual(self.state("?hours=24")["decisions"], [])
        self.request("/review", 303, form={"case": "release-exercise", "role": "reviewer", "outcome": "accepted",
                                            "decision_id": proposal_id, "request_id": "exercise-review", "reason": "Authorize simulation"})
        self.request("/outcome", 409, form={"case": "release-exercise", "role": "reviewer",
                                            "decision_id": proposal_id, "request_id": "too-early",
                                            "resulting_days": "6", "reason": "Future duration"})
        self.request("/outcome", 303, form={"case": "release-exercise", "role": "reviewer", "hours": "384",
                                             "decision_id": proposal_id, "request_id": "exercise-outcome",
                                             "resulting_days": "6", "reason": "Synthetic follow-up"})
        self.assertEqual(self.state(new_case + "24")["outcomes"], [])
        later = self.state(new_case + "384")
        follow_up = later["outcomes"][0]
        self.assertTrue(follow_up["synthetic"])
        self.assertIn(follow_up["id"], {item["id"] for item in
                      traverse(later["ontology"], "chip-x")["objects"]})
        self.assertEqual(follow_up["evaluated_cost_usd"], 82000)
        self.assertEqual(follow_up["no_order_cost_usd"], 0)

    def test_dynamic_routes_and_scoped_disclosures(self):
        for path in ("/global", "/ontology", "/lab", "/investigate", "/decisions", "/data", "/evaluation"):
            self.assertIn("ATLAS", self.request(path + "?hours=24"))
        self.assertIn("AtlasGeo", self.request("/static/geo.js"))
        self.request("/static/../engine.py", 404)
        self.assertEqual(self.state("?hours=48")["public_disclosures"], [])
        self.assertTrue(self.state("?hours=384")["public_disclosures"])
        response = json.loads(self.request("/api/investigate?hours=24&q=" + urlencode(
            {"x": "What changes if downtime is six days?"}).split("=", 1)[1]))
        self.assertEqual(response["status"], "answered")


class AdditionalIntegrity(TestCase):
    def test_cycle_and_overlapping_order_paths(self):
        kinds = {"a": "facility", "b": "product", "c": "customer order"}
        graph = {"objects": [{"id": key, "kind": kind} for key, kind in kinds.items()],
                 "relationships": [{"id": start + end, "origin_id": start, "target_id": end}
                                   for start, end in (("a", "b"), ("b", "a"), ("a", "c"), ("b", "c"))]}
        result = traverse(graph, "a")
        self.assertEqual(result["orders"], ["c"])
        self.assertTrue(result["has_cycle"])

    def test_failed_schema_transaction_rolls_back(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "case.sqlite3"
            with closing(sqlite3.connect(path)) as db, db:
                Store._migrate_v1(db)
                db.execute("CREATE TABLE operational_authorizations (obstruction TEXT)")
            with self.assertRaises(sqlite3.OperationalError):
                Store(path)
            with closing(sqlite3.connect(path)) as db, db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='recorded_outcomes'").fetchone())
                db.execute("DROP TABLE operational_authorizations")
            self.assertIsNotNone(Store(path).view(CASE_ID, 24))

    def test_missing_evidence_and_model_schema_are_rejected_even_with_valid_digest(self):
        with TemporaryDirectory() as directory:
            for problem in ("evidence", "model"):
                store = Store(Path(directory) / (problem + ".sqlite3"))
                store.propose(CASE_ID, 24, DEFAULT_SITE, {"days": 14, "stock": 600, "capacity": 800},
                              "analyst", "proof", "Verify snapshot")
                with closing(store.connect()) as db, db:
                    db.execute("DROP TRIGGER immutable_scenario_update")
                    snapshot = json.loads(db.execute("SELECT snapshot FROM scenarios").fetchone()[0])
                    if problem == "evidence":
                        snapshot["evidence_ids"].append("missing-record")
                        snapshot["evidence_digests"]["missing-record"] = "f" * 64
                    else:
                        snapshot["model_record"]["schema"] = "future-unsupported"
                    db.execute("UPDATE scenarios SET snapshot=?,content_digest=?",
                               (json.dumps(snapshot), digest(snapshot)))
                with self.assertRaisesRegex(StoreError, "integrity"):
                    store.view(CASE_ID, 24)
