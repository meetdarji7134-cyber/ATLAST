"""Portfolio-independent public-case and user-package regressions."""
from datetime import datetime, timedelta, timezone
import json
from urllib.parse import urlencode
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from case_catalog import calculate, case_view, catalog, install_case, load_case, parse_case
from http.client import HTTPConnection
from source_cache import Response, refresh
from tests.test_app import running_server


def packed(document):
    return json.dumps(document, ensure_ascii=False).encode()


class CaseCatalogTests(unittest.TestCase):
    def test_native_cases_keep_outcomes_behind_cutoff(self):
        identities = {item["id"] for item in catalog()}
        self.assertTrue({"hualien-2024", "naka-2011", "suez-2021", "naka-fire-2021",
                         "panama-drought-2023"} <= identities)
        taiwan = case_view("hualien-2024", "hualien-initial")
        self.assertEqual(taiwan["scenario"]["plan"]["order"], 800)
        self.assertEqual(taiwan["scenario"]["plan"]["savings"], 63000)
        self.assertEqual(len(taiwan["evidence"]), 1)
        initial = case_view("naka-2011", "naka-april")
        recovered = case_view("naka-2011", "naka-june")
        self.assertFalse(any(item["reported_outcome"] for item in initial["outcome"]["evaluation"]))
        self.assertTrue(any(item["reported_outcome"] for item in recovered["outcome"]["evaluation"]))

    def test_suez_observed_duration_uses_matching_clock_in_counterfactual(self):
        early = case_view("suez-2021", "closure")
        self.assertEqual({row["id"] for row in early["evidence"]}, {"imo-closure-26-mar"})
        self.assertFalse(early["outcome"]["reported"])
        self.assertEqual(early["case"]["checkpoints"][1]["label"], "Replay 2021-03-29")
        self.assertEqual(early["scenario"]["recommendation"], "reroute")
        self.assertEqual([option["total_cents"] for option in early["scenario"]["options"]],
                         [3_330_000, 2_500_000])
        just_early = case_view("suez-2021", "2021-03-29T14:59:59Z")
        self.assertEqual(just_early["outcome"]["reported"], [])
        refloated = case_view("suez-2021", "refloated")
        self.assertEqual(refloated["outcome"]["reported"][0]["value"], 6)
        self.assertEqual(refloated["case"]["checkpoints"][1]["label"], "29 March refloating update")
        evaluation = refloated["outcome"]["evaluation"]
        self.assertEqual(evaluation["elapsed_from_planning_days"], 3)
        plan = evaluation["counterfactual"]
        self.assertEqual((plan["recommendation"], plan["options"][0]["total_cents"]), ("wait", 635_000))
        self.assertTrue(plan["synthetic"])
        self.assertEqual(case_view("suez-2021", "closure"), early)

    def test_panama_plans_and_results_remain_distinct(self):
        old = case_view("panama-drought-2023", "reduction")
        revised = case_view("panama-drought-2023", "revised")
        confirmed = case_view("panama-drought-2023", "reported")
        self.assertEqual([item["value"] for item in old["outcome"]["forecasts"]], [20])
        self.assertEqual([item["value"] for item in revised["outcome"]["forecasts"]], [20, 24])
        self.assertEqual(revised["outcome"]["reported"], [])
        self.assertEqual(confirmed["outcome"]["evaluation"]["difference"], 4)

    def test_naka_fire_is_a_distinct_event_and_disclosures_are_gated(self):
        self.assertEqual(case_view("naka-fire-2021", "fire")["outcome"]["reported"], [])
        self.assertEqual([row["value"] for row in case_view("naka-fire-2021", "recovery")["outcome"]["reported"]], [88])
        result = case_view("naka-fire-2021", "recertification")
        self.assertEqual([row["value"] for row in result["outcome"]["reported"]], [88, 100])
        self.assertNotIn("renesas-june-capacity", {row["id"] for row in case_view("naka-2011")["evidence"]})

    def test_routing_budget_and_bounds(self):
        early = load_case("suez-2021")["model"]["inputs"]
        self.assertEqual(calculate("routing-v1", early | {"budget_cents": 10})["status"], "infeasible")
        self.assertEqual(calculate("routing-v1", early | {"budget_cents": 1_400_000})["recommendation"], "reroute")
        self.assertEqual(calculate("routing-v1", early | {"wait_days": 0})["recommendation"], "wait")
        for override in ({"wait_days": False}, {"wait_days": 1000}, {"currency": "JPY"}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                case_view("suez-2021", "closure", inputs=override)
        with self.assertRaises(ValueError):
            case_view("suez-2021", "2021-03-29T15:00:00")

    def test_imported_unseen_case_is_persistent_and_unverified(self):
        payload = load_case("suez-2021")
        payload["case"]["id"] = "operator-routing-test"
        payload["case"]["title"] = "Independent routing exercise"
        payload["model"]["inputs"]["wait_days"] = 9
        with TemporaryDirectory() as directory:
            self.assertEqual(install_case(packed(payload), directory), "operator-routing-test")
            self.assertEqual(install_case(packed(payload), directory), "operator-routing-test")
            resolved = case_view("operator-routing-test", "refloated", directory=directory)
            self.assertEqual(resolved["data_class"], "local-unverified")
            self.assertTrue(all(row["kind"] == "unverified" for row in resolved["evidence"]))
            self.assertTrue(all(row["confidence"] == "candidate" for row in resolved["relationships"]))
            self.assertIsNone(resolved["outcome"]["evaluation"])
            self.assertEqual(resolved["scenario"]["assumptions"]["wait_days"], 9)
            payload["case"]["title"] = "Conflicting upload"
            with self.assertRaises(ValueError):
                install_case(packed(payload), directory)
            self.assertEqual(case_view("operator-routing-test", directory=directory)["case"]["title"],
                             "Independent routing exercise")
            with self.assertRaises(ValueError):
                install_case(packed(load_case("suez-2021")), directory)

    def test_invalid_case_and_retroactive_corrections_rejected(self):
        with self.assertRaises(ValueError):
            parse_case(b'{"format":"one","format":"two"}')
        with self.assertRaises(ValueError):
            parse_case(b'x' * (128 * 1024 + 1))
        payload = load_case("suez-2021")
        payload["evidence"][0]["available_at"] = "2021-03-25T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "availability"):
            parse_case(packed(payload))
        payload = load_case("suez-2021")
        payload["evidence"][0]["summary"] = "Tampered without changing the digest."
        with self.assertRaisesRegex(ValueError, "digest"):
            parse_case(packed(payload))
        payload = load_case("suez-2021")
        payload["evidence"][0]["source_url"] = "https://user:password@www.imo.org/example"
        with self.assertRaisesRegex(ValueError, "credentials"):
            parse_case(packed(payload))
        payload = load_case("suez-2021")
        prior = payload["relationships"][0]
        payload["relationships"].append(prior | {"id": "new-identity", "supersedes": prior["id"]})
        with self.assertRaisesRegex(ValueError, "correction"):
            parse_case(packed(payload))
        with self.assertRaises(ValueError):
            load_case("../private")


class CaseHTTPIntegrationTests(unittest.TestCase):
    @staticmethod
    def request(server, path, *, method="GET", data=None, headers=None):
        client = HTTPConnection(server.authority, timeout=8)
        try:
            client.request(method, path, body=data, headers=headers or {})
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            client.close()

    @staticmethod
    def upload(server, document, *, origin=None, repeat_role=False):
        boundary = "atlas-test-case-unseen"
        parts = []
        ordinary = {"csrf": server.csrf, "role": "analyst", "request_id": "case-http-test"}
        for key, value in ordinary.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        if repeat_role:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="role"\r\n\r\nreviewer\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="inventory_file"; filename="case.json"\r\n'
                     f'Content-Type: application/json\r\n\r\n'.encode()
                     + document + f'\r\n--{boundary}--\r\n'.encode())
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}",
                   "Origin": origin or server.origin, "Sec-Fetch-Site": "same-origin"}
        return CaseHTTPIntegrationTests.request(server, "/cases/import", method="POST", data=b"".join(parts),
                                                headers=headers)

    def test_new_local_case_and_scoped_quotes_through_http(self):
        with TemporaryDirectory() as temp, running_server(Path(temp) / "case.sqlite3") as server:
            doc = load_case("suez-2021")
            doc["case"]["id"] = "unseen-port-review"
            doc["case"]["title"] = "Unseen West Berth <script>Probe123</script>"
            doc["model"]["inputs"]["wait_days"] = 4
            status, _, _ = self.upload(server, packed(doc), origin="https://outside.example")
            self.assertEqual(status, 403)
            status, _, _ = self.upload(server, packed(doc), repeat_role=True)
            self.assertEqual(status, 400)
            status, _, _ = self.upload(server, b'{"format":9}')
            self.assertEqual(status, 400)
            status, fields, _ = self.upload(server, packed(doc))
            self.assertEqual(status, 303)
            self.assertEqual(fields["Location"], "/cases?intel_case=unseen-port-review")
            status, _, html = self.request(server, fields["Location"])
            self.assertEqual(status, 200)
            self.assertNotIn(b"<script>Probe123</script>", html)
            self.assertIn(b"&lt;script&gt;Probe123&lt;/script&gt;", html)
            query = urlencode({"intel_case": "unseen-port-review", "cutoff": "closure"})
            status, _, data = self.request(server, f"/api/cases?{query}")
            self.assertEqual(status, 200)
            case = json.loads(data)
            self.assertEqual(case["data_class"], "local-unverified")
            self.assertEqual(case["scenario"]["recommendation"], "wait")
            self.assertEqual(case["evidence"][0]["kind"], "unverified")
            self.assertFalse(case["outcome"]["reported"])
            self.assertNotIn(b"29 March refloating update", data)
            bad_query = urlencode({"intel_case": "unseen-port-review", "cutoff": "2021-03-29T15:00:00"})
            self.assertEqual(self.request(server, f"/api/cases?{bad_query}")[0], 400)

    def test_provider_monitor_uses_adjacent_local_cache_and_rejects_force_query(self):
        with TemporaryDirectory() as temp, running_server(Path(temp) / "case.sqlite3") as server:
            endpoint = "https://example.invalid"
            observed = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
            nasa = {"events": [{"id": "EONET_42", "title": "Local validation smoke event", "closed": None,
                "geometry": [{"date": observed, "type": "Point", "coordinates": [1, 2]}],
                "categories": [{"id": "severeStorms"}]}]}
            refresh(server.source_directory, "eonet", fetch=lambda *args: Response(200, packed(nasa), {}))
            refresh(server.source_directory, "sec", cik="1046179", contact="cache-monitor@example.test",
                    fetch=lambda *args: Response(429, b"", {"Retry-After": "90"}))
            status, _, raw = self.request(server, "/api/sources")
            self.assertEqual(status, 200)
            health = {row["provider"]: row for row in json.loads(raw)["providers"]}
            self.assertEqual(health["eonet"]["record_count"], 1)
            self.assertEqual(health["sec"]["state"], "rate-limited")
            self.assertNotIn("records", health["eonet"])
            self.assertNotIn(b"cache-monitor@example.test", raw)
            malformed = urlencode({"url": endpoint, "force": "true"})
            self.assertEqual(self.request(server, f"/api/sources?{malformed}")[0], 400)
