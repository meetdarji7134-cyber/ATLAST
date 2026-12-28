"""Regression and independent optimization checks for the financial model."""

from fractions import Fraction
from itertools import product
from random import Random
import unittest

from engine import simulate
from finance import (Customer, Policy, Supplier, generate_twin, model_record, model_versions,
                     optimize, reproduce_plan, run_lab, simulate_versioned)
from finance_ui import render_lab


class FinanceTests(unittest.TestCase):
    def test_versioned_assumptions_preserve_original_results(self):
        rng = Random(22)
        for _ in range(100):
            inputs = dict(days=rng.randrange(91), stock=rng.randrange(16_000), capacity=rng.randrange(2_000))
            self.assertEqual(simulate_versioned(**inputs), simulate(**inputs))
        reference = simulate_versioned()
        self.assertEqual((reference["order"], reference["baseline"], reference["cost"], reference["savings"]),
                         (800, 160_000, 97_000, 63_000))
        self.assertEqual(simulate_versioned(days=6)["order"], 0)

    def test_model_versions_are_time_scoped_and_saved_inputs_recompute(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            simulate_versioned(model_version="atlas-inventory-2", cutoff="2024-04-03T00:00:00Z")
        active = model_versions(cutoff="2024-04-18T23:58:12Z")
        self.assertEqual([row["version"] for row in active], ["atlas-inventory-1", "atlas-inventory-2"])
        inputs = {"days": 14, "stock": 600, "capacity": 800}
        captured = model_record()
        alternate = model_record("atlas-inventory-2")
        self.assertNotEqual(reproduce_plan(inputs, captured), reproduce_plan(inputs, alternate))
        self.assertEqual(reproduce_plan(inputs, captured), simulate())
        altered_copy = model_record()
        altered_copy["duration_distribution"][0]["weight_bps"] = 500
        self.assertEqual(model_record()["duration_distribution"][0]["weight_bps"], 2500)
        with self.assertRaisesRegex(ValueError, "weights"):
            reproduce_plan(inputs, altered_copy)
        captured["method"] = "unsupported-method"
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            reproduce_plan(inputs, captured)

    def test_budget_qualification_release_lots_and_lead_times(self):
        suppliers = (
            Supplier("late", "Late", 8, 2, 9, True, "primary", 200, 50, 0, 10),
            Supplier("eligible", "Eligible", 3, 2, 0, True, "alternate", 500, 5, 0, 0),
            Supplier("unqualified", "Unqualified", 10, 1, 0, False, "alternate", 0, 0, 0, 0),
        )
        customers = (Customer("client", "Client", 2, 150, 250),)
        policy = Policy(suppliers, customers, ((2, 10_000, True),), 0, 8, 1000, 1, 4)
        result = optimize(policy)
        self.assertEqual(result["order"], 2)
        self.assertEqual(result["allocation"], [
            {"supplier_id": "eligible", "supplier": "Eligible", "lots": 2, "lead_days": 0}])
        self.assertEqual(result["procurement_cash"], 10.0)
        self.assertEqual(result["scenarios"][0]["missed_lots"], 2)
        self.assertEqual(result["scenarios"][0]["revenue_exposure"], 5.0)
        self.assertEqual(result["objective"], 3.1)
        self.assertEqual(optimize(policy, min_order=5)["status"], "infeasible")
        self.assertEqual(optimize(policy, allowed={"late"})["order"], 0)
        with self.assertRaisesRegex(ValueError, "unknown supplier"):
            optimize(policy, allowed={"unregistered"})

    def test_monte_carlo_reports_same_seed_and_other_distribution(self):
        first = run_lab(seed=17, draws=64)
        repeated = run_lab(seed=17, draws=64)
        tail = run_lab(seed=17, draws=64, distribution="tail")
        self.assertEqual(first, repeated)
        self.assertNotEqual(first["monte_carlo"], tail["monte_carlo"])
        self.assertEqual(first["monte_carlo"]["seed"], 17)
        self.assertEqual(first["monte_carlo"]["draws"], 64)
        self.assertEqual(first["original"], simulate())
        self.assertEqual({item["id"] for item in first["strategies"]},
                         {"none", "expedite", "alternate", "partial", "priority", "combined"})
        self.assertTrue(first["sensitivity"]["rows"][0]["reverses"])
        self.assertEqual(run_lab(budget=0, min_order=100)["recommendation_status"], "infeasible")
        self.assertIsNone(run_lab(budget=0, min_order=100)["monte_carlo"])
        custom = [{"offset_days": 0, "weight_bps": 10_000}]
        self.assertEqual(run_lab(draws=32, custom_distribution=custom)["selected_distribution"], custom)
        with self.assertRaises(ValueError):
            run_lab(draws=0)

    def test_confirmed_supply_caps_sum_only_qualified_registered_quotes(self):
        result = run_lab(supplier_limits={"Pacific Backup": 100, "Inland Candidate": 4_000})
        self.assertEqual(result["supplier_capacity_source"], "reconciled records")
        self.assertTrue(all(item.get("order", 0) <= 100 for item in result["strategies"]))
        self.assertEqual(next(item["capacity"] for item in result["supplier_terms"]
                              if item["name"] == "Harbor Alternate"), 0)

    def test_seeded_organization_fixtures_have_resolvable_relationships(self):
        first = generate_twin()
        self.assertEqual(first, generate_twin())
        self.assertNotEqual(first["orders"], generate_twin(seed=1)["orders"])
        self.assertEqual(len(first["orders"]), 9)
        benchmark = generate_twin(profile="benchmark")
        self.assertEqual(len(benchmark["orders"]), 6_000)
        orders = benchmark["orders"]
        self.assertEqual(len({order["id"] for order in orders}), len(orders))
        self.assertTrue({order["product_id"] for order in orders} <=
                        {item["id"] for item in benchmark["products"]})

    def test_lab_renders_form_and_infeasibility(self):
        context = {"case": "taiwan-2024", "hours": 24, "site": "fab-a"}
        page = render_lab(run_lab(), context)
        self.assertIn('name="model"', page)
        self.assertIn('action="/lab"', page)
        self.assertIn("Intervention comparison", page)
        self.assertIn("Expected lost contribution", page)
        empty = render_lab(run_lab(budget=0, min_order=100), context)
        self.assertIn("No feasible intervention", empty)
        self.assertNotIn("Sample p95 cost", empty)


def reference_optimum(policy, minimum, priority):
    """Tiny independent daily-flow model with an exhaustive single-lot search."""
    customers = (sorted(policy.customers, key=lambda item: (-item.contribution, item.id))
                 if priority else policy.customers)
    demand = sum(group.daily_lots for group in customers)
    candidates = []
    for quantities in product(*(range(item.capacity + 1) for item in policy.suppliers)):
        if not minimum <= sum(quantities) <= policy.cap:
            continue
        if any(q and (not supplier.qualified or q % supplier.release_lots)
               for supplier, q in zip(policy.suppliers, quantities)):
            continue
        invoice = sum((supplier.acquisition + supplier.freight) * q + supplier.setup
                      for supplier, q in zip(policy.suppliers, quantities) if q)
        if invoice > policy.budget:
            continue
        incremental = sum((supplier.premium + supplier.freight) * q + supplier.setup
                          for supplier, q in zip(policy.suppliers, quantities) if q)
        expected = Fraction(incremental)
        for days, weight, _ in policy.durations:
            ordinary = policy.stock
            emergency = 0
            arrived = 0
            total_loss = Fraction(0)
            for day in range(days):
                delivery = sum(q for supplier, q in zip(policy.suppliers, quantities) if supplier.lead_days == day)
                arrived += delivery
                emergency += delivery
                available = ordinary + emergency
                served = min(available, demand)
                if priority:
                    remaining_to_serve = served
                    for group in customers:
                        given = min(remaining_to_serve, group.daily_lots)
                        remaining_to_serve -= given
                        total_loss += (group.daily_lots - given) * group.contribution
                else:
                    avg_margin = Fraction(sum(group.daily_lots * group.contribution for group in customers), demand)
                    total_loss += (demand - served) * avg_margin
                from_ordinary = min(ordinary, served)
                ordinary -= from_ordinary
                emergency -= served - from_ordinary
            carrying = (emergency + sum(quantities) - arrived) * policy.carry_cents_per_lot_day * policy.carry_days
            expected += Fraction(weight, 10_000) * (total_loss + carrying)
        candidates.append((expected, sum(quantities), quantities))
    return min(candidates, default=None)


class ExhaustiveFinanceTests(unittest.TestCase):
    def test_120_generated_constrained_allocations_match_independent_day_simulation(self):
        rng = Random(150)
        for trial in range(120):
            suppliers = tuple(
                Supplier(f"s{i}", f"Supplier {i}", rng.randrange(5), rng.randrange(1, 3), rng.randrange(4),
                         bool(rng.randrange(3)), "alternate", rng.randrange(8, 30), rng.randrange(8),
                         rng.randrange(5), rng.randrange(13))
                for i in range(3)
            )
            customers = (
                Customer("x", "Customer X", rng.randrange(1, 4), 34, 42),
                Customer("y", "Customer Y", rng.randrange(1, 4), 11, 30),
            )
            policy = Policy(suppliers, customers, ((1, 2500, False), (3, 5000, True), (5, 2500, False)),
                            rng.randrange(12), rng.randrange(9), rng.randrange(120),
                            rng.randrange(3), rng.randrange(7))
            minimum = rng.randrange(4)
            priority = bool(rng.randrange(2))
            expected = reference_optimum(policy, minimum, priority)
            with self.subTest(trial=trial, priority=priority, minimum=minimum):
                result = optimize(policy, min_order=minimum, prioritize=priority)
                if expected is None:
                    self.assertEqual(result["status"], "infeasible")
                    continue
                self.assertEqual(result["status"], "proven_optimal")
                value = result["objective_exact"]
                allocation = {release["supplier_id"]: release["lots"] for release in result["allocation"]}
                actual = (Fraction(int(value["cent_numerator"]), value["denominator"]), result["order"],
                          tuple(allocation.get(supplier.id, 0) for supplier in suppliers))
                self.assertEqual(actual, expected)
