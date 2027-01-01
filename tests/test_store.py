from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from engine import simulate
from store import CASE_ID, DEFAULT_SITE, MODEL_VERSION, SCHEMA_VERSION, Store, StoreError
from store_seed import digest


INPUTS = {"days": 14, "stock": 600, "capacity": 800}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "case.sqlite"
        self.store = Store(self.path)

    def propose(self, hour=24, request_id="proposal", **kwargs):
        options = {
            "site": DEFAULT_SITE, "inputs": INPUTS, "role": "analyst",
            "reason": "Compare emergency inventory costs.",
        }
        options.update(kwargs)
        return self.store.propose(CASE_ID, hour, request_id=request_id, **options)

    def review(self, proposal, hour=24, request_id="review", outcome="accepted", **kwargs):
        options = {"role": "reviewer", "reason": "Reviewed the modeled exposure."}
        options.update(kwargs)
        return self.store.review(
            CASE_ID, hour, proposal["id"], request_id=request_id, outcome=outcome, **options,
        )

    def test_replay_clock_gates_observations_sources_and_links(self):
        early = self.store.view(CASE_ID, 0)
        stale = self.store.view(CASE_ID, 48)
        restored = self.store.view(CASE_ID, 384)
        self.assertEqual(early["as_of"], "2024-04-02T23:58:12Z")
        self.assertNotIn("usgs-report", {row["id"] for row in early["observations"]})
        self.assertNotIn("usgs", {row["id"] for row in early["sources"]})
        self.assertNotIn("TSMC", str(stale))
        source = {row["id"]: row for row in stale["sources"]}
        self.assertEqual(source["operations-a"]["state"], "stale")
        self.assertEqual(source["operations-a"]["receipt_state"], "offline")
        self.assertEqual(source["operations-a"]["last_good_hour"], 24)
        self.assertEqual(source["usgs"]["state"], "reference")
        self.assertTrue(restored["approval"]["allowed"])
        self.assertEqual(self.store.view(CASE_ID, 0), early)

        fab_b = self.store.view(CASE_ID, 384, "fab-b")
        self.assertEqual({row["id"] for row in fab_b["products"]}, {"chip-y"})
        self.assertEqual({row["id"] for row in fab_b["orders"]}, {"order-42"})
        observation_ids = {row["id"] for row in fab_b["observations"]}
        self.assertIn("tsmc-call", observation_ids)
        self.assertNotIn("fab-a-shift-384", observation_ids)
        self.assertTrue(all(row["evidence_id"] in observation_ids for row in fab_b["relationships"]))
        self.assertFalse(fab_b["approval"]["allowed"])

    def test_provenance_ids_and_digest(self):
        view = self.store.view(CASE_ID, 384)
        linked = {row["id"]: row for row in view["observations"]}
        record = linked["usgs-report"]
        self.assertEqual(record["effective_at"], "2024-04-02T23:58:12Z")
        self.assertEqual(record["publication_date"], "2024-04-03")
        self.assertIsNone(record["published_at"])
        self.assertIsNone(record["ingested_at"])
        self.assertEqual(record["available_hour"], 24)
        self.assertEqual(linked["tsmc-call"]["effective_at"], "2024-04-18T06:00:00Z")
        self.assertFalse(linked["fab-a-intake"]["active"])
        self.assertFalse(linked["fab-a-shift-24"]["active"])
        self.assertTrue(linked["fab-a-shift-384"]["active"])
        for observation in linked.values():
            metadata = {"content_digest", "source_name", "active", "digest_scope"}
            self.assertEqual(
                observation["content_digest"],
                digest({key: value for key, value in observation.items() if key not in metadata}),
            )

    def test_proposal_persistence_and_snapshot_reproducibility(self):
        proposal = self.propose()
        accepted = self.review(proposal)
        self.assertEqual(self.propose(), proposal)
        self.assertEqual(self.review(proposal), accepted)
        self.assertEqual(accepted["status"], "accepted")
        snapshot = accepted["snapshot"]
        self.assertEqual(snapshot["plan"], simulate(**snapshot["inputs"]))
        self.assertEqual(snapshot["model_version"], MODEL_VERSION)
        self.assertEqual(accepted["snapshot_digest"], digest(snapshot))
        self.assertEqual(snapshot["plan"]["savings"], 63000)
        self.assertEqual(snapshot["supplier_operating_status"], "unknown")
        self.assertFalse(Store(self.path).view(CASE_ID, 0)["decisions"])
        self.assertEqual(Store(self.path).view(CASE_ID, 24)["decisions"], [accepted])
        with closing(self.store.connect()) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE scenarios SET snapshot = '{}'")
        with closing(self.store.connect()) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE observations SET detail = 'Changed'")

    def test_block_stale_and_superseded_critical_evidence(self):
        stale = self.propose(hour=48, request_id="stale")
        self.assertFalse(stale["can_accept"])
        for hour in (48, 384):
            with self.subTest(hour=hour), self.assertRaisesRegex(StoreError, "old|stale"):
                self.review(stale, hour)
        early = self.propose(hour=0)
        self.assertTrue(early["can_accept"])
        self.assertIn("changed", self.store.view(CASE_ID, 24)["decisions"][0]["acceptance_reason"])
        with self.assertRaisesRegex(StoreError, "Critical evidence changed"):
            self.review(early)
        correction = self.propose(384, "corrected", supersedes=stale["id"])
        self.assertEqual(self.review(correction, 384)["status"], "accepted")
        previous = {row["id"]: row for row in self.store.view(CASE_ID, 48)["decisions"]}
        self.assertEqual(previous[stale["id"]]["status"], "proposed")

    def test_rejection_correction_rewind_and_no_backdating_existing_chain(self):
        proposal = self.propose()
        rejected = self.review(proposal, 48, outcome="rejected")
        self.assertEqual(rejected["status"], "rejected")
        with self.assertRaisesRegex(StoreError, "cannot be changed"):
            self.propose(24, "backdated", supersedes=proposal["id"])
        correction = self.propose(384, "correction", supersedes=proposal["id"])
        self.assertEqual(self.store.view(CASE_ID, 24)["decisions"], [proposal])
        self.assertEqual(self.store.view(CASE_ID, 48)["decisions"], [rejected])
        superseded = self.store.view(CASE_ID, 384)["decisions"][1]
        self.assertEqual(superseded["status"], "superseded")
        self.assertEqual(superseded["superseded_by"], correction["id"])
        self.assertEqual(superseded["review"]["status"], "rejected")
        with self.assertRaises(StoreError):
            self.propose(384, "second-correction", supersedes=proposal["id"])

    def test_accepted_decision_remains_effective_until_a_correction_is_accepted(self):
        original = self.propose(0)
        self.review(original, 0)
        correction = self.propose(24, "correction", supersedes=original["id"])

        def state_at(hour):
            return {row["id"]: row for row in self.store.view(CASE_ID, hour)["decisions"]}

        pending = state_at(24)
        self.assertEqual(pending[original["id"]]["status"], "accepted")
        self.assertIsNone(pending[original["id"]]["superseded_by"])
        self.assertEqual(pending[original["id"]]["correction_id"], correction["id"])
        self.assertFalse(pending[original["id"]]["correctable"])
        self.assertTrue(pending[correction["id"]]["correctable"])

        self.review(correction, 48, "reject-correction", "rejected")
        rejected = state_at(48)
        self.assertEqual(rejected[original["id"]]["status"], "accepted")
        self.assertEqual(rejected[correction["id"]]["status"], "rejected")
        self.assertTrue(rejected[correction["id"]]["correctable"])
        with self.assertRaises(StoreError):
            self.propose(384, "parallel-correction", supersedes=original["id"])

        retry = self.propose(384, "retry", supersedes=correction["id"])
        self.assertEqual(state_at(384)[original["id"]]["status"], "accepted")
        self.review(retry, 384, "accept-retry")
        final = state_at(384)
        self.assertEqual(final[retry["id"]]["status"], "accepted")
        self.assertEqual(final[original["id"]]["status"], "superseded")
        self.assertEqual(final[original["id"]]["superseded_by"], retry["id"])
        self.assertEqual(final[correction["id"]]["review"]["status"], "rejected")
        self.assertEqual(state_at(24), pending)
        self.assertEqual(state_at(48), rejected)

    def test_case_scoping_and_role_gate(self):
        proposal = self.propose()
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO cases VALUES ('other', 'Other case', '2024-04-03T00:00:00Z', 1)")
            db.execute(
                "INSERT INTO facilities VALUES ('other', 'fab-a', 'Other Fab', 'Test case', 0, 1, 1)"
            )
        isolated = self.store.view("other", 384)
        self.assertEqual(isolated["site"]["name"], "Other Fab")
        self.assertEqual(isolated["observations"], [])
        self.assertEqual(isolated["relationships"], [])
        self.assertEqual(isolated["decisions"], [])
        self.assertFalse(isolated["approval"]["allowed"])
        with self.assertRaises(StoreError) as cross:
            self.store.review("other", 384, proposal["id"], "reviewer", "other-review", "accepted", "Reason.")
        self.assertEqual(cross.exception.status, 404)
        with self.assertRaises(StoreError) as role:
            self.review(proposal, role="analyst")
        self.assertEqual(role.exception.status, 403)
        with self.assertRaises(StoreError) as role:
            self.propose(role="reviewer")
        self.assertEqual(role.exception.status, 403)
        with self.assertRaises(StoreError) as missing:
            self.review(proposal, hour=0)
        self.assertEqual(missing.exception.status, 404)

    def test_concurrent_idempotency_and_review_conflict(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            proposals = list(pool.map(lambda _: self.propose(), range(4)))
        self.assertTrue(all(proposal == proposals[0] for proposal in proposals))
        with self.assertRaises(StoreError) as collision:
            self.propose(reason="Different request with the same key.")
        self.assertEqual(collision.exception.status, 409)

        def attempt_review(index):
            try:
                return self.review(proposals[0], request_id=f"concurrent-{index}")["status"]
            except StoreError as error:
                return error.status

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt_review, range(4)))
        self.assertEqual(results.count("accepted"), 1)
        self.assertEqual(results.count(409), 3)
        self.assertEqual(len(self.store.view(CASE_ID, 24)["decisions"]), 1)

    def test_concurrent_first_launch_migrates_once(self):
        new_path = self.path.with_name("concurrent.sqlite")
        with ThreadPoolExecutor(max_workers=4) as pool:
            views = list(pool.map(lambda _: Store(new_path).view(CASE_ID, 24), range(4)))
        self.assertTrue(all(view == views[0] for view in views))
        self.assertEqual(views[0]["schema_version"], SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
