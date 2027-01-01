"""Financial audit regressions and independent joint-model checks."""

from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from itertools import product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from finance import Customer, Policy, Supplier, optimize, simulate_versioned
from stress import load_network, optimize_network, run_stress


FIXTURE = Path(__file__).resolve().parents[1].joinpath("fixtures") / "stress-network-synthetic.json"


def one_day_network():
    model = load_network(FIXTURE)
    model["carry_days"] = 0
    for scenario in model["scenarios"]:
        for lane in scenario["lanes"]:
            lane.update(days=1, recovery_bps=0, demand_steps=[{"day": 0, "demand_bps": 10_000}])
        for arrival in scenario["arrivals"]:
            arrival.update(day=0, fill_bps=10_000)
    return model


def reference_one_day(model):
    """Expand every small quote to unit lots and independently score central exposures."""
    quotes = sorted(model["quotes"], key=lambda quote: quote["id"])
    suppliers = {row["id"]: row for row in model["suppliers"]}
    best = None
    for release in product(*(range(quote["capacity_lots"] + 1) for quote in quotes)):
        filled = sum(release)
        if not model["minimum_lots"] <= filled <= model["capacity_lots"]:
            continue
        if any(q and (not quote["qualified"] or q % quote["release_lots"]) for quote, q in zip(quotes, release)):
            continue
        commitments = {supplier: sum(q for quote, q in zip(quotes, release) if quote["supplier_id"] == supplier)
                       for supplier in suppliers}
        if any(total > suppliers[supplier]["capacity_lots"] for supplier, total in commitments.items()):
            continue
        setup = sum(suppliers[supplier]["setup_cents"] for supplier, total in commitments.items() if total)
        reserved = setup + sum(q * (quote["acquisition_cents"] + quote["freight_cents"])
                               for quote, q in zip(quotes, release))
        if reserved > model["budget_cents"]:
            continue
        expected = Fraction(setup)
        for scenario in model["scenarios"]:
            received = {
                quote["id"]: q * receipt["fill_bps"] // 10_000
                for quote, q in zip(quotes, release) for receipt in scenario["arrivals"]
                if receipt["quote_id"] == quote["id"] and receipt["day"] == 0
            }
            losses = sum(received[quote["id"]] * (quote["premium_cents"] + quote["freight_cents"])
                         for quote in quotes)
            for lane in model["lanes"]:
                group, = lane["commitments"]
                outstanding = group["daily_lots"] - lane["stock_lots"] - sum(
                    received[quote["id"]] for quote in quotes if quote["lane_id"] == lane["id"])
                losses += max(0, outstanding) * group["contribution_cents"]
            expected += Fraction(scenario["weight_bps"], 10_000) * losses
        candidate = expected, filled, release
        if best is None or candidate < best:
            best = candidate
    return best


class RegressionTests(unittest.TestCase):
    def test_benchmark_capacities_and_duration(self):
        original = simulate_versioned()
        self.assertEqual((original["order"], original["baseline"], original["cost"], original["savings"]),
                         (800, 160_000, 97_000, 63_000))
        self.assertEqual(simulate_versioned(days=6)["order"], 0)
        restricted = simulate_versioned(capacity=400)
        self.assertEqual((restricted["order"], restricted["cost"], restricted["savings"]),
                         (400, 134_000, 26_000))

    def test_legacy_priority_type_stable_ties_and_early_infeasibility(self):
        vendor_a = Supplier("a", "A", 1000, 1, 0, True, "alternate", 100, 1, 0, 0)
        vendor_b = replace(vendor_a, id="b", name="B")
        legacy = Policy((vendor_a, vendor_b), (Customer("c", "C", 2, 100, 200),),
                        ((1, 10_000, True),), 0, 2, 1000, 0, 0)
        reversed_policy = replace(legacy, suppliers=legacy.suppliers[::-1])
        self.assertEqual(optimize(legacy), optimize(reversed_policy))
        self.assertEqual(optimize(legacy)["order"], 2)
        with self.assertRaisesRegex(ValueError, "boolean"):
            optimize(legacy, prioritize="false")
        with self.assertRaises(ValueError):
            optimize(legacy, allowed="a")
        impossible = optimize(replace(legacy, cap=1000), min_order=1001)
        self.assertEqual(impossible["status"], "infeasible")
        self.assertEqual(impossible["evaluated"], 0)

    def test_scoped_demand_duration_failures_and_reproducibility(self):
        demand = run_stress(demand_percent=20, draws=32)
        self.assertEqual(demand["trace"]["demand_lots_per_day"], 120)
        self.assertEqual((demand["projection"]["order"], demand["projection"]["savings"]), (800, 74_000))
        duration = run_stress(duration_delta=10, draws=32)
        self.assertEqual(duration["trace"]["adjusted_input"]["days"], 24)
        self.assertEqual((duration["projection"]["order"], duration["projection"]["savings"]), (800, 78_000))
        failed = run_stress(failed_suppliers=["harbor-alternate"], draws=32)
        self.assertIsNone(failed["projection"])
        self.assertEqual(failed["stress_plan"]["recommendation"]["order"], 775)
        self.assertTrue(all(row["supplier_id"] != "harbor-alternate"
                            for row in failed["stress_plan"]["recommendation"]["allocation"]))
        failure = run_stress(failed_suppliers=["harbor-alternate", "pacific-backup"], draws=32)
        self.assertEqual(failure["stress_plan"]["recommendation"]["order"], 0)
        constrained = run_stress(budget=0, minimum_lots=100, draws=32)
        self.assertIsNone(constrained["projection"])
        self.assertEqual(constrained["stress_plan"]["status"], "infeasible")
        self.assertEqual(run_stress(lead_risk=True, recovery_percent=50, draws=32),
                         run_stress(lead_risk=True, recovery_percent=50, draws=32))
        with self.assertRaisesRegex(ValueError, "Unknown failed supplier"):
            run_stress(failed_suppliers=["bogus"], draws=32)
        with self.assertRaises(ValueError):
            run_stress(model_version="atlas-inventory-2", cutoff="2024-04-03T00:00:00Z")


