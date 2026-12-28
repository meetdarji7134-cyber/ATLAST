"""Verify the shipped public replay through the registry and model entry points."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from store import Store
from world import BUNDLE, World, parse_bundle
from world_simulations import simulate, simulation_catalog


class WorldFixtureTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.world = World(Store(Path(directory.name) / "atlas.db"))

    def test_bundle_has_source_separation_and_event_coverage(self):
        _, records = parse_bundle(BUNDLE.read_bytes(), trusted=True)
        rows = {row["id"]: row for row, _ in records}
        for row, layer in records:
            if row["access"] == "restricted":
                self.assertEqual(row["classification"], "synthetic")
            if row["classification"] != "public":
                continue
            self.assertTrue(row["source_url"].startswith("https://"))
            if layer == "relationship":
                for ref in (row["origin_id"], row["target_id"], *row["evidence_ids"]):
                    self.assertEqual(rows[ref]["classification"], "public")
                    self.assertLessEqual(rows[ref]["available_at"], row["available_at"])
        snapshot = self.world.snapshot()
        event_domains = {row["domain"] for row in snapshot["events"] if row["classification"] == "public"}
        self.assertEqual(event_domains, {
            "natural-hazards", "maritime", "energy", "trade", "humanitarian", "civilian-relief-logistics",
            "enterprise", "environment", "transportation", "manufacturing",
        })
        for layer in ("entities", "relationships"):
            self.assertTrue(all(row["access"] == "public" for row in snapshot[layer]))

    def test_myanmar_replay_releases_distribution_and_appeal_separately(self):
        origin = self.world.snapshot("2025-03-30T12:00:00Z")
        origin_ids = {row["id"] for row in origin["events"]}
        self.assertIn("myanmar-earthquake-2025", origin_ids)
        self.assertNotIn("myanmar-relief-food-distribution-2025", origin_ids)
        relief = self.world.snapshot("2025-04-10T12:00:00Z")
        self.assertIn("myanmar-relief-food-distribution-2025", {row["id"] for row in relief["events"]})
        self.assertNotIn("myanmar-humanitarian-appeal-2025", {row["id"] for row in relief["events"]})
        final = self.world.snapshot()
        metrics = {row["id"]: row["attributes"]["measurements"] for row in final["entities"]
                   if row["id"] in ("ocha-myanmar-april12-situation-report", "wfp-myanmar-april3-distribution")}
        self.assertEqual({row["classification"] for row in metrics["ocha-myanmar-april12-situation-report"]},
                         {"appeal", "target"})
        distribution, = metrics["wfp-myanmar-april3-distribution"]
        self.assertEqual((distribution["value"], distribution["comparator"]), (24_000, ">"))

    def test_every_exercise_uses_real_model_contract(self):
        found = set()
        for row in self.world.snapshot()["events"]:
            if row["classification"] != "synthetic":
                self.assertFalse(row["attributes"].get("scenario_models"))
                continue
            model_id, = row["attributes"]["scenario_models"]
            result = simulate(model_id, row["attributes"]["scenario_inputs"])
            self.assertEqual(row["domain"], result["domain"])
            self.assertTrue(result["synthetic"])
            self.assertIn(result["recommendation"], {option["id"] for option in result["options"]})
            found.add(model_id)
        self.assertEqual(found, {row["id"] for row in simulation_catalog()})
