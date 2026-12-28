"""Optional CP-SAT comparison on the explicitly delimited one-day overlap."""

from argparse import ArgumentParser
from fractions import Fraction
import json
from pathlib import Path
import platform
from random import Random
from resource import RUSAGE_SELF, getrusage
from statistics import median
from time import perf_counter

from stress import FORMAT, load_network, optimize_network


def comparison_fixture(seed, large=False):
    """Generate a one-day fixture with coincident port failures and shared cash."""
    rng = Random(seed)
    lane_count, vendor_count = (4, 3) if large else (2, 2)
    cap = 1000 if large else rng.randrange(10)
    lanes = [
        {"id": f"lane-{index}", "facility_id": f"fab-{index}", "product_id": f"chip-{index}",
         "stock_lots": rng.randrange(3),
         "commitments": [{"id": f"commit-{index}", "daily_lots": 280 if large else rng.randrange(1, 6),
                          "contribution_cents": 250 + index * 50, "revenue_cents": 1000}]}
        for index in range(lane_count)
    ]
    suppliers = [{"id": f"vendor-{index}", "capacity_lots": 350 if large else rng.randrange(1, 7),
                  "setup_cents": 75 + 10 * index} for index in range(vendor_count)]
    quotes = [
        {"id": f'{vendor["id"]}-{lane["id"]}', "supplier_id": vendor["id"], "lane_id": lane["id"],
         "qualified": large or bool(rng.randrange(3)), "capacity_lots": 290 if large else rng.randrange(1, 6),
         "release_lots": 1 if large else rng.randrange(1, 3),
         "acquisition_cents": 120 + rng.randrange(20), "premium_cents": 20 + rng.randrange(8),
         "freight_cents": rng.randrange(5)}
        for vendor in suppliers for lane in lanes
    ]
    scenarios = [
        {"id": identifier, "weight_bps": weight,
         "lanes": [{"lane_id": lane["id"], "days": 1, "recovery_day": 0, "recovery_bps": 0,
                    "demand_steps": [{"day": 0, "demand_bps": 10_000}]} for lane in lanes],
         "arrivals": [{"quote_id": quote["id"], "day": 0, "fill_bps": 0 if delayed and
                       quote["supplier_id"] == "vendor-0" else 10_000} for quote in quotes]}
        for identifier, weight, delayed in (("clear", 6500, False), ("vendor-loss", 3500, True))
    ]
    return {"format": FORMAT, "currency": "USD", "quantity_unit": "lot",
            "budget_cents": 125_000 if large else rng.randrange(300, 1000),
            "capacity_lots": cap, "minimum_lots": 0 if large else rng.randrange(4),
            "carry_cents_per_lot_day": 0, "carry_days": 0, "lanes": lanes, "suppliers": suppliers,
            "quotes": quotes, "scenarios": scenarios}


