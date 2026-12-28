"""Historical and provider-boundary regressions for the geographic workspace."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from geo import great_circle_km, geography_data, _fixture
from sources import coordinate_pair, disclosure_records, earthquake_records, fetch_provider
from store import Store

NOW = "2026-12-26T17:30:00Z"


def feature(coordinates=(121.7, 23.8, 11), event_id="us7000m9g4"):
    return {
        "type": "Feature", "id": event_id,
        "geometry": {"type": "Point", "coordinates": coordinates},
        "properties": {"type": "earthquake", "mag": 7.4, "magType": "mww",
                       "place": "Eastern Taiwan", "time": 1712102292173, "updated": 1712103110712},
    }


class SourceAdapterTests(unittest.TestCase):
    def test_coordinates_preserve_zero_and_reject_corruption(self):
        self.assertTrue(coordinate_pair([0, 0]))
        for values in ([True, 0], [0, 90.01], [], [0], [float("nan"), 0], [0, "0"], [-180.1, 0]):
            self.assertFalse(coordinate_pair(values))
        mixed = {"type": "FeatureCollection", "features": [
            feature([0, 0, 0]), feature([181, 0], event_id="bad001"), feature([0, 0, 0])]}
        bundle = earthquake_records(mixed, ingested_at=NOW)
        self.assertEqual((bundle["state"], len(bundle["records"]), len(bundle["rejected"])), ("partial", 1, 2))
        record = bundle["records"][0]
        self.assertEqual((record["longitude"], record["latitude"]), (0, 0))
        self.assertIsNone(record["published_at"])
        self.assertIsNone(record["exercise_available_at"])
        self.assertEqual(len(record["source_digest"]), 64)

    def test_missing_and_invalid_records_have_distinct_state(self):
        self.assertEqual(earthquake_records(
            {"type": "FeatureCollection", "features": []}, ingested_at=NOW)["state"], "missing")
        self.assertEqual(earthquake_records(
            {"type": "FeatureCollection", "features": [feature([None, None])]}, ingested_at=NOW
        )["state"], "invalid")
        with self.assertRaises(ValueError):
            earthquake_records({}, ingested_at=NOW)

    def test_live_independent_failure_and_stale_feed(self):
        failure = HTTPError("https://data.sec.gov", 429, "limit", None, None)
        with patch("sources._fetch", side_effect=[failure, feature()]):
            sec = fetch_provider("sec", cik="1046179", contact="operator@example.test")
            usgs = fetch_provider("usgs")
        self.assertEqual((sec["state"], usgs["state"]), ("rate-limited", "healthy"))
        with self.assertRaises(ValueError):
            fetch_provider("sec", cik="1?inject=2", contact="operator@example.test")
        stale = earthquake_records({"type": "FeatureCollection", "metadata": {"generated": 1712103110712},
                                    "features": [feature()]}, ingested_at=NOW, network=True)
        self.assertEqual(stale["state"], "stale")

    def test_sec_separate_publication_precision(self):
        fixture = _fixture("sec-tsmc-companyfacts-slice.json")
        early = disclosure_records(fixture, ingested_at=NOW, as_of="2024-04-18T23:59:00Z")
        self.assertEqual(early["records"], [])
        late = disclosure_records(fixture, ingested_at=NOW, as_of="2024-04-19T05:00:00Z")
        row = late["records"][0]
        self.assertEqual(row["value"], 2161735800000)
        self.assertEqual(row["unit"], "TWD")
        self.assertIsNone(row["published_at"])
        self.assertEqual(row["publication_date"], "2024-04-18")


class GeographicCaseTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.store = Store(Path(self.work.name) / "atlas.sqlite3")

    def view(self, hours, site="fab-a", case="taiwan-2024"):
        return self.store.view(case, hours, site)

    def test_replay_gates_origin_revision_disclosure_and_case(self):
        self.assertIsNone(geography_data(self.view(0))["incident"])
        early = geography_data(self.view(24))
        self.assertEqual(early["incident"]["longitude"], 121.7)
        self.assertEqual(early["incident"]["magnitude"], 7.4)
        self.assertEqual(early["incident"]["origin_solution_magnitude"], 7.5)
        self.assertEqual(early["disclosures"], [])
        reported = geography_data(self.view(384))
        self.assertEqual(reported["incident"]["longitude"], 121.7)
        self.assertEqual(len(reported["disclosures"]), 1)
        self.assertEqual(reported["disclosures"][0]["accepted_at"], "2024-04-18T10:27:53.000Z")
        revised = geography_data(self.view(1703))
        self.assertAlmostEqual(revised["incident"]["longitude"], 121.5976)
        self.assertEqual(geography_data(self.view(24)), early)

        unrelated = deepcopy(self.view(384))
        unrelated["case"]["id"] = "another-case"
        hidden = geography_data(unrelated)
        self.assertIsNone(hidden["incident"])
        self.assertEqual(hidden["locations"], [])
        self.assertEqual(hidden["disclosures"], [])

        self.store.create_case("taiwan-research", "Cloned Taiwan exercise", "analyst", "geo-clone-test")
        clone = geography_data(self.view(384, case="taiwan-research"))
        self.assertEqual(clone["case"], "taiwan-research")
        self.assertEqual(clone["incident"], reported["incident"])
        self.assertEqual(len(clone["disclosures"]), 1)
        self.assertEqual(geography_data(self.view(24, case="taiwan-research"))["disclosures"], [])

    def test_distance_and_alternative_paths_are_scoped(self):
        a = geography_data(self.view(24))
        b = geography_data(self.view(24, "fab-b"))
        fab_a = next(item for item in a["locations"] if item["id"] == "fab-a")
        fab_b = next(item for item in a["locations"] if item["id"] == "fab-b")
        self.assertEqual(fab_a["distance_km"], 28.6)
        self.assertTrue(fab_a["within_screening_radius"])
        self.assertFalse(fab_b["within_screening_radius"])
        self.assertTrue(a["paths"])
        self.assertFalse(b["paths"])
        self.assertNotEqual(a["dependencies"], b["dependencies"])
        with self.assertRaises(ValueError):
            geography_data(self.view(24), radius_km=101)

    def test_spherical_distance_wraps_and_is_symmetric(self):
        self.assertAlmostEqual(great_circle_km([179.5, 0], [-179.5, 0]), 111.195, places=2)
        self.assertAlmostEqual(great_circle_km([0, 90], [0, -90]), 20015.114, places=2)
        self.assertEqual(great_circle_km([0, 0], [0, 0]), 0)
        self.assertAlmostEqual(great_circle_km([12, 40], [89, 23]), great_circle_km([89, 23], [12, 40]))
        with self.assertRaises(ValueError):
            great_circle_km([0, 91], [0, 0])
