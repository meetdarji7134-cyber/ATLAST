"""Verify cache-to-registry version gates through real cache and registry entry points."""

from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from source_cache import Response, refresh, store_snapshot
from store import Store
from world import World
from world_ingest import import_cached


def payload(value):
    return json.dumps(value).encode()


def clock(value):
    return lambda: datetime.fromisoformat(value).astimezone(timezone.utc)


def epoch(value):
    return int(clock(value)().timestamp() * 1000)


def quake(received, revised, *, magnitude):
    return {"type": "FeatureCollection", "metadata": {"generated": epoch(received)}, "features": [{
        "type": "Feature", "id": "us1234xyz",
        "geometry": {"type": "Point", "coordinates": [0, 0, 10]},
        "properties": {"type": "earthquake", "mag": magnitude, "magType": "mw", "place": "Test catalog place",
                       "time": epoch("2025-01-10T10:00:00Z"), "updated": epoch(revised)},
    }]}


class WorldIngestTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        parent = Path(directory.name)
        self.world = World(Store(parent / "atlas.db"))
        self.cache = parent / "sources"

    def capture(self, provider, received, data, *, offline=False):
        if offline:
            return store_snapshot(self.cache, provider, payload(data), now=clock(received))
        return refresh(self.cache, provider, now=clock(received), force=True,
                       fetch=lambda *_: Response(200, payload(data), {}))

    def feed_events(self, cutoff=None):
        return [row for row in self.world.snapshot(cutoff)["events"] if row["id"].startswith("feed-")]

    def test_live_revisions_retain_first_acquisition_and_replay(self):
        first = "2025-01-10T11:00:00Z"
        second = "2025-01-10T13:00:00Z"
        third = "2025-01-10T14:00:00Z"
        self.capture("usgs", first, quake(first, "2025-01-10T10:15:00Z", magnitude=4.5))
        self.assertEqual(import_cached(self.world, self.cache, "usgs")["records"], 3)
        self.assertEqual(self.feed_events("2025-01-10T10:50:00Z"), [])
        old, = self.feed_events(first)
        self.assertEqual(old["coordinates"], [0, 0])
        self.assertEqual(old["observed_at"], "2025-01-10T10:00:00.000000Z")
        self.assertEqual(old["attributes"]["document_version"], "2025-01-10T10:15:00.000000Z")
        updated = "2025-01-10T12:00:00Z"
        self.capture("usgs", second, quake(second, updated, magnitude=4.8))
        self.assertEqual(import_cached(self.world, self.cache, "usgs")["events"], 1)
        new, = self.feed_events(second)
        self.assertEqual(new["supersedes"], old["id"])
        self.assertEqual(self.feed_events("2025-01-10T12:45:00Z")[0]["id"], old["id"])
        self.assertEqual(new["attributes"]["measurements"][0]["value"], 4.8)
        self.capture("usgs", third, quake(third, updated, magnitude=4.8))
        again = import_cached(self.world, self.cache, "usgs")
        self.assertEqual((again["records"], again["duplicates"]), (0, 1))
        self.assertEqual(self.feed_events(third)[0]["available_at"], new["available_at"])

    def test_noaa_advisory_is_visible_from_receipt_until_expiry(self):
        received = "2025-02-03T12:00:00Z"
        expires = "2025-02-03T18:00:00Z"
        record = {"type": "Feature", "geometry": None, "properties": {
            "id": "urn:oid:3.1", "status": "Actual", "event": "Winter Storm Warning",
            "sent": "2025-02-03T11:00:00Z", "effective": "2025-02-03T14:00:00Z", "expires": expires,
            "areaDesc": "Example County",
        }}
        self.capture("noaa", received, {"type": "FeatureCollection", "features": [record]}, offline=True)
        self.assertEqual(import_cached(self.world, self.cache, "noaa")["events"], 1)
        self.assertEqual(self.feed_events("2025-02-03T11:59:59Z"), [])
        alert, = self.feed_events(received)
        self.assertEqual(alert["verification"], "unverified")
        self.assertEqual(alert["attributes"]["published_at"], "2025-02-03T11:00:00.000000Z")
        self.assertEqual(alert["attributes"]["effective_at"], "2025-02-03T14:00:00.000000Z")
        self.assertIsNone(alert["observed_at"])
        self.assertNotIn("coordinates", alert)
        self.assertEqual(self.feed_events(expires), [])

    def test_file_snapshot_can_gain_live_provenance_without_overwriting_it_later(self):
        first = "2025-01-10T11:00:00Z"
        second = "2025-01-10T13:00:00Z"
        third = "2025-01-10T14:00:00Z"
        upstream = "2025-01-10T10:15:00Z"
        self.capture("usgs", first, quake(first, upstream, magnitude=4.5), offline=True)
        import_cached(self.world, self.cache, "usgs")
        file_record, = self.feed_events(first)
        self.assertEqual(file_record["verification"], "unverified")
        self.capture("usgs", second, quake(second, upstream, magnitude=4.5))
        import_cached(self.world, self.cache, "usgs")
        live_record, = self.feed_events(second)
        self.assertEqual(live_record["verification"], "reported")
        self.assertEqual(live_record["supersedes"], file_record["id"])
        self.capture("usgs", third, quake(third, third, magnitude=5.5), offline=True)
        result = import_cached(self.world, self.cache, "usgs")
        self.assertEqual((result["events"], result["outdated"]), (0, 1))
        self.assertEqual(self.feed_events(third)[0]["id"], live_record["id"])

    def test_eonet_restricts_to_natural_events_and_preserves_polygon_provenance(self):
        received = "2025-04-05T08:00:00Z"
        event = {"id": "EONET_42", "title": "Catalog flood", "closed": None,
                 "geometry": [{"date": "2025-04-05T07:00:00Z", "type": "Polygon",
                               "coordinates": [[[179, 1], [-179, 1], [-179, 2], [179, 1]]]}],
                 "categories": [{"id": "floods"}]}
        unrelated = event | {"id": "EONET_43", "categories": [{"id": "manmade"}]}
        self.capture("eonet", received, {"events": [event, unrelated]})
        result = import_cached(self.world, self.cache, "eonet")
        self.assertEqual((result["events"], result["excluded"]), (1, 1))
        flood, = self.feed_events(received)
        self.assertEqual(flood["source_url"], "https://eonet.gsfc.nasa.gov/api/v3/events/EONET_42")
        self.assertEqual(flood["attributes"]["geometry_type"], "Polygon")
        self.assertNotIn("coordinates", flood)
        self.assertEqual(flood["verification"], "reported")

    def test_missing_or_corrupt_cache_leaves_registry_intact(self):
        self.assertEqual(import_cached(self.world, self.cache, "usgs")["state"], "missing")
        self.cache.mkdir()
        (self.cache / "usgs.json").write_text('{"format":"atlas.source-cache.v1","namespace":"usgs"}')
        with self.assertRaisesRegex(ValueError, "digest"):
            import_cached(self.world, self.cache, "usgs")
        self.assertEqual(self.feed_events(), [])
