"""Location scope, provider validation, cutoffs, and safe source-grounded answers."""
from pathlib import Path
from http.client import HTTPConnection
import json
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

from location_intelligence import answer_location, briefing, catalog, transport
from location_sources import feed_at, refresh
from source_cache import Response, refresh as refresh_world_source
from store import Store, StoreError
from tests.test_app import running_server
from world import World

CAPTURE = "2025-04-20T12:00:05Z"
PRE_CAPTURE = "2025-04-20T12:00:04Z"
LATE = "2025-04-20T15:00:00Z"

WEATHER = {
    "latitude": 38.72, "longitude": -9.13, "utc_offset_seconds": 0,
    "current": {"time": "2025-04-20T12:00", "temperature_2m": 14, "relative_humidity_2m": 62, "wind_speed_10m": 13.8},
    "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%", "wind_speed_10m": "km/h"},
    "daily": {"time": ["2025-04-20", "2025-04-21", "2025-04-22"], "temperature_2m_max": [16, 17, 18],
              "temperature_2m_min": [8, 9, 10], "precipitation_probability_max": [5, 20, 10]},
    "daily_units": {"temperature_2m_max": "°C", "temperature_2m_min": "°C", "precipitation_probability_max": "%"},
}


def weather_response(body=WEATHER):
    return Response(200, json.dumps(body).encode(), {})


def section(brief, key):
    return next(row for row in brief["sections"] if row["id"] == key)


