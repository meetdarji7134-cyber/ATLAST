"""Provider contract, freshness and rate-limit regressions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
import unittest

from source_cache import Response, normalize, refresh, source_dashboard, source_status, store_snapshot
from sources import _decode, disclosure_records, earthquake_records
from tests.test_geo import feature

UTC = timezone.utc
AQUI = "2026-12-26T17:30:00Z"
SECCIK = "1046179"
ACTORS = {"contact": "operator@example.test"}
SEC_FIXTURE = Path(__file__).resolve().parents[1].joinpath("fixtures") / "geo" / "sec-tsmc-companyfacts-slice.json"


def payload(at=AQUI, features=None):
    version = int(datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp() * 1_000)
    return {"type": "FeatureCollection", "metadata": {"generated": version},
            "features": features if features is not None else [feature()]}


def ok(value, etag='"one"'):
    return Response(200, json.dumps(value).encode(), {"eTAG": etag})


class SourceHardeningTests(unittest.TestCase):
    def test_future_observation_and_old_mixed_feed(self):
        future = earthquake_records(feature(), ingested_at="2024-01-01T00:00:00Z")
        self.assertEqual(future["records"], [])
        self.assertIn("follows the ingestion", future["rejected"][0]["reason"])
        old = earthquake_records(payload("2024-04-04T00:00:00Z", [feature(), feature()]),
                                 ingested_at=AQUI, network=True)
        self.assertEqual((old["state"], old["quality"], old["freshness"]), ("stale", "partial", "stale"))
        with self.assertRaisesRegex(ValueError, "generation"):
            earthquake_records(payload(), ingested_at="2025-01-01T00:00:00Z", network=True)

    def test_duplicate_json_and_bad_sec_future_date(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            _decode(b'{"value":1,"value":2}')
        bad = json.loads(SEC_FIXTURE.read_text())
        entry = bad["facts"]["ifrs-full"]["Revenue"]["units"]["TWD"][0]
        bad["facts"]["ifrs-full"]["Revenue"]["units"]["TWD"].append(entry | {"filed": "9999-12-31"})
        result = disclosure_records(bad, ingested_at=AQUI)
        self.assertEqual((result["state"], len(result["records"]), len(result["rejected"])), ("partial", 1, 1))

    def test_past_source_cache_freshness_cannot_be_resurrected_by_clock_change(self):
        with TemporaryDirectory() as directory:
            refresh(directory, "usgs", now=AQUI, fetch=lambda *args: ok(payload()))
            self.assertEqual(source_status(directory, "usgs", now="2026-12-26T17:31:00Z")["state"], "healthy")
            self.assertEqual(source_status(directory, "usgs", now="2026-12-26T17:33:00Z")["state"], "stale")
            self.assertEqual(source_status(directory, "usgs", now="2026-12-26T17:00:00Z")["records"], [])

    def test_conditional_refresh_preserves_acquisition_and_failure_isolated(self):
        with TemporaryDirectory() as directory:
            initial = refresh(directory, "usgs", now=AQUI, fetch=lambda *args: ok(payload()))
            def check_etag(url, headers, timeout):
                self.assertTrue(url.startswith("https://earthquake.usgs.gov/"))
                self.assertEqual(headers["If-None-Match"], '"one"')
                self.assertEqual(timeout, 8)
                return Response(304, b"", {})
            verified = refresh(directory, "usgs", now="2026-12-26T17:33:00Z", fetch=check_etag)
            self.assertEqual(initial["records"], verified["records"])
            self.assertEqual(verified["received_at"], AQUI)
            self.assertEqual(verified["verified_at"], "2026-12-26T17:33:00Z")
            sec = refresh(directory, "sec", cik=SECCIK, now="2026-12-26T17:33:00Z", **ACTORS,
                          fetch=lambda *args: Response(429, b"", {"Retry-After": "90"}))
            self.assertEqual((sec["state"], sec["retry_after"]), ("rate-limited", "2026-12-26T17:34:30Z"))
            def unexpected(*args):
                self.fail("A provider request escaped the persisted Retry-After window.")
            self.assertEqual(refresh(directory, "sec", cik=SECCIK, force=True, **ACTORS,
                                     now="2026-12-26T17:33:30Z", fetch=unexpected)["state"], "rate-limited")
            self.assertEqual(source_status(directory, "usgs", now="2026-12-26T17:33:30Z")["state"], "healthy")
            self.assertTrue(all("records" not in row for row in source_dashboard(
                directory, now="2026-12-26T17:33:30Z")))

    def test_bound_retry_rate_and_independent_corruption(self):
        with TemporaryDirectory() as directory:
            attempts = iter([Response(503, b"", {}), ok(json.loads(SEC_FIXTURE.read_text()))])
            sleeps = []
            current = refresh(directory, "sec", cik=SECCIK, now=AQUI, **ACTORS,
                              fetch=lambda *args: next(attempts), pause=sleeps.append)
            self.assertEqual((current["state"], current["record_count"], sleeps), ("healthy", 1, [1]))
            self.assertNotIn("operator@example.test", next(Path(directory).glob("sec-*.json")).read_text())
            newer = refresh(directory, "sec", cik=SECCIK, now="2026-12-26T20:30:00Z", **ACTORS,
                            fetch=lambda *args: Response(429, b"", {}))
            self.assertEqual((newer["state"], newer["mode"], newer["record_count"]), ("rate-limited", "fallback", 1))
            only_file = next(Path(directory).glob("sec-*.json"))
            only_file.write_text(only_file.read_text().replace('"value":2161735800000', '"value":0'))
            self.assertEqual(source_status(directory, "sec", cik=SECCIK, now=AQUI)["state"], "invalid")
            self.assertEqual(source_status(directory, "usgs", now=AQUI)["state"], "missing")

    def test_concurrent_refresh_respects_provider_rate_window(self):
        with TemporaryDirectory() as directory:
            count = []
            guard = Lock()
            def fetch(*args):
                with guard:
                    count.append(1)
                return ok(payload())
            with ThreadPoolExecutor(max_workers=4) as pool:
                states = list(pool.map(lambda _: refresh(directory, "usgs", force=True, now=AQUI, fetch=fetch),
                                       range(4)))
            self.assertEqual(len(count), 1)
            self.assertTrue(all(state["state"] == "healthy" for state in states))

    def test_nasa_validation_and_noaa_null_geometry_and_expiry(self):
        eonet = {"id": "EONET_1", "title": "Example hazards feed shape", "closed": None,
                 "categories": [{"id": "severeStorms"}],
                 "geometry": [{"date": "2026-12-25T12:00:00Z", "type": "Point", "coordinates": [0, 0]}]}
        nasa = normalize("eonet", {"events": [eonet, eonet, eonet | {"id": "bad"}]}, acquired_at=AQUI)
        self.assertEqual((nasa["state"], len(nasa["rejected"])), ("partial", 2))
        self.assertEqual(nasa["records"][0]["geometry"]["coordinates"], [0, 0])
        self.assertIsNone(nasa["records"][0]["published_at"])
        noaa = {"type": "FeatureCollection", "features": [{
            "type": "Feature", "geometry": None, "properties": {"id": "urn:oid:example-alert",
              "event": "Wind Advisory", "areaDesc": "Example location", "status": "Actual",
              "sent": "2026-12-26T11:00:00-06:00", "effective": "2026-12-26T17:00:00Z",
              "expires": "2026-12-26T18:00:00Z"}}]}
        with TemporaryDirectory() as directory:
            initial = store_snapshot(directory, "noaa", json.dumps(noaa).encode(), now=AQUI)
            self.assertEqual((initial["state"], initial["record_count"]), ("offline", 1))
            self.assertIsNone(initial["records"][0]["geometry"])
            late = source_status(directory, "noaa", now="2026-12-26T18:00:00Z")
            self.assertEqual(late["record_count"], 0)