class NetworkTests(unittest.TestCase):
    def test_release_grid_against_independent_exhaustive_one_day_oracle(self):
        rng = Random(41011)
        for _ in range(60):
            model = one_day_network()
            model["capacity_lots"], model["minimum_lots"] = rng.randrange(9), rng.randrange(5)
            model["budget_cents"] = rng.randrange(2400)
            for quote in model["quotes"]:
                quote.update(capacity_lots=rng.randrange(5), release_lots=rng.randrange(1, 3),
                             qualified=rng.randrange(3) != 0)
            for scenario in model["scenarios"]:
                for receipt in scenario["arrivals"]:
                    receipt["fill_bps"] = rng.choice((0, 5000, 10_000))
            expected = reference_one_day(model)
            result = optimize_network(model)
            if expected is None:
                self.assertEqual(result["status"], "infeasible")
                continue
            self.assertEqual(result["status"], "proven_optimal")
            chosen = result["recommendation"]
            by_quote = {row["quote_id"]: row["lots"] for row in chosen["allocation"]}
            amount = chosen["objective_exact"]
            self.assertEqual((Fraction(int(amount["cent_numerator"]), amount["denominator"]), chosen["order"],
                              tuple(by_quote.get(q["id"], 0) for q in sorted(model["quotes"], key=lambda q: q["id"]))),
                             expected)

    def test_two_products_share_capacity_budget_and_setup(self):
        model = one_day_network()
        model.update(capacity_lots=7, budget_cents=865)
        model["suppliers"] = [model["suppliers"][0] | {"capacity_lots": 4}]
        model["quotes"] = [row for row in model["quotes"] if row["supplier_id"] == "north"]
        for scenario in model["scenarios"]:
            scenario["arrivals"] = [row for row in scenario["arrivals"] if row["quote_id"].startswith("north-")]
        result = optimize_network(model)
        selected = result["recommendation"]
        self.assertEqual(selected["order"], 3)
        self.assertEqual(selected["procurement_cash_upper_bound_usd"], 8.65)
        self.assertEqual(selected["allocation"][0]["lane_id"], "east-alpha")
        self.assertEqual(result["baseline"]["objective"], 21.0)
        self.assertEqual(selected["expected"]["incremental_purchasing_usd"], 1.6)
        self.assertEqual(selected["expected"]["revenue_exposure_usd"], 14.0)
        self.assertEqual(selected["objective"], 7.6)

    def test_correlated_delay_and_variable_demand_recovery(self):
        model = load_network(FIXTURE)
        expected = optimize_network(model)
        self.assertEqual(expected["status"], "proven_optimal")
        self.assertTrue(expected["recommendation"]["allocation"])
        self.assertNotEqual(*[row["objective_usd"] for row in expected["recommendation"]["outcomes"]])
        equivalent = deepcopy(model)
        for name in ("lanes", "suppliers", "quotes", "scenarios"):
            equivalent[name].reverse()
        self.assertEqual(expected, optimize_network(equivalent))
        # In the recovered scenario, east misses 11 and west misses 7 before any intervention.
        self.assertEqual(expected["baseline"]["outcomes"][0]["id"], "shared-delay")
        self.assertEqual(expected["baseline"]["outcomes"][0]["missed_lots"], 18)

    def test_invalid_network_and_search_bound(self):
        model = load_network(FIXTURE)
        for invalid in (
            {**model, "currency": "EUR"},
            {**model, "quantity_unit": "kg"},
            {**model, "budget_cents": True},
            {**model, "lanes": [*model["lanes"], model["lanes"][0] | {"id": "duplicate-facility-product"}]},
            {**model, "quotes": [*model["quotes"], model["quotes"][0] | {"id": "duplicate-scope"}]},
            {**model, "scenarios": [*model["scenarios"], model["scenarios"][0]]},
        ):
            with self.assertRaises(ValueError):
                optimize_network(invalid)
        model.update(capacity_lots=1000, budget_cents=100_000_000,
                     suppliers=[row | {"capacity_lots": 1000} for row in model["suppliers"]],
                     quotes=[row | {"capacity_lots": 1000} for row in model["quotes"]])
        bounded = optimize_network(model)
        self.assertEqual(bounded["status"], "search_limit")
        self.assertIsNone(bounded["recommendation"])
        self.assertEqual(bounded["evaluated"], 0)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            path.write_text('{"budget_cents": 9000, "budget_cents": 1}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                load_network(path)


if __name__ == "__main__":
    unittest.main()
