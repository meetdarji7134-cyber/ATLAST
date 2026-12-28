"""Temporal correlations and relevance reviews remain separate from authority."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from correlation import candidates, review, view_reviews
from store import CASE_ID, DEFAULT_SITE, Store, StoreError


class CorrelationTest(TestCase):
    def test_relevance_confirmation_and_rewind(self):
        with TemporaryDirectory() as directory:
            store = Store(Path(directory) / "core.sqlite3")
            early = store.view(CASE_ID, 24)
            self.assertEqual(candidates(early), [])
            later = store.view(CASE_ID, 384)
            item = candidates(later)[0]
            self.assertEqual(item["method"], "documented_event_reference")
            self.assertIn("unverified", item["unknown"])
            with self.assertRaises(StoreError) as invalid:
                review(store, CASE_ID, DEFAULT_SITE, 24, item["id"], "reviewer",
                       "early", "confirmed_relevance", "Compare both sources")
            self.assertEqual(invalid.exception.status, 404)
            arguments = (store, CASE_ID, DEFAULT_SITE, 384, item["id"], "reviewer",
                         "same-review", "confirmed_relevance", "Compare both sources")
            recorded = review(*arguments)
            self.assertEqual(recorded, review(*arguments))
            correction = review(store, CASE_ID, DEFAULT_SITE, 384, item["id"], "reviewer",
                                "correction", "rejected_relevance", "The claim concerned a modeled supplier.")
            result = view_reviews(store, later)[0]
            self.assertEqual(result["reviews"][0]["id"], correction)
            self.assertEqual(result["reviews"][0]["supersedes_id"], recorded)
            self.assertEqual(view_reviews(store, early), [])
            self.assertIsNone(store.view(CASE_ID, 384)["operational_decision"])
