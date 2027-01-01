"""Cross-domain registry, temporal isolation, and common decision ledger."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from store import Store, StoreError
from world import FORMAT, World, distance_km

EVENT = "exercise-port-congestion"
EARLIER = "2025-04-19T00:00:00Z"
REVIEW = "2025-04-20T12:30:00Z"
LATER = "2025-05-01T12:00:00Z"


def encode(row):
    return json.dumps({"format":FORMAT, "replay_at":LATER, "entities":[row], "relationships":[]}).encode()


class WorldIntegration(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / "world.sqlite3"
        self.world = World(Store(self.path))
        self.cutoff = self.world.default_cutoff

    def test_global_default_access_and_domain_filters(self):
        global_state = self.world.snapshot()
        self.assertEqual(len(global_state["domains"]), 10)
        self.assertGreater(len(global_state["events"]), 14)
        maritime = self.world.snapshot(domain="maritime")
        self.assertTrue(maritime["events"])
        self.assertTrue(all(event["domain"] == "maritime" for event in maritime["events"]))
        self.assertTrue(all(item["access"] == "public" for item in global_state["entities"]))
        self.assertNotIn("restricted", {row["access"] for row in global_state["relationships"]})
        self.assertTrue(100 < distance_km([0, 0], [1, 0]) < 120)

    def test_geographic_scope_and_invalid_imports(self):
        view = self.world.snapshot(region="asia-pacific")
        self.assertIn("myanmar-earthquake-2025", {row["id"] for row in view["events"]})
        self.assertLess(len(view["events"]), len(self.world.snapshot()["events"]))
        visible = {row["id"] for row in view["entities"]}
        for row in view["relationships"]:
            self.assertTrue({row["origin_id"], row["target_id"], *row["evidence_ids"]} <= visible)
        original = next(row for row in self.world.snapshot()["events"] if row["id"] == EVENT)
        original = {key: value for key, value in original.items() if key != "content_digest"}
        with self.assertRaisesRegex(StoreError, "identifier"):
            self.world.install(encode(original | {"id": "invalid-correction", "supersedes": []}))
        payload = encode(original | {"id": "invalid-number", "attributes": {"x": "nonfinite"}})
        with self.assertRaisesRegex(StoreError, "non-finite"):
            self.world.install(payload.replace(b'"nonfinite"', b'1e999'))

    def test_untrusted_dedup_and_prospective_correction(self):
        original = next(row for row in self.world.snapshot()["events"] if row["id"] == EVENT)
        body = {key: value for key, value in original.items() if key != "content_digest"}
        body.update(id="port-exercise-correction", name="Revised port exercise", supersedes=EVENT,
                    available_at="2025-04-21T00:00:00Z", valid_from="2025-04-24T00:00:00Z")
        raw = encode(body)
        self.assertEqual(self.world.install(raw)["inserted"], 1)
        self.assertEqual(self.world.install(raw)["inserted"], 0)
        early = self.world.snapshot("2025-04-22T00:00:00Z")
        self.assertIn(EVENT, {row["id"] for row in early["events"]})
        later = self.world.snapshot(LATER)
        self.assertNotIn(EVENT, {row["id"] for row in later["events"]})
        corrected = next(row for row in later["events"] if row["id"] == body["id"])
        self.assertEqual(corrected["verification"], "unverified")
        body["id"] = "feed-usgs-fake"
        with self.assertRaisesRegex(StoreError, "reserved"):
            self.world.install(encode(body))

    def test_shared_review_concurrency_and_outcome_time(self):
        proposals = [self.world.propose(self.cutoff, EVENT, "port-congestion", {"initial_queue":68 + index},
                                      "analyst", f"scenario-{index}", "Exercise comparison")
                     for index in range(2)]
        def attempt(item):
            index, proposal_id = item
            try:
                self.world.review(REVIEW, proposal_id, "accepted", "reviewer", f"review-{index}", "Select scenario")
            except StoreError as error:
                return error.status
            return 200
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt, enumerate(proposals))), [200, 409])
        self.assertFalse(any(item["active"] for item in self.world.ledger(self.cutoff, EVENT)))
        accepted = [item for item in self.world.ledger(REVIEW, EVENT) if item["active"]]
        self.assertEqual(len(accepted), 1)
        proposal_id = accepted[0]["id"]
        with self.assertRaisesRegex(StoreError, "observation horizon"):
            self.world.outcomes("2025-04-20T13:00:00Z", proposal_id, "ending_queue", 7,
                                "reviewer", "early-outcome", "Not an entire planning horizon")
        self.world.outcomes(LATER, proposal_id, "ending_queue", 7, "reviewer", "port-outcome",
                            "Synthetic follow-up observation")
        self.assertIsNone(next(row for row in self.world.ledger(REVIEW, EVENT) if row["id"] == proposal_id)["outcome"])
        reopened = World(Store(self.path))
        result = next(row for row in reopened.ledger(LATER, EVENT) if row["id"] == proposal_id)
        self.assertEqual(result["outcome"]["observed"]["classification"], "synthetic")
        self.assertEqual(result["outcome"]["observed"]["observed"], 7)

    def test_event_corrections_do_not_create_another_authority(self):
        initial = self.world.propose(self.cutoff, EVENT, "port-congestion", {}, "analyst", "old-proposal", "First")
        self.world.review(REVIEW, initial, "accepted", "reviewer", "old-authority", "Choose original")
        event = next(row for row in self.world.snapshot()["events"] if row["id"] == EVENT)
        event = {key: value for key, value in event.items() if key != "content_digest"}
        event.update(id="port-exercise-amended", supersedes=EVENT, available_at="2025-04-21T00:00:00Z")
        self.world.install(encode(event))
        independent = self.world.propose(LATER, event["id"], "port-congestion", {}, "analyst", "new-proposal", "New")
        with self.assertRaisesRegex(StoreError, "conflicting"):
            self.world.review(LATER, independent, "accepted", "reviewer", "new-authority", "Independent")
        replacement = self.world.propose(LATER, event["id"], "port-congestion", {}, "analyst", "replacement",
                                         "Review updated record", supersedes=initial)
        self.world.review(LATER, replacement, "accepted", "reviewer", "replace-authority", "Supersede")
        self.assertEqual([row["id"] for row in self.world.ledger(LATER, event["id"]) if row["active"]], [replacement])
        self.assertEqual([row["id"] for row in self.world.ledger(REVIEW, EVENT) if row["active"]], [initial])