def solve_cpsat(document, cp_model):
    """Build a separate integer formulation for the evaluator's one-day data."""
    model = cp_model.CpModel()
    quotes = {row["id"]: row for row in document["quotes"]}
    quantities = {
        quote_id: model.new_int_var(0, q["capacity_lots"] // q["release_lots"] if q["qualified"] else 0, quote_id)
        * q["release_lots"] for quote_id, q in quotes.items()
    }
    setup_cost = 0
    for supplier in document["suppliers"]:
        supplier_id = supplier["id"]
        group = sum(quantities[key] for key in quotes if quotes[key]["supplier_id"] == supplier_id)
        used = model.new_bool_var(supplier_id)
        model.add(group <= supplier["capacity_lots"] * used)
        model.add(group >= used)
        setup_cost += used * supplier["setup_cents"]
    total = sum(quantities.values())
    model.add(total <= document["capacity_lots"])
    model.add(total >= document["minimum_lots"])
    model.add(setup_cost + sum(quantities[key] * (row["acquisition_cents"] + row["freight_cents"])
                               for key, row in quotes.items()) <= document["budget_cents"])

    cost = setup_cost * 10_000
    for scenario in document["scenarios"]:
        available = {row["quote_id"] for row in scenario["arrivals"] if row["fill_bps"] == 10_000}
        missed_contribution = 0
        for lane in document["lanes"]:
            group, = lane["commitments"]
            shipment = sum(quantities[key] for key in available if quotes[key]["lane_id"] == lane["id"])
            missed = model.new_int_var(0, group["daily_lots"], f'{scenario["id"]}-{lane["id"]}')
            model.add_max_equality(missed, [0, group["daily_lots"] - lane["stock_lots"] - shipment])
            missed_contribution += missed * group["contribution_cents"]
        purchasing = sum(quantities[key] * (quotes[key]["premium_cents"] + quotes[key]["freight_cents"])
                         for key in available)
        cost += scenario["weight_bps"] * (missed_contribution + purchasing)
    model.minimize(cost * (document["capacity_lots"] + 1) + total)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 5.0
    status = solver.solve(model)
    result = {"status": solver.status_name(status).lower()}
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result.update(order=solver.value(total), cent_numerator=solver.value(cost), denominator=10_000)
    return result


def measure(samples):
    started = perf_counter()
    import ortools
    from ortools.sat.python import cp_model

    import_ms = (perf_counter() - started) * 1000
    builtin_times, cp_times = [], []
    feasible = infeasible = 0
    for seed in range(samples):
        fixture = comparison_fixture(seed)
        stamp = perf_counter()
        direct = optimize_network(fixture)
        builtin_times.append((perf_counter() - stamp) * 1000)
        stamp = perf_counter()
        result = solve_cpsat(fixture, cp_model)
        cp_times.append((perf_counter() - stamp) * 1000)
        if direct["status"] == "infeasible":
            if result["status"] != "infeasible":
                raise RuntimeError(f"Infeasibility mismatch for seed {seed}.")
            infeasible += 1
            continue
        point = direct["recommendation"]
        value = point["objective_exact"]
        if (result["status"] != "optimal" or result["order"] != point["order"] or
                Fraction(result["cent_numerator"], result["denominator"]) !=
                Fraction(int(value["cent_numerator"]), value["denominator"])):
            raise RuntimeError(f"Objective or minimum-order tie-break mismatch for seed {seed}.")
        feasible += 1
    large = comparison_fixture(19, large=True)
    builtin = optimize_network(large)
    stamp = perf_counter()
    cp_large = solve_cpsat(large, cp_model)
    cp_large["solve_plus_build_ms"] = round((perf_counter() - stamp) * 1000, 3)
    rss_divisor = 1024**2 if platform.system() == "Darwin" else 1024
    return {"ortools": ortools.__version__, "python": platform.python_version(),
            "platform": platform.platform(), "scope": "synthetic one-day common subset, fixed demand and no carry",
            "samples": samples, "matched_feasible_optima": feasible, "matched_infeasible": infeasible,
            "builtin_p50_ms": round(median(builtin_times), 3), "cp_sat_p50_ms": round(median(cp_times), 3),
            "cp_sat_import_ms": round(import_ms, 3), "peak_process_rss_mib": round(
                getrusage(RUSAGE_SELF).ru_maxrss / rss_divisor, 2),
            "large": {"lanes": len(large["lanes"]), "quotes": len(large["quotes"]),
                      "builtin_status": builtin["status"], "grid_size": builtin["grid_size"], "cp_sat": cp_large}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100, choices=range(1, 1001), metavar="1..1000")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        data = json.dumps(measure(args.samples), indent=2)
    except ImportError:
        parser.error("Install the optional OR-Tools experiment lock in a separate virtual environment.")
    if args.output:
        args.output.write_text(data + "\n", encoding="utf-8")
    print(data)


if __name__ == "__main__":
    main()
