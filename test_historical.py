"""Historical evidence and cutoff regression tests."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from historical import FIXTURE, evaluate, read_corpus, record_digest
from historical_ui import render_evaluation


class HistoricalEvidenceTests(unittest.TestCase):
    def test_no_future_operating_outcomes_or_revision_claims(self):
        march = evaluate("naka-march")
        self.assertEqual([item["id"] for item in march["cases"][0]["records"]], ["renesas-march-update"])
        self.assertIsNone(march["cases"][0]["comparisons"][1]["comparable_forecast"])
        self.assertEqual(march["delay_metrics"]["baseline"]["outcome_unknown"], 2)
        april = evaluate("naka-april")
        line = april["cases"][0]["comparisons"][1]
        self.assertEqual(line["comparable_forecast"]["lower"], "2011-06-15")
        self.assertIsNone(line["reported_outcome"])
        may = evaluate("naka-may")
        self.assertEqual(may["cases"][0]["comparisons"][1]["comparable_forecast"]["lower"], "2011-06-01")
        self.assertNotIn("renesas-june-update", json.dumps(may))
        august = evaluate("naka-august")
        self.assertNotIn("usgs-tohoku-reviewed", json.dumps(august))
        self.assertNotIn("hualien-2024", json.dumps(august))

    def test_real_renesas_dates_and_nonmatching_shipments(self):
        result = evaluate("naka-june")
        records = {item["id"]: item for item in result["cases"][0]["comparisons"]}
        first = records["naka-200"]
        second = records["naka-300"]
        self.assertEqual(first["reported_outcome"]["lower"], "2011-06-01")
        self.assertEqual(first["reported_outcome"]["source_id"], "renesas-june-update")
        self.assertEqual(first["reported_days"], [82, 82])
        self.assertEqual([error["error_days"] for error in first["metrics"]["point_forecast_errors"]], [14, 0])
        self.assertEqual(second["reported_days"], [87, 87])
        self.assertEqual(second["reported_outcome"]["lower"], "2011-06-06")
        self.assertIsNone(records["naka-shipments"]["reported_outcome"])
        self.assertEqual(records["naka-shipments"]["comparable_forecast"]["lower"], "2011-09-30")

    def test_public_taiwan_disclosures_and_currencies_remain_separate(self):
        early = evaluate("hualien-initial")["cases"][0]
        self.assertEqual(len(early["records"]), 1)
        self.assertIsNone(early["comparisons"][0]["reported_outcome"])
        public_call = evaluate("hualien-april")["cases"][0]
        tool_target, financial = public_call["comparisons"]
        self.assertEqual(tool_target["reported_days"], [0, 3])
        self.assertIsNone(tool_target["comparable_forecast"])
        self.assertIsNone(financial["reported_outcome"])
        self.assertEqual(financial["comparable_forecast"]["source_id"], "tsmc-april-estimate")
        final = evaluate("hualien-august")["cases"][0]
        self.assertTrue(final["comparisons"][1]["metrics"]["same_rounded_disclosed_amount"])
        self.assertEqual(final["comparisons"][1]["reported_outcome"]["lower"], 3_000_000_000)
        self.assertEqual(final["comparisons"][1]["unit"], "TWD")

    def test_exception_and_abstention_denominators(self):
        result = evaluate()
        self.assertEqual(result["cutoff_key"], "archive")
        self.assertEqual(evaluate(None), result)
        with self.assertRaisesRegex(ValueError, "Unknown"):
            evaluate("")
        baseline = result["delay_metrics"]["baseline"]
        dated = result["delay_metrics"]["dated_forecasts"]
        self.assertEqual((baseline["true_positive"], baseline["false_positive"], baseline["scored"]),
                         (2, 1, 3))
        self.assertEqual((dated["true_positive"], dated["false_negative"], dated["forecast_abstained"], dated["scored"]),
                         (2, 0, 1, 2))
        self.assertNotIn("renesas-annual-undated", json.dumps(result))
        self.assertIn("usgs-tohoku-reviewed", json.dumps(result))

    def test_public_fixture_digest_and_publication_gates_fail_closed(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "edited.json"
            corpus = json.loads(FIXTURE.read_text())
            record = corpus["cases"][0]["records"][0]
            record["summary"] = "Unverified edited text"
            path.write_text(json.dumps(corpus))
            with self.assertRaisesRegex(ValueError, "digest"):
                read_corpus(path)
            record["document_date"] = None
            record["content_digest"] = record_digest(record)
            path.write_text(json.dumps(corpus))
            with self.assertRaisesRegex(ValueError, "known public release"):
                read_corpus(path)
            record["document_date"] = "2011-03-28"
            record["case_id"] = "another-case"
            record["content_digest"] = record_digest(record)
            path.write_text(json.dumps(corpus))
            with self.assertRaisesRegex(ValueError, "recorded case scope"):
                read_corpus(path)

    def test_historical_page_is_cutoff_scoped(self):
        early = render_evaluation({"case": "taiwan-2024", "hours": 24}, "naka-april")
        later = render_evaluation({}, "naka-june")
        self.assertIn('name="cutoff"', early)
        self.assertIn("2011-06-15", early)
        self.assertNotIn("Both Naka wafer lines resumed", early)
        self.assertIn("Both Naka wafer lines resumed", later)
        self.assertIn("14 days late", later)