class LocationTests(unittest.TestCase):
    def test_six_cities_and_country_statistics_remain_country_scope(self):
        data = catalog()
        self.assertEqual({item["id"] for country in data["countries"] for item in country["cities"]},
                         {"lisbon", "porto", "faro", "rotterdam", "amsterdam", "eindhoven"})
        for country in data["countries"]:
            for place in country["cities"]:
                brief = briefing(place["id"])
                self.assertTrue(section(brief, "aviation")["records"])
                references = section(brief, "economics")["records"]
                self.assertEqual(references[0]["scope"], "country")
                self.assertEqual(references[0]["scope_relation"], "country context")
                direct_city_economy = answer_location(brief, "What is this city's city-level GDP?")
                self.assertEqual(direct_city_economy["status"], "abstained")
        with self.assertRaises(StoreError):
            briefing("portugal/rotterdam")

    def test_public_record_replay_schedule_and_correction_are_distinct(self):
        before = briefing("netherlands", "2025-02-20T14:17:59Z")
        after = briefing("netherlands", "2025-02-20T14:18:00Z")
        self.assertEqual([r["value"] for r in section(before, "trade")["records"]], [0.0])
        self.assertEqual([r["value"] for r in section(after, "trade")["records"]], [-1.1])
        before_announced = briefing("amsterdam", "2024-11-20T00:00:00Z")
        self.assertEqual(section(before_announced, "scheduled-events")["records"], [])
        announced = briefing("amsterdam")
        self.assertEqual(section(announced, "scheduled-events")["records"][0]["classification"], "announced schedule")
        after_event = briefing("amsterdam", "2025-06-22T00:00:01Z")
        self.assertEqual(section(after_event, "scheduled-events")["records"], [])

    def test_transport_only_reports_aggregates_for_selected_place_and_period(self):
        brief = transport("rotterdam")
        self.assertEqual({r["id"] for r in brief["sections"]}, {"aviation", "maritime"})
        rotterdam = section(brief, "maritime")["records"]
        calls = next(row for row in rotterdam if row["metric"] == "ship-calls")
        self.assertEqual((calls["value"], calls["comparable_value"]), (27617, 27886))
        self.assertTrue(all(row["scope"] == "port" for row in rotterdam))
        self.assertFalse(section(transport("eindhoven"), "maritime")["records"])
        self.assertEqual(answer_location(brief, "How long is the port queue right now?")["status"], "abstained")

    def test_analyst_citations_respect_scope_clock_and_numbers(self):
        state = briefing("lisbon")
        identified = answer_location(state, "How many airport movements were there in Lisbon?")
        self.assertIn("225,268", identified["answer"])
        self.assertIn("2024", identified["answer"])
        self.assertEqual(identified["citations"][0]["id"], "lis-movements-2024")
        self.assertTrue(all(row["available_at"] <= state["cutoff"] for row in identified["citations"]))
        for question in ("How many airport movements were there in Amsterdam?",
                         "How many flights were there at 2024-09-04?",
                         "What is the current total of live aviation arrivals?",
                         "Can you track a vessel from Lisbon?",
                         "What seismic events happened in the last 24 hours?"):
            with self.subTest(question=question):
                self.assertEqual(answer_location(state, question)["status"], "abstained")

    def test_world_registry_rejects_mismatched_cutoff_and_unverified_markers(self):
        key = "2025-04-20T12:00:00Z"
        with TemporaryDirectory() as directory:
            world = World(Store(Path(directory) / "locations.sqlite3"))
            data = world.snapshot(key)
            event = {"id": "fictional-location-test", "name": "Unverified earthquake", "source_url": "https://www.usgs.gov/",
                     "classification": "public", "access": "public", "verification": "unverified", "domain": "natural-hazards",
                     "coordinates": [-9.1393, 38.7223], "available_at": data["cutoff"], "observed_at": data["cutoff"],
                     "content_digest": "record"}
            data["events"].append(event)
            self.assertEqual(len(section(briefing("lisbon", key, world_snapshot=data), "earthquakes")["records"]), 1)
            event["verification"] = "reported"
            self.assertEqual(len(section(briefing("lisbon", key, world_snapshot=data), "earthquakes")["records"]), 2)
            self.assertEqual(len(section(briefing("lisbon", PRE_CAPTURE, world_snapshot=data), "earthquakes")["records"]), 1)

    def test_weather_retains_independent_source_state_and_cannot_leak(self):
        fetch = lambda *args: weather_response()
        with TemporaryDirectory() as directory:
            actual = refresh(directory, "lisbon", now=CAPTURE, fetch=fetch)
            self.assertEqual((actual["state"], actual["http_status"], len(actual["records"])), ("fresh-cache", 200, 12))
            self.assertEqual(feed_at(directory, "lisbon", PRE_CAPTURE)["records"], [])
            self.assertEqual(feed_at(directory, "porto", CAPTURE)["state"], "missing")
            state = briefing("lisbon", CAPTURE, cache_directory=directory)
            self.assertEqual(section(state, "weather")["status"], "fresh-cache")
            tomorrow = answer_location(state, "What's the weather forecast in Lisbon tomorrow?")
            self.assertTrue(tomorrow["citations"])
            self.assertTrue(all(row["effective_at"].startswith("2025-04-21") for row in tomorrow["citations"]))
            stale = briefing("lisbon", LATE, cache_directory=directory)
            self.assertEqual(section(stale, "weather")["status"], "stale")
            self.assertEqual(answer_location(stale, "What is the weather right now?")["status"], "abstained")

    def test_caching_deduplication_retry_and_invalid_upstream_fallback(self):
        with TemporaryDirectory() as directory:
            refresh(directory, "lisbon", now=CAPTURE, fetch=lambda *args: weather_response())
            fresh = "2025-04-20T12:02:03Z"
            rerun = refresh(directory, "lisbon", now=fresh, force=True, fetch=lambda *args: weather_response())
            self.assertEqual(rerun["received_at"], feed_at(directory, "lisbon", CAPTURE)["received_at"])
            self.assertNotEqual(rerun["received_at"], rerun["checked_at"])
            errors = []
            def bad(*args):
                errors.append(args[0])
                if len(errors) == 1:
                    raise TimeoutError()
                return weather_response(WEATHER | {"longitude": 150})
            issued = refresh(directory, "lisbon", now=LATE, force=True, fetch=bad, pause=lambda _: None)
            self.assertEqual(len(errors), 2)
            self.assertEqual((issued["state"], len(issued["records"])), ("fallback", 12))
            self.assertEqual(feed_at(directory, "lisbon", CAPTURE)["state"], "fresh-cache")
            rate_limited = "2025-04-20T15:05:00Z"
            blocked = refresh(directory, "lisbon", now=rate_limited, force=True,
                              fetch=lambda *_: Response(429, b"", {"Retry-After": "120"}))
            self.assertEqual(blocked["http_status"], 429)
            self.assertEqual(blocked["retry_after"], "2025-04-20T15:07:00.000000Z")
            paused = refresh(directory, "lisbon", now="2025-04-20T15:06:30Z", force=True,
                             fetch=lambda *_: self.fail("Refresh ignored Retry-After"))
            self.assertEqual(paused["state"], "fallback")

    def test_ecb_response_validation_and_fixture_value(self):
        csv_data = (b"KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n"
                    b"EXR.D.USD.EUR.SP00.A,2025-04-17,1.136,A\n")
        with TemporaryDirectory() as directory:
            received = refresh(directory, "eur-usd", now=CAPTURE,
                               fetch=lambda *_: Response(200, csv_data, {}))
            self.assertEqual(received["records"][0]["value"], 1.136)
            prior = briefing("faro", PRE_CAPTURE, cache_directory=directory)
            self.assertEqual([row["classification"] for row in section(prior, "currency")["records"]], ["published"])
            incorrect = csv_data.replace(b"EXR.D.USD", b"EXR.D.CAD")
            later = refresh(directory, "eur-usd", now=LATE, force=True,
                            fetch=lambda *_: Response(200, incorrect, {}))
            self.assertEqual(later["state"], "fallback")
            self.assertEqual(later["records"][0]["unit"], "USD per EUR")
            self.assertEqual(later["records"][0]["value"], 1.136)

    def test_noaa_accepts_application_identity_and_sec_requires_actual_operator_contact(self):
        with TemporaryDirectory() as directory:
            headers = []
            def empty_response(_url, request_headers, _limit):
                headers.append(request_headers["User-Agent"])
                return Response(200, b'{"type":"FeatureCollection","features":[]}', {})
            result = refresh_world_source(directory, "noaa", now=CAPTURE, fetch=empty_response)
            self.assertEqual(result["record_count"], 0)
            self.assertEqual(headers, ["ATLAS/3.0 source reader"])
            with self.assertRaises(ValueError):
                refresh_world_source(directory, "sec", cik="1046179", now=CAPTURE, fetch=empty_response)

    def test_normal_location_api_shares_cache_cutoff_and_source_monitor(self):
        with TemporaryDirectory() as directory, running_server(Path(directory) / "case.sqlite3") as server:
            refresh(server.source_directory, "lisbon", now=CAPTURE, fetch=lambda *_: weather_response())
            def get(path, **fields):
                connection = HTTPConnection(*server.server_address, timeout=4)
                try:
                    connection.request("GET", path + ("?" + urlencode(fields) if fields else ""))
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    return json.loads(response.read())
                finally:
                    connection.close()
            cities = get("/api/locations")
            self.assertEqual(len(cities["countries"]), 2)
            prior = get("/api/locations/briefing", location="lisbon", cutoff=PRE_CAPTURE)
            known = get("/api/locations/briefing", location="lisbon", cutoff=CAPTURE)
            self.assertEqual(section(prior, "weather")["status"], "unavailable")
            self.assertEqual(section(known, "weather")["status"], "fresh-cache")
            analyst = get("/api/locations/analyst", location="lisbon", cutoff=CAPTURE, q="Weather right now in Lisbon?")
            self.assertEqual(analyst["status"], "answered")
            self.assertIn("14 °C", analyst["answer"])
            tracked = get("/api/v3/source-health")["providers"]
            self.assertEqual(next(item for item in tracked if item["scope"] == "lisbon")["record_count"], 3)
