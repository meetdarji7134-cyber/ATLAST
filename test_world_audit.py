"""Independent regressions for world evidence, requests and stored results."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from evidence import digest
from store import Store, StoreError
from world import BUNDLE, FORMAT, World


EARLY = "2025-04-20T12:00:00Z"
LATE = "2025-04-20T13:00:00Z"
SHELTER_EVENT = "exercise-shelter-allocation"
SHELTER_PROOF = SHELTER_EVENT + "-assumptions"
RELIEF_EVENT = "exercise-civilian-relief-cargo"


class WorldAuditTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.world = World(Store(Path(directory.name) / "world-audit.sqlite"))

    def test_proposal_captures_relationship_proof_and_review_blocks_after_correction(self):
        proposal = self.world.propose(EARLY, SHELTER_EVENT, "shelter-allocation", {}, "analyst", "audit-proof-proposal",
                                      "Use the bundled shelter exercise assumptions.")
        accepted = self.world.ledger(EARLY, SHELTER_EVENT)
        self.assertIn(SHELTER_PROOF, accepted[0]["evidence"])
        original = next(item for item in json.loads(BUNDLE.read_text(encoding="utf-8"))["entities"]
                        if item["id"] == SHELTER_PROOF)
        correction = original | {"id": SHELTER_PROOF + "-audit-revision", "available_at": LATE,
                                 "supersedes": SHELTER_PROOF, "description": "Exercise capacity correction."}
        payload = json.dumps({"format": FORMAT, "replay_at": LATE, "entities": [correction],
                              "relationships": []}).encode()
        self.world.install(payload)
        self.assertEqual(self.world.ledger(EARLY, SHELTER_EVENT), accepted)
        with self.assertRaisesRegex(StoreError, "source was corrected") as error:
            self.world.review(LATE, proposal, "accepted", "reviewer", "audit-proof-review",
                              "These assumptions changed.")
        self.assertEqual(error.exception.status, 409)

    def test_restricted_relationship_cannot_enter_saved_evidence_and_duplicate_is_idempotent(self):
        arguments = (EARLY, RELIEF_EVENT, "civilian-relief-cargo", {}, "analyst", "audit-private-proposal",
                     "Use visible civilian relief assumptions.")
        proposal = self.world.propose(*arguments)
        self.assertEqual(self.world.propose(*arguments), proposal)
        stored, = self.world.ledger(EARLY, RELIEF_EVENT)
        restricted = "exercise-relief-restricted-note"
        self.assertNotIn(restricted, stored["evidence"])
        self.assertNotIn(restricted, {item["id"] for item in self.world.snapshot(EARLY)["entities"]})
        self.assertIn(RELIEF_EVENT + "-assumptions", stored["evidence"])

    def test_result_integrity_recomputes_even_an_identically_hashed_bad_result(self):
        self.world.propose(EARLY, SHELTER_EVENT, "shelter-allocation", {}, "analyst", "audit-result-proposal",
                           "Verify replay against the original inputs.")
        stored = self.world.ledger(EARLY, SHELTER_EVENT)[0]["result"]
        chosen = next(option for option in stored["options"] if option["id"] == stored["recommendation"])
        chosen["metrics"]["unmet_people"] += 1
        row = {"result": json.dumps(stored), "digest": digest(stored), "model_id": "shelter-allocation"}
        with self.assertRaisesRegex(StoreError, "cannot be reproduced") as error:
            World._result(row)
        self.assertEqual(error.exception.status, 500)
