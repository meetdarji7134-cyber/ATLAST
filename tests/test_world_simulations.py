"""Independent arithmetic, conservation and contract checks for the model library."""

from random import Random
import json
from pathlib import Path
import unittest

from world_simulations import evaluate_outcome, simulate, simulation_catalog


def chosen(result):
    return next(option for option in result["options"] if option["id"] == result["recommendation"])


class SimulationTests(unittest.TestCase):
    def test_catalog_defaults_and_deterministic_result(self):
        catalog = simulation_catalog()
        self.assertEqual(len(catalog), 6)
        self.assertEqual({row["domain"] for row in catalog}, {
            "natural-hazards", "maritime", "energy", "civilian-relief-logistics", "transportation", "manufacturing",
        })
        for plugin in catalog:
            expected_inputs = {parameter["name"]: parameter["default"] for parameter in plugin["inputs"]}
            first = simulate(plugin["id"])
            self.assertEqual(first, simulate(plugin["id"], expected_inputs))
            self.assertEqual(first["model_version"], plugin["model_version"])
            self.assertTrue(first["synthetic"])
            self.assertTrue(chosen(first)["feasible"])
            self.assertFalse(first["uncertainty"][0]["is_probability_estimate"])
        catalog[0]["inputs"][0]["default"] = -999
        self.assertGreater(simulation_catalog()[0]["inputs"][0]["default"], 0)

    def test_shelter_pool_and_budget_not_counted_twice(self):
        plan = chosen(simulate("shelter-allocation"))
        self.assertEqual(plan["id"], "combined")
        self.assertEqual(plan["metrics"]["sheltered_people"], 349)
        self.assertEqual(plan["metrics"]["unmet_people"], 11)
        self.assertEqual(plan["metrics"]["incremental_cost"], 14_990)
        limited = chosen(simulate("shelter-allocation", {"budget": 0}))["metrics"]
        self.assertEqual((limited["sheltered_people"], limited["unmet_people"]), (190, 170))

    def test_port_flow_conservation(self):
        result = simulate("port-congestion")
        self.assertEqual(result["recommendation"], "additional-shift")
        self.assertEqual(chosen(result)["metrics"]["ending_queue"], 18)
        self.assertEqual(chosen(result)["metrics"]["modeled_queue_ship_days"], 168)
        for option in result["options"]:
            metrics = option["metrics"]
            self.assertEqual(metrics["processed_vessels"] + metrics["ending_queue"] + metrics["diverted_vessels"],
                             32 + 12 * 7)

    def test_energy_storage_conservation_and_direct_supply_separation(self):
        result = simulate("energy-storage-coverage", {
            "hours": 3, "demand": 10, "grid_supply": 4, "initial_charge": 12,
            "recharge_power": 3, "lease_power": 0, "budget": 0,
        })
        measures = chosen(result)["metrics"]
        self.assertEqual((measures["covered_kwh"], measures["discharged_kwh"],
                          measures["remaining_storage_kwh"], measures["unserved_kwh"]), (30, 18, 0, 0))
        result = simulate("energy-storage-coverage", {
            "hours": 2, "demand": 5, "grid_supply": 0, "initial_charge": 3,
            "recharge_power": 0, "lease_power": 5, "budget": 0,
        })
        self.assertFalse(result["options"][1]["feasible"])
        self.assertEqual(chosen(result)["metrics"]["unserved_kwh"], 7)

    def test_relief_and_transport_bounded_service(self):
        cargo = chosen(simulate("civilian-relief-cargo"))["metrics"]
        self.assertEqual((cargo["contracted_trips"], cargo["delivered_tonnes"],
                          cargo["unmet_tonnes"], cargo["incremental_cost"]), (4, 104, 16, 1600))
        transit = chosen(simulate("transport-disruption"))["metrics"]
        self.assertEqual((transit["served_passengers"], transit["delayed_passengers"],
                          transit["incremental_cost"]), (802, 18, 4192))

    def test_inventory_reference_keeps_original_contract(self):
        original = simulate("manufacturing-inventory")
        self.assertEqual(original["status"], "proven_optimal")
        self.assertEqual(chosen(original)["metrics"],
                         {"ordered_lots": 800, "expected_cost": 97_000, "modeled_savings": 63_000})
        self.assertEqual(chosen(simulate("manufacturing-inventory", {"days": 6}))["metrics"]["ordered_lots"], 0)
        half = chosen(simulate("manufacturing-inventory", {"capacity": 400}))["metrics"]
        self.assertEqual((half["ordered_lots"], half["modeled_savings"]), (400, 26_000))

    def test_unknown_input_units_and_nonfinite_observations_are_rejected(self):
        for invalid in ({"people": False}, {"people": -1}, {"people": 100001}, {"people": "360"}, {"widget": 4}):
            with self.assertRaises(ValueError):
                simulate("shelter-allocation", invalid)
        with self.assertRaises(ValueError):
            simulate("../shelters", {})
        for invalid in (False, float("nan"), float("inf"), 10**1000, {"value": 12, "unit": "cents"}):
            with self.assertRaises(ValueError):
                evaluate_outcome("civilian-relief-cargo", "local", {"delivered_tonnes": invalid})

    def test_outcome_comparison_recomputes_projection_and_labels_unverified(self):
        comparison = evaluate_outcome("civilian-relief-cargo", "local", {
            "delivered_tonnes": {"value": 56, "unit": "metric tonnes"},
        })
        self.assertEqual(comparison["comparisons"][0], {
            "metric": "delivered_tonnes", "unit": "metric tonnes",
            "projected": 72, "user_observation": 56, "difference": -16,
        })
        self.assertEqual(comparison["observation_classification"], "unverified-user-provided")
        with self.assertRaises(ValueError):
            evaluate_outcome("civilian-relief-cargo", "imaginary", {"delivered_tonnes": 56})
        with self.assertRaisesRegex(ValueError, "budget"):
            evaluate_outcome("civilian-relief-cargo", "contract", {"delivered_tonnes": 56}, inputs={"budget": 0})

    def test_registry_exercises_match_registered_domains_and_validate(self):
        registry = Path(__file__).resolve().parents[1].joinpath("fixtures") / "world_registry.json"
        scenarios = [row for row in json.loads(registry.read_text(encoding="utf-8"))["entities"]
                     if row["kind"] == "scenario" and "model_id" in row["attributes"]]
        self.assertEqual({row["attributes"]["model_id"] for row in scenarios},
                         {model["id"] for model in simulation_catalog()})
        for row in scenarios:
            attributes = row["attributes"]
            result = simulate(attributes["model_id"], attributes["inputs"])
            self.assertEqual(result["domain"], row["domain"])
            self.assertEqual(row["classification"], "synthetic")

    def test_conservation_for_unseen_port_and_shelter_inputs(self):
        rng = Random(2041)
        for _ in range(60):
            backlog, arrivals, capacity, horizon = (rng.randrange(40), rng.randrange(20),
                                                      rng.randrange(25), rng.randrange(1, 16))
            plan = simulate("port-congestion", {"initial_queue": backlog, "arrivals_per_day": arrivals,
                                               "base_capacity": capacity, "days": horizon})
            for option in plan["options"]:
                metric = option["metrics"]
                self.assertEqual(metric["processed_vessels"] + metric["ending_queue"] +
                                 metric["diverted_vessels"], backlog + arrivals * horizon)
            people, reserves, budget = rng.randrange(1600), rng.randrange(750), rng.randrange(100_000)
            plan = simulate("shelter-allocation", {"people": people, "reserve_beds": reserves, "budget": budget})
            for option in plan["options"]:
                metric = option["metrics"]
                self.assertEqual(metric["sheltered_people"] + metric["unmet_people"], people)
                self.assertEqual(option["feasible"], metric["incremental_cost"] <= budget)


if __name__ == "__main__":
    unittest.main()
