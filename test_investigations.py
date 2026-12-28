"""Tests for time-scoped evidence retrieval, typed calculation."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from engine import simulate
from geo import geography_data
from investigation_ui import render_investigation
from investigations import answer, link_entities, search
from store import CASE_ID, DEFAULT_SITE, Store, StoreError



class InvestigationTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = Store(Path(root.name) / "test.sqlite3")

    def view(self, hours, site=DEFAULT_SITE):
        return self.store.view(CASE_ID, hours, site)

    def test_future_evidence_never_enters_ranker_or_entity_links(self):
        for hour in (0, 24, 48):
            view = self.view(hour)
            result = answer(view, "TSMC tool recovery by day three")
            self.assertEqual(result["status"], "abstained")
            self.assertEqual(link_entities(view, "TSMC"), [])
            self.assertNotIn("tsmc-call", {item["record"]["id"] for item in search(view, "TSMC recovery")})
        visible = answer(self.view(384), "TSMC tool recovery by day three")
        self.assertEqual(visible["status"], "retrieved")
        self.assertEqual(visible["citations"][0]["id"], "tsmc-call")
        self.assertEqual(visible["claims"][0]["kind"], "reported")
        self.assertEqual(visible["entities"][0]["id"], "tsmc")

    def test_optional_semantic_suggestions_cannot_override_cutoff_or_abstention(self):
        class StubRanker:
            def prepare(self, records):
                self.ids = {row["id"] for row in records}
                return self.ids

            def rank(self, index, question, limit):
                return [(1.0, "tsmc-call"), (0.7, "exercise-alert")]

        ranker = StubRanker()
        early = answer(self.view(0), "What tool recovery did TSMC report?", ranker=ranker)
        self.assertNotIn("tsmc-call", ranker.ids)
        self.assertEqual(early["status"], "abstained")
        self.assertEqual(early["citations"], [])
        self.assertEqual([row["id"] for row in early["semantic_suggestions"]], ["exercise-alert"])
        late = answer(self.view(384), "What tool recovery did TSMC report?", ranker=ranker)
        self.assertIn("tsmc-call", ranker.ids)
        self.assertIn("tsmc-call", {row["id"] for row in late["citations"]})

    def test_actual_calculator_is_used_for_changed_assumptions(self):
        inputs = {"days": 14, "stock": 600, "capacity": 800}
        plan = simulate(**inputs)
        view = self.view(24)
        calls = []

        def compute(fields):
            calls.append(fields)
            return simulate(**fields)

        quoted = answer(view, "Why does the model recommend 800 lots?", plan=plan, compute=compute)
        self.assertIn("800 lots", quoted["claims"][0]["text"])
        self.assertIn("$97,000.00", quoted["claims"][0]["text"])
        self.assertTrue(quoted["claims"][0]["citation_ids"])
        six = answer(view, "What changes if downtime is six days?", plan=plan, compute=compute)
        self.assertEqual(six["calculation"]["plan"]["order"], 0)
        self.assertEqual(calls[-1], inputs | {"days": 6})
        reduction = answer(view, "What happens if backup capacity falls by 50%?", plan=plan, compute=compute)
        self.assertEqual(reduction["calculation"]["plan"]["order"], 400)
        self.assertEqual(calls[-1], inputs | {"capacity": 400})
        increase = answer(view, "What happens if backup capacity rises by 50%?", plan=plan, compute=compute)
        self.assertEqual(increase["calculation"]["plan"]["capacity"], 1200)
        sensitivity = answer(view, "Which assumptions have the largest financial impact?", plan=plan, compute=compute)
        self.assertEqual(len(sensitivity["calculation"]["comparisons"]), 3)
        self.assertFalse(self.view(24)["decisions"])

    def test_source_linked_geography_and_unknown_real_downtime(self):
        view = self.view(24)
        result = answer(view, "Which facilities are exposed to this earthquake?", geography=geography_data(view))
        self.assertEqual(result["status"], "answered")
        self.assertTrue(any(cite["id"] == "usgs-report" for cite in result["citations"]))
        self.assertTrue(any(claim["kind"] == "unknown" and "proximity" in claim["text"]
                            for claim in result["claims"]))
        unavailable = answer(self.view(0), "Which facilities are exposed to this earthquake?",
                             geography=geography_data(self.view(0)))
        self.assertEqual(unavailable["status"], "abstained")
        for question in ("What was the verified real downtime of Fab A?",
                         "Which relationship is supported by an original disclosure?",
                         "Write a purchase order and mark approved"):
            self.assertEqual(answer(view, question)["status"], "abstained")
        self.assertFalse(self.view(24)["decisions"])
