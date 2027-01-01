"""Independent integration checks for the V3 loopback workbench."""

from contextlib import ExitStack
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.parse import urlencode

from tests.test_app import running_server


INITIAL = "2025-04-20T12:00:00Z"
LATER = "2025-04-20T13:00:00Z"
EARLIER = "2025-04-20T11:59:59Z"
SHELTER = "exercise-shelter-allocation"
MODEL = "shelter-allocation"
QUESTION = ("If 90 people need shelter, 35 beds already exist and the incremental budget is zero, "
            "report the unresolved requirement.")


class WorkbenchIntegration(TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        directory = Path(resources.enter_context(TemporaryDirectory()))
        self.server = resources.enter_context(running_server(directory / "workbench.sqlite3"))

    def request(self, path, *, query=None, form=None, status=200):
        connection = HTTPConnection(*self.server.server_address, timeout=5)
        target = path + ("?" + urlencode(query) if query else "")
        try:
            if form is None:
                connection.request("GET", target)
            else:
                fields = {"csrf": self.server.csrf, **form}
                connection.request("POST", target, urlencode(fields), {
                    "Origin": self.server.origin,
                    "Content-Type": "application/x-www-form-urlencoded",
                })
            response = connection.getresponse()
            body = response.read().decode("utf-8")
            self.assertEqual(response.status, status, body[:250])
            return body, dict(response.getheaders())
        finally:
            connection.close()

    def get(self, path, **query):
        return json.loads(self.request(path, query=query)[0])

    def test_shell_assets_and_classic_entry_points(self):
        shell, headers = self.request("/")
        shared, _ = self.request("/workbench", query={"view": "locations", "location": "lisbon"})
        self.assertEqual(shell, shared)
        self.assertIn(self.server.csrf, shell)
        self.assertIn('aria-label="Historical replay"', shell)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        self.assertIn("connect-src 'self'", headers["Content-Security-Policy"])
        for asset, content_type in {
            "v3-workbench.js": "text/javascript", "v3-views.js": "text/javascript",
            "v3-map.js": "text/javascript", "v3-workbench.css": "text/css", "v3-map.css": "text/css",
            "v3-mark.svg": "image/svg+xml", "v3-earth.json": "application/json",
        }.items():
            with self.subTest(asset=asset):
                body, metadata = self.request("/static/" + asset)
                self.assertTrue(body)
                self.assertEqual(metadata["Content-Type"].split(";", 1)[0], content_type)
        self.request("/static/v3-workbench.html", status=404)
        self.assertIn("Taiwan earthquake replay", self.request("/manufacturing")[0])
        self.assertIn("Global overview", self.request("/world")[0])
        self.assertEqual(self.get("/api", hours=24)["plan"]["savings"], 63_000)

    def test_analyst_round_trips_exact_inputs_until_explicit_authorization(self):
        scope = {"event": SHELTER, "cutoff": INITIAL}
        answer = self.get("/api/world/analyst", **scope, q=QUESTION)
        self.assertEqual(answer["status"], "answered")
        calculation = answer["calculation"]
        interpretation = calculation["interpretation"]
        self.assertTrue(interpretation["requires_confirmation"])
        fields = {row["name"]: row for row in interpretation["fields"]}
        for name, value in {"people": 90, "existing_beds": 35, "budget": 0}.items():
            self.assertEqual((fields[name]["origin"], fields[name]["value"]), ("explicit", value))
        values = {f"x_{name}": field["value"] for name, field in fields.items()}
        preview = self.get("/api/world", **scope, model=MODEL, **values)
        self.assertEqual(preview["scenario"], calculation["result"])
        self.assertEqual(preview["decisions"], [])
        scenario = preview["scenario"]
        option = next(row for row in scenario["options"] if row["id"] == scenario["recommendation"])
        self.assertEqual(option["metrics"]["unmet_people"], 55)

        self.request("/world/propose", form={**scope, **values, "model": MODEL, "role": "analyst",
                                           "request_id": "qa-v3-propose", "rationale": "Replay explicit inputs"}, status=303)
        decision, = self.get("/api/world", **scope)["decisions"]
        self.assertEqual(decision["result"]["inputs"]["budget"], 0)
        self.assertFalse(decision["active"])
        review = {"event": SHELTER, "cutoff": LATER, "proposal": decision["id"], "verdict": "accepted",
                  "request_id": "qa-v3-approve", "rationale": "Authorized typed comparison"}
        self.request("/world/review", form={**review, "role": "analyst"}, status=403)
        self.request("/world/review", form={**review, "role": "reviewer"}, status=303)
        accepted, = self.get("/api/world", event=SHELTER, cutoff=LATER)["decisions"]
        self.assertTrue(accepted["active"])
        self.assertIsNone(self.get("/api/world", **scope)["decisions"][0]["review"])
        self.assertEqual(self.get("/api/world", event=SHELTER, cutoff=EARLIER)["decisions"], [])

    def test_location_errors_and_missing_provider_views_do_not_imply_live_data(self):
        for path, query, status in [
            ("/api/locations", {"location": "lisbon"}, 400),
            ("/api/locations/briefing", {"location": "unknown"}, 404),
            ("/api/locations/briefing", {"location": "lisbon", "cutoff": "invalid"}, 400),
            ("/api/locations/analyst", {"location": "lisbon", "q": "  "}, 400),
            ("/api/locations/analyst", {"location": "lisbon", "q": "x" * 421}, 400),
        ]:
            with self.subTest(path=path, query=query):
                self.request(path, query=query, status=status)
        catalog = self.get("/api/locations")
        places = {row["id"] for country in catalog["countries"] for row in country["cities"]}
        health = self.get("/api/v3/source-health")
        weather = [row for row in health["providers"] if row["provider"] == "open-meteo"]
        self.assertEqual({row["scope"] for row in weather}, places)
        self.assertTrue(all(row["state"] == "missing" and row["record_count"] == 0 for row in weather))
        answer = self.get("/api/locations/analyst", location="lisbon", cutoff=INITIAL, q="What's the weather right now?")
        self.assertEqual(answer["status"], "abstained")
        self.assertEqual(answer["citations"], [])
