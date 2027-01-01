"""Evidence boundaries, conversation state and calculator dispatch for Analyst V2."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from analyst import analyze, open_context, seal_context
from analyst_evidence import ranked_evidence
from finance import simulate_versioned
from geo import geography_data
from investigation_ui import render_investigation
from investigations import answer, visible_records
from ontology import graph_at
from store import CASE_ID, DEFAULT_SITE, Store, StoreError


class AnalystTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "analyst.sqlite3")

    def snapshot(self, hours=24, site=DEFAULT_SITE):
        view = self.store.view(CASE_ID, hours, site)
        view["ontology"] = graph_at(view)
        plan = simulate_versioned() if site == DEFAULT_SITE else None
        return dict(view=view, plan=plan, compute=lambda fields: simulate_versioned(**fields),
                    geography=geography_data(view, plan))

    def ask(self, query, hours=24, site=DEFAULT_SITE, **kwargs):
        return analyze(question=query, **(self.snapshot(hours, site) | kwargs))

    def test_signed_and_invalid_numbers_do_not_turn_into_valid_scenarios(self):
        snapshot = self.snapshot()
        for text in ("What if disruption lasts 100 days?", "What if disruption lasts -5 days?",
                     "What if disruption lasts 1.5 days?", "What if disruption goes down by 20 days?"):
            with self.subTest(text=text):
                result = answer(snapshot["view"], text, plan=snapshot["plan"], compute=snapshot["compute"])
                self.assertEqual("abstained", result["status"])
                self.assertIsNone(result["calculation"])
        result = self.ask("What if the disruption lasts another ten days?")
        self.assertEqual(24, result["calculation"]["plan"]["days"])
        self.assertEqual("calculated-under-assumptions", result["confidence_category"])

    def test_model_baseline_and_absolute_capacity(self):
        current = self.ask("How much emergency inventory should we consider buying?")
        plan = current["calculation"]["plan"]
        self.assertEqual((800, 160000, 97000, 63000),
                         tuple(plan[k] for k in ("order", "baseline", "cost", "savings")))
        after = self.ask("What if we have 400 lots of backup capacity?")
        self.assertEqual((400, 26000), tuple(after["calculation"]["plan"][k] for k in ("order", "savings")))
        after = self.ask("What if the disruption is six days?")
        self.assertEqual(0, after["calculation"]["plan"]["order"])

    def test_thread_carries_scenario_and_resets_on_cutoff_or_model_change(self):
        first = self.ask("What changes if downtime is six days?", model_version="v1")
        context = first["context_state"]
        self.assertNotIn("downtime", str(context))
        second = self.ask("And if backup capacity falls by 50%?", previous=context, model_version="v1")
        self.assertEqual(6, second["calculation"]["plan"]["days"])
        self.assertEqual(400, second["calculation"]["plan"]["capacity"])
        third = self.ask("And if backup capacity falls by 50%?", previous=context, model_version="v2")
        self.assertEqual(14, third["calculation"]["plan"]["days"])
        self.assertIn("fresh thread", third["thread_notes"][0])
        later = self.ask("And if backup capacity falls by 50%?", hours=48, previous=context, model_version="v1")
        self.assertEqual(14, later["calculation"]["plan"]["days"])

    def test_signed_context_roundtrip_and_tampering(self):
        key = b"test-secret" * 5
        state = self.ask("Why does the model recommend 800 lots?")["context_state"]
        token = seal_context(state, key)
        self.assertEqual(open_context(token, key), state)
        with self.assertRaisesRegex(StoreError, "invalid or expired"):
            open_context(token, b"changed process key")
        replacement = "A" if token[0] != "A" else "B"
        with self.assertRaises(StoreError):
            open_context(replacement + token[1:], key)

    def test_earlier_cutoff_selected_before_retrieval_and_carries_on_followup(self):
        late = self.ask("What did TSMC report about tool recovery?", 384)
        self.assertIn("tsmc-call", {item["id"] for item in late["citations"]})
        early = self.ask("What did TSMC report at T+24h about tool recovery?", 384,
                         at_hour=self.snapshot)
        self.assertEqual(24, early["scope"]["hours"])
        self.assertEqual("abstained", early["status"])
        self.assertNotIn("tsmc-call", str(early))
        followup = self.ask("And what did TSMC report?", 384, at_hour=self.snapshot,
                            previous=early["context_state"])
        self.assertEqual(24, followup["scope"]["hours"])
        self.assertNotIn("tsmc-call", str(followup))

    def test_future_cutoff_is_rejected_before_callback(self):
        def forbidden(_):
            self.fail("A later snapshot was requested without moving the selected cutoff.")

        future = self.ask("What was known as of T+384h?", 24, at_hour=forbidden)
        self.assertEqual("abstained", future["status"])
        self.assertFalse(future["citations"])
        self.assertEqual(24, future["scope"]["hours"])

    def test_imported_availability_and_other_case_never_enter_retrieval(self):
        view = self.snapshot()["view"]
        row = view["observations"][0]
        future = dict(row, id="future-visible-hour", case_id=CASE_ID, available_at="2030-01-01T00:00:00Z")
        wrong_case = dict(row, id="other-case", case_id="some-other-case")
        wrong_site = dict(row, id="other-facility", site_id="fab-b")
        malformed_time = dict(row, id="missing-zone", available_at="2024-01-01T00:00:00")
        self.assertNotIn(future["id"], {item["id"] for item in visible_records(
            view, [future, wrong_case, wrong_site, malformed_time])})
        result = self.ask("What was known at T+24h?", imported=[future, wrong_case, wrong_site, malformed_time])
        for bad in (future, wrong_case, wrong_site, malformed_time):
            self.assertNotIn(bad["id"], {item["id"] for item in result["citations"]})

    def test_facility_aliases_do_not_remove_single_letter_and_ambiguous_alias_does_not_guess(self):
        only_b = self.ask("What is the modeled outage cost at Fab B?")
        self.assertEqual(["fab-b"], [row["id"] for row in only_b["entities"]])
        self.assertEqual("abstained", only_b["status"])
        snapshot = self.snapshot()
        snapshot["view"]["sites"] = [
            row | {"aliases": ["Regional plant"]} for row in snapshot["view"]["sites"]
        ]
        result = analyze(**snapshot, question="How much inventory should Regional plant buy?")
        self.assertEqual("abstained", result["status"])
        self.assertEqual("regional plant", result["ambiguities"][0]["mention"])
        self.assertEqual({"Fab A", "Fab B"}, set(result["ambiguities"][0]["candidates"]))

    def test_exposure_followup_does_not_infer_a_company_dependency(self):
        screening = self.ask("Which facilities could be affected by this event?")
        self.assertIn("fab-a", screening["context_state"]["screened"])
        result = self.ask("Which of those facilities have a documented connection to TSMC?",
                          previous=screening["context_state"])
        self.assertEqual("abstained", result["status"])
        self.assertIn("No admissible evidence", result["answer"])

    def test_demand_and_supplier_failure_dispatch_to_validated_calculator(self):
        seen = []
        base = {"days": 14, "capacity": 800, "stock": 600}

        def stress(changes):
            seen.append(deepcopy(changes))
            return {"trace": changes, "projection": simulate_versioned(**changes["inputs"])}

        demand = self.ask("What if demand increases by 20 percent?", stress=stress)
        self.assertEqual({"inputs": base, "demand_percent": 20}, seen[-1])
        self.assertEqual("finance.stress.reference", demand["calculation_trace"]["tool"])
        self.ask("What if the alternative supplier becomes unavailable?", stress=stress)
        self.assertEqual(["harbor-alternate"], seen[-1]["failed_suppliers"])
        result = self.ask("What if a supplier fails?", stress=stress)
        self.assertEqual("abstained", result["status"])
        self.assertEqual(2, len(seen))

    def test_live_joint_solver_budget_and_supplier_fields(self):
        from stress import run_stress

        def invoke(changes):
            arguments = dict(changes)
            values = arguments.pop("inputs")
            return run_stress(**values, **arguments)

        failed = self.ask("What if Pacific Backup becomes unavailable?", stress=invoke)
        self.assertEqual("finance.stress.joint", failed["calculation_trace"]["tool"])
        self.assertIn("Harbor Alternate", " ".join(claim["text"] for claim in failed["claims"]))
        self.assertEqual(550, failed["calculation_trace"]["plan"]["order"])
        impossible = self.ask("What if the budget is $0 and the minimum order is 100 lots?", stress=invoke)
        self.assertEqual("infeasible", impossible["calculation_trace"]["optimization_status"])
        self.assertEqual({"budget": 0, "minimum_lots": 100}, impossible["assumptions"]["stress"])

    def test_spoken_duration_and_scenario_model_scope(self):
        result = self.ask("What if the disruption lasts twenty-five days?")
        self.assertEqual(25, result["calculation"]["plan"]["days"])
        self.assertEqual("abstained", self.ask("What if the outage lasts one hundred and five days?")["status"])
        self.assertEqual("abstained", self.ask("What if shipping time is three days?")["status"])
        self.assertEqual("abstained", self.ask("How much emergency inventory should TSMC buy?", 384)["status"])

    def test_only_comparable_actual_assertions_produce_a_potential_conflict(self):
        view = self.snapshot()["view"]
        template = dict(view["observations"][0], kind="synthetic", synthetic=True)
        assertion = dict(measurement="actual", subject_id="fab-a", metric="available-output",
                         unit="lots", period="day-3", lower=20, upper=25)
        one = dict(template, id="first", assertions=[assertion])
        two = dict(template, id="second", assertions=[assertion | {"lower": 40, "upper": 45}])
        forecast = dict(two, id="forecast", assertions=[two["assertions"][0] | {"measurement": "forecast"}])
        different_unit = dict(two, id="currency", assertions=[two["assertions"][0] | {"unit": "USD"}])
        result = self.ask("Find evidence that could contradict the recommendation for Fab A.",
                          imported=[one, forecast, different_unit])
        self.assertEqual("abstained", result["status"])
        result = self.ask("Find evidence that could contradict the recommendation for Fab A.",
                          imported=[one, two, forecast, different_unit])
        self.assertEqual("answered", result["status"])
        self.assertEqual({"first", "second"}, {item["id"] for item in result["citations"]})

    def test_historical_comparison_uses_visible_archives_only(self):
        result = self.ask("Compare Renesas and TSMC recovery outcomes.", 0)
        self.assertTrue(any(item["id"].startswith("archive:renesas") for item in result["citations"]))
        self.assertFalse(any(item["id"].startswith("archive:tsmc") for item in result["citations"]))
        cut = self.ask("What did the historical TSMC recovery report conclude?", 0)
        self.assertEqual("abstained", cut["status"])

    def test_optional_ranker_cannot_supply_a_future_answer_and_can_fall_back(self):
        class FakeRanker:
            def prepare(self, rows):
                self.seen = {row["id"] for row in rows}

            def rank(self, prepared, question, limit):
                return [(1.0, "tsmc-call"), (0.8, "usgs-report")]

        ranker = FakeRanker()
        view = self.snapshot(24)["view"]
        ranked = ranked_evidence(view, "tool recovery", ranker=ranker)
        self.assertNotIn("tsmc-call", ranker.seen)
        self.assertNotIn("tsmc-call", {item["record"]["id"] for item in ranked["candidates"]})
        result = self.ask("What did TSMC report about tool recovery?", ranker=ranker)
        self.assertEqual("abstained", result["status"])
        self.assertNotIn("tsmc-call", str(result))

        class MissingRuntime(FakeRanker):
            def prepare(self, _):
                raise OSError("runtime unavailable")

        fallback = self.ask("What did TSMC report about tool recovery?", ranker=MissingRuntime())
        self.assertEqual("lexical_fallback", fallback["retrieval_mode"])

    def test_ui_does_not_put_thread_token_in_navigation_links_and_escapes_it(self):
        snap = self.snapshot()
        result = analyze(**snap, question="What happened?")
        thread = 'T"<marker>'
        html = render_investigation(snap["view"], {"case": CASE_ID, "site": DEFAULT_SITE, "hours": 24},
                                    "What happened?", result, thread=thread)
        self.assertEqual(1, html.count('name="thread"'))
        self.assertIn("T&quot;&lt;marker&gt;", html)
        self.assertNotIn("thread=", html)
        self.assertIn("Follow-up question", html)
