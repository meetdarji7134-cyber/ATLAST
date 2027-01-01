"""V1 regressions independently reproduced against the prototype."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from memo import decision_memo
from store import CASE_ID, DEFAULT_SITE, MODEL_VERSION, Store, StoreError

INPUTS = {"days": 14, "stock": 600, "capacity": 800}


class DecisionIntegrity(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "ledger.sqlite"
        self.store = Store(self.path)

    def propose(self, name, days=14, hour=24, supersedes=None):
        return self.store.propose(CASE_ID, hour, DEFAULT_SITE, INPUTS | {"days": days},
                                  "analyst", name, "Compare decisions", supersedes)

    def approve(self, proposal, name, hour=24, **options):
        return self.store.review(CASE_ID, hour, proposal["id"], "reviewer",
                                 name, "accepted", "Review complete", **options)

    def test_competing_operational_decisions_have_one_winner(self):
        proposals = (self.propose("long"), self.propose("short", 6))

        def compete(index):
            try:
                return self.approve(proposals[index], f"review{index}")["id"]
            except StoreError as error:
                self.assertEqual(error.status, 409)
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [winner for winner in pool.map(compete, (0, 1)) if winner]
        self.assertEqual(len(winners), 1)
        winner = winners[0]
        other = next(p for p in proposals if p["id"] != winner)
        approved = self.approve(other, "scenario-review", authorization="scenario")
        self.assertEqual(approved["status"], "accepted")
        view = self.store.view(CASE_ID, 24)
        self.assertEqual(view["operational_decision"]["proposal_id"], winner)
        self.assertIsNone(self.store.view(CASE_ID, 0)["operational_decision"])

    def test_scenario_only_correction_preserves_active_authorization(self):
        original = self.propose("long")
        self.approve(original, "original-review")
        correction = self.propose("short", 6, 384, original["id"])
        self.approve(correction, "corrected-review", 384, authorization="scenario")
        later = self.store.view(CASE_ID, 384)
        self.assertEqual(later["operational_decision"]["proposal_id"], original["id"])
        self.assertEqual({p["status"] for p in later["decisions"]}, {"accepted"})

    def test_memo_classifies_snapshot_evidence_after_rewind_and_update(self):
        proposal = self.propose("memo")
        before = decision_memo(self.store.view(CASE_ID, 24), None, MODEL_VERSION, proposal["id"])
        after = decision_memo(self.store.view(CASE_ID, 384), None, MODEL_VERSION, proposal["id"])
        for memo in (before, after):
            self.assertIn("Active supporting evidence", memo)
            self.assertIn("Historical context", memo)
            self.assertIn("Superseded evidence", memo)
            self.assertIn("fab-a-intake", memo)
            self.assertNotIn("tsmc-call", memo)

    def test_corrupted_snapshot_is_rejected(self):
        self.propose("corruption")
        with closing(self.store.connect()) as db, db:
            db.execute("DROP TRIGGER immutable_scenario_update")
            db.execute("UPDATE scenarios SET snapshot=replace(snapshot, ?, ?)", ('"order":800', '"order":777'))
        with self.assertRaisesRegex(StoreError, "integrity"):
            self.store.view(CASE_ID, 24)

    def test_store_replay_projects_the_same_records(self):
        state = self.store.view(CASE_ID, 24)
        self.assertEqual({item["id"] for item in state["observations"]},
                         {item["id"] for item in self.store.replay(CASE_ID, 24)["records"]})
