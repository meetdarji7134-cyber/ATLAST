"""HTTP regression and workflow checks against an isolated loopback server."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.parse import urlencode

from app import CaseServer
from engine import simulate
from inventory import fixture_preview, preview, spreadsheet_cell


@contextmanager
def running_server(path):
    with CaseServer(0, path, quiet=True) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


class Workflow(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "test.sqlite3"
        self.service = running_server(self.path)
        self.server = self.service.__enter__()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.service.__exit__(None, None, None)

    def request(self, path, status=200, *, payload=None, headers=None, server=None):
        server = server or self.server
        connection = HTTPConnection(*server.server_address, timeout=5)
        try:
            request_headers = dict(headers or {})
            if payload is None:
                connection.request("GET", path, headers=request_headers)
            else:
                request_headers = {"Content-Type": "application/x-www-form-urlencoded",
                                   "Origin": server.origin, **request_headers}
                connection.request("POST", path, urlencode(payload), request_headers)
            response = connection.getresponse()
            body = response.read().decode("utf-8")
            self.assertEqual(response.status, status, body[:1000])
            return body, dict(response.getheaders())
        finally:
            connection.close()

    def get_json(self, path="/api/case", server=None):
        return json.loads(self.request(path, server=server)[0])

    def post(self, route, status, *, headers=None, **fields):
        payload = {"csrf": self.server.csrf, "hours": "24", "site": "fab-a",
                   "role": "analyst", **fields}
        return self.request(route, status, payload=payload, headers=headers)

    def propose(self, request_id="test-proposal-0001", **fields):
        return self.post("/propose", 303, request_id=request_id, reason="Test alternate source", **fields)

    def decision_at_24(self):
        return self.get_json("/api/case?hours=24")["decisions"][0]

    def test_api_and_replay_regression(self):
        for hour, count in [(0, 1), (24, 2), (48, 2), (384, 3), (0, 1)]:
            data = self.get_json(f"/api?hours={hour}")
            self.assertEqual(len(data["replay"]["evidence"]), count)
            self.assertEqual(data["replay"]["status"] == "stale", hour == 48)
            self.assertEqual(data["plan"]["savings"], 63000)
            self.assertIn("$63,000.00", self.request(f"/?hours={hour}")[0])
        for query in ("days=-1", "hours=1", "stock=1&stock=2", "capacity=abc", "hours=",
                      "days=%FF", "case=another-case", "extra=1"):
            self.request("/api?" + query, 400)
        self.request("/engine.py", 404)
        self.request("/.atlas/case.sqlite3", 404)

    def test_case_scope_cutoff_and_economics(self):
        for args in ("", "?hours=384", "?hours=48"):
            self.assertEqual(self.get_json("/api/case" + args)["plan"], simulate())
        after = self.get_json("/api/case?hours=384")
        self.assertIn("tsmc-call", {record["id"] for record in after["observations"]})
        rewind = self.get_json("/api/case?hours=48")
        self.assertNotIn("tsmc-call", {record["id"] for record in rewind["observations"]})
        self.assertFalse(rewind["approval"]["allowed"])
        sources = {source["id"]: source for source in rewind["sources"]}
        self.assertNotEqual(sources["operations-a"]["state"], sources["usgs"]["state"])
        self.assertEqual(sources["operations-a"]["last_good_hour"], 24)
        other_site = self.get_json("/api/case?site=fab-b")
        self.assertIsNone(other_site["plan"])
        self.assertNotEqual(rewind["products"], other_site["products"])
        self.assertNotIn("fab-a-intake", {record["id"] for record in other_site["observations"]})
        for query in ("days=6", "capacity=0", "stock=100000"):
            self.assertEqual(self.get_json("/api/case?" + query)["plan"]["order"], 0)
        self.request("/api/case?site=missing", 404)
        self.request("/export.json?case=other-case", 404)

    def test_persist_and_reproduce_review_with_export_and_memo(self):
        self.propose(days=14)
        self.propose(days=14)
        proposal = self.decision_at_24()
        identifier = proposal["id"]
        self.assertEqual(proposal["status"], "proposed")
        self.assertEqual(len(self.get_json("/api/case?hours=24")["decisions"]), 1)
        self.post("/review", 303, role="reviewer", request_id="test-review-0001",
                  decision_id=identifier, outcome="accepted", reason="Reviewed assumptions")
        self.assertEqual(self.decision_at_24()["status"], "accepted")
        self.assertFalse(self.get_json("/api/case?hours=0")["decisions"])
        self.request(f"/memo?hours=0&decision_id={identifier}", 404)
        self.request(f"/memo?hours=24&site=fab-b&decision_id={identifier}", 404)

        self.close_server()
        self.service = running_server(self.path)
        self.server = self.service.__enter__()
        exported = self.get_json("/export.json?hours=24&days=6")
        self.assertEqual(exported["plan"], simulate(days=6))
        saved = exported["decisions"][0]
        self.assertEqual(saved["status"], "accepted")
        self.assertEqual(saved["snapshot"]["plan"], simulate(**saved["snapshot"]["inputs"]))
        records = {record["id"] for record in exported["observations"]}
        self.assertTrue(set(saved["snapshot"]["evidence_ids"]) <= records)
        memo, headers = self.request(f"/memo?hours=24&days=6&decision_id={identifier}")
        self.assertIn("Accepted", memo)
        self.assertIn("$63,000.00", memo)
        self.assertIn("Reviewed assumptions", memo)
        self.assertIn("atlas-decision-memo.txt", headers["Content-Disposition"])
        draft, _ = self.request("/memo?hours=24&days=6")
        self.assertIn("Unsubmitted scenario", draft)
        self.assertIn("Hold the order", draft)
        self.assertIn("$15,000.00", draft)

    def test_stale_review_and_mutation_guards(self):
        self.post("/propose", 403, headers={"Origin": "https://elsewhere.invalid"},
                  request_id="cross-origin-001", reason="Cross-origin")
        self.post("/propose", 403, headers={"Host": "elsewhere.invalid"},
                  request_id="other-host-001", reason="Wrong host")
        self.post("/propose", 403, csrf="bogus", request_id="forged-csrf-001", reason="Bad token")
        self.post("/propose", 403, role="reviewer", request_id="wrong-role-001", reason="Wrong role")
        self.propose()
        target = self.decision_at_24()["id"]
        review = {"request_id": "blocked-review-001", "decision_id": target,
                  "outcome": "accepted", "reason": "Review blocked"}
        self.post("/review", 403, **review)
        self.post("/review", 404, role="reviewer", site="fab-b", **review)
        self.post("/review", 409, role="reviewer", hours=48, **review)
        self.post("/review", 409, role="reviewer", hours=384, **review)
        self.assertEqual(self.decision_at_24()["status"], "proposed")

    def test_rejection_and_superseding_correction(self):
        self.propose()
        original = self.decision_at_24()["id"]
        self.post("/review", 303, role="reviewer", request_id="rejection-0001",
                  decision_id=original, outcome="rejected", reason="Challenge outage duration")
        self.assertEqual(self.decision_at_24()["status"], "rejected")
        self.propose("corrected-proposal-0001", hours=384, supersedes=original, days=6)
        early = self.get_json("/api/case?hours=24")["decisions"]
        self.assertEqual(len(early), 1)
        self.assertEqual(early[0]["status"], "rejected")
        later = self.get_json("/api/case?hours=384")["decisions"]
        correction = next(item for item in later if item["supersedes"] == original)
        self.assertEqual(correction["snapshot"]["plan"]["order"], 0)

    def test_racing_identical_posts_and_inventory(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.propose(), range(4)))
        self.assertEqual(len(self.get_json("/api/case?hours=24")["decisions"]), 1)
        preview_page, _ = self.post("/inventory/preview", 200)
        self.assertIn("INV-100", preview_page)
        self.assertIn("Duplicate record ID", preview_page)
        digest = fixture_preview()["digest"]
        token = re.search(r'name="preview_token" value="([a-f0-9]+)"', preview_page).group(1)
        self.post("/inventory/confirm", 409, digest=digest)
        self.post("/inventory/confirm", 409, digest="wrong", preview_token=token)
        self.post("/inventory/confirm", 303, digest=digest, preview_token=token)
        self.post("/inventory/confirm", 303, digest=digest, preview_token=token)
        self.post("/inventory/confirm", 409, hours=0, digest=digest, preview_token=token)
        earlier, _ = self.post("/inventory/preview", 200, hours=0)
        earlier_token = re.search(r'name="preview_token" value="([a-f0-9]+)"', earlier).group(1)
        self.post("/inventory/confirm", 409, hours=0, digest=digest, preview_token=earlier_token)
        self.assertEqual(self.get_json("/api/case?hours=0")["inventory"], [])
        batches = self.get_json("/api/case?hours=24")["inventory"]
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0]["accepted_count"], 2)
        self.assertEqual(batches[0]["quarantined_count"], 10)
        spreadsheet, _ = self.request("/inventory.csv?hours=24")
        self.assertIn("INV-100", spreadsheet)
        self.assertNotIn("=7+3", spreadsheet)


class InventoryValidation(TestCase):
    def test_malformed_and_formula_protection(self):
        with self.assertRaisesRegex(ValueError, "headers"):
            preview(b"wrong,header\n")
        for dangerous in (' =7+3', "+4", "-2", "@SUM(1)", "\tplain"):
            self.assertEqual(spreadsheet_cell(dangerous), "'" + dangerous)
        self.assertEqual(spreadsheet_cell(15), 15)
