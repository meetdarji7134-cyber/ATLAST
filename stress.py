"""Deterministic counterfactuals and bounded joint inventory stress planning."""

import argparse
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import product
import json
from math import prod
from pathlib import Path
from random import Random
import re

from finance import DEFAULT_MODEL_VERSION, _customer_groups, _supply_options, model_record, reproduce_plan


FORMAT = "atlas.finance.network.v1"
BPS = 10_000
MAX_GRID = 120_000
MAX_WORK = 3_000_000
MAX_IMPACTS = 100_000
MAX_CENTS = 100_000_000
MONEY_FIELDS = ("contribution", "revenue_exposure", "incremental_purchasing", "carrying", "receipt_cash")


@dataclass(frozen=True)
class Commitment:
    id: str
    daily_lots: int
    contribution: int
    revenue: int


@dataclass(frozen=True)
class Lane:
    id: str
    facility_id: str
    product_id: str
    stock: int
    commitments: tuple


@dataclass(frozen=True)
class Quote:
    id: str
    supplier_id: str
    lane_id: str
    qualified: bool
    cap: int
    release: int
    unit_cash: int
    premium: int
    freight: int


@dataclass(frozen=True, slots=True)
class Impact:
    missed: int = 0
    contribution: int = 0
    revenue_exposure: int = 0
    incremental_purchasing: int = 0
    carrying: int = 0
    receipt_cash: int = 0

    @property
    def cost(self):
        return self.contribution + self.incremental_purchasing + self.carrying


def _integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low:,} through {high:,}.")
    return value


def _keys(row, fields, name):
    if not isinstance(row, dict) or set(row) != set(fields.split()):
        raise ValueError(f"{name} must contain exactly: {fields}.")
    return row


def _id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", value):
        raise ValueError("A stable ID must use 1–64 lowercase letters, digits or hyphens.")
    return value


def _indexed(rows, fields, name, maximum, minimum=1, identifier="id"):
    if not isinstance(rows, list) or not minimum <= len(rows) <= maximum:
        raise ValueError(f"Provide {minimum}–{maximum} {name} records.")
    items = {}
    for row in rows:
        _keys(row, fields, name)
        row_id = _id(row[identifier])
        if row_id in items:
            raise ValueError(f"Duplicate {name} ID: {row_id}.")
        items[row_id] = row
    return dict(sorted(items.items()))


def _lanes(rows):
    lanes = {}
    scope_ids, commitment_ids = set(), set()
    for row_id, row in _indexed(rows, "id facility_id product_id stock_lots commitments", "lane", 6).items():
        facility, item = _id(row["facility_id"]), _id(row["product_id"])
        if (facility, item) in scope_ids:
            raise ValueError("Duplicate facility and product lane would count the exposure twice.")
        scope_ids.add((facility, item))
        commitments = []
        groups = _indexed(row["commitments"], "id daily_lots contribution_cents revenue_cents", "commitment", 8)
        for group_id, group in groups.items():
            if group_id in commitment_ids:
                raise ValueError("Each demand commitment may appear in just one lane.")
            commitment_ids.add(group_id)
            contribution = _integer(group["contribution_cents"], "Contribution per lot in cents", 0, MAX_CENTS)
            commitments.append(Commitment(
                group_id, _integer(group["daily_lots"], "Daily demand in lots", 1, 10_000), contribution,
                _integer(group["revenue_cents"], "Revenue per lot in cents", contribution, MAX_CENTS)))
        commitments.sort(key=lambda group: (-group.contribution, group.id))
        lanes[row_id] = Lane(row_id, facility, item, _integer(row["stock_lots"], "Starting stock", 0, 100_000),
                             tuple(commitments))
    return lanes


def _quotes(rows, lanes, suppliers):
    rows = _indexed(rows, "id supplier_id lane_id qualified capacity_lots release_lots "
                    "acquisition_cents premium_cents freight_cents", "quote", 12)
    pairs, quotes = set(), []
    for row_id, row in rows.items():
        supplier, lane = _id(row["supplier_id"]), _id(row["lane_id"])
        if supplier not in suppliers or lane not in lanes or (supplier, lane) in pairs:
            raise ValueError("Each quote must identify one known, distinct supplier and lane pair.")
        pairs.add((supplier, lane))
        if type(row["qualified"]) is not bool:
            raise ValueError("Quote qualification must be a boolean.")
        price = _integer(row["acquisition_cents"], "Acquisition price in cents", 0, MAX_CENTS)
        quotes.append(Quote(
            row_id, supplier, lane, row["qualified"],
            _integer(row["capacity_lots"], "Quote capacity in lots", 0, 100_000),
            _integer(row["release_lots"], "Quote release multiple in lots", 1, 100_000), price,
            _integer(row["premium_cents"], "Incremental premium in cents", 0, price),
            _integer(row["freight_cents"], "Unit freight in cents", 0, MAX_CENTS)))
    return quotes


def _daily(row, lane):
    days = _integer(row["days"], "Lane disruption days", 0, 180)
    recovery_day = _integer(row["recovery_day"], "Day recovery begins", 0, 180)
    recovery = _integer(row["recovery_bps"], "Recovery share in basis points", 0, BPS)
    steps = row["demand_steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 16:
        raise ValueError("Each lane outcome needs a bounded demand schedule beginning on day zero.")
    demand = {}
    for step in steps:
        _keys(step, "day demand_bps", "Demand step")
        day = _integer(step["day"], "Demand step day", 0, max(0, days - 1))
        if day in demand:
            raise ValueError("Duplicate demand step day.")
        demand[day] = _integer(step["demand_bps"], "Demand multiplier in basis points", 0, 30_000)
    if 0 not in demand:
        raise ValueError("Demand schedule must begin on day zero.")
    trajectory = []
    factor = demand[0]
    for day in range(days):
        factor = demand.get(day, factor)
        customers = tuple((group.daily_lots * factor + BPS // 2) // BPS for group in lane.commitments)
        trajectory.append((customers, sum(customers) * recovery // BPS if day >= recovery_day else 0))
    return tuple(trajectory)


def _scenario_data(rows, lanes, quotes):
    scenarios = []
    for row_id, row in _indexed(rows, "id weight_bps lanes arrivals", "scenario", 12).items():
        weight = _integer(row["weight_bps"], "Scenario weight in basis points", 1, BPS)
        states = _indexed(row["lanes"], "lane_id days recovery_day recovery_bps demand_steps",
                          "lane outcome", 6, identifier="lane_id")
        arrivals = _indexed(row["arrivals"], "quote_id day fill_bps", "arrival", 12, identifier="quote_id")
        if set(states) != set(lanes) or set(arrivals) != {quote.id for quote in quotes}:
            raise ValueError("Each scenario must cover every lane and quote exactly once.")
        timeline = {lane_id: _daily(state, lanes[lane_id]) for lane_id, state in states.items()}
        receipt = {quote_id: (_integer(schedule["day"], "Delivery day", 0, 180),
                              _integer(schedule["fill_bps"], "Fulfilled share in basis points", 0, BPS))
                   for quote_id, schedule in arrivals.items()}
        scenarios.append((row_id, weight, timeline, receipt))
    if sum(row[1] for row in scenarios) != BPS:
        raise ValueError("Joint scenario weights must sum to 10,000 basis points.")
    return scenarios


def _impact(lane, quotes, releases, daily, schedules, carry):
    timely = defaultdict(int)
    late = receipt_cash = incremental = 0
    for quote, release in zip(quotes, releases):
        day, fraction = schedules[quote.id]
        delivered = release * fraction // BPS
        if day < len(daily):
            timely[day] += delivered
        else:
            late += delivered
        receipt_cash += delivered * (quote.unit_cash + quote.freight)
        incremental += delivered * (quote.premium + quote.freight)
    stock, emergency = lane.stock, 0
    missed = contribution = revenue = 0
    for day, (group_lots, restored) in enumerate(daily):
        emergency += timely.get(day, 0)
        demand = sum(group_lots)
        ordinary_used = min(stock, demand - restored)
        emergency_used = min(emergency, demand - restored - ordinary_used)
        stock -= ordinary_used
        emergency -= emergency_used
        served = restored + ordinary_used + emergency_used
        for need, group in zip(group_lots, lane.commitments):
            filled = min(need, served)
            served -= filled
            lost = need - filled
            missed += lost
            contribution += lost * group.contribution
            revenue += lost * group.revenue
    return Impact(missed, contribution, revenue, incremental, (late + emergency) * carry, receipt_cash)


def _usd(cents, scale=1):
    return float(Fraction(cents, scale * 100))


def _outcome_fields(impact):
    return {field + "_usd": _usd(getattr(impact, field)) for field in MONEY_FIELDS}


def optimize_network(document):
    """Optimize an upfront commitment on the bounded, stated release grid."""
    _keys(document, "format currency quantity_unit budget_cents capacity_lots minimum_lots carry_cents_per_lot_day "
          "carry_days lanes suppliers quotes scenarios", "Network")
    if document["format"] != FORMAT or document["currency"] != "USD" or document["quantity_unit"] != "lot":
        raise ValueError("This network model requires atlas.finance.network.v1, USD cents and lots.")
    budget = _integer(document["budget_cents"], "Shared cash budget in cents", 0, 100_000_000_000)
    limit = _integer(document["capacity_lots"], "Total release capacity in lots", 0, 100_000)
    minimum = _integer(document["minimum_lots"], "Minimum total release in lots", 0, 100_000)
    carry = (_integer(document["carry_cents_per_lot_day"], "Carrying rate in cents per lot-day", 0, 100_000) *
             _integer(document["carry_days"], "Carrying horizon days", 0, 365))
    lanes = _lanes(document["lanes"])
    suppliers = {row_id: (
        _integer(row["capacity_lots"], "Shared supplier capacity in lots", 0, 100_000),
        _integer(row["setup_cents"], "Nonrefundable supplier setup in cents", 0, MAX_CENTS))
        for row_id, row in _indexed(document["suppliers"], "id capacity_lots setup_cents", "supplier", 5).items()}
    quotes = _quotes(document["quotes"], lanes, suppliers)
    scenarios = _scenario_data(document["scenarios"], lanes, quotes)
    local_indices = {lane_id: tuple(index for index, quote in enumerate(quotes) if quote.lane_id == lane_id)
                     for lane_id in lanes}
    vendor_indices = {supplier: tuple(index for index, quote in enumerate(quotes) if quote.supplier_id == supplier)
                      for supplier in suppliers}
    ranges = []
    for quote in quotes:
        vendor_cap, setup = suppliers[quote.supplier_id]
        cap = min(limit, vendor_cap, quote.cap) if quote.qualified and setup <= budget else 0
        unit_cash = quote.unit_cash + quote.freight
        if unit_cash:
            cap = min(cap, (budget - setup) // unit_cash) if cap else 0
        ranges.append(range(0, cap + 1, quote.release))

    @lru_cache(maxsize=None)
    def evaluate_lane(lane_id, releases):
        lane_quotes = [quotes[index] for index in local_indices[lane_id]]
        return tuple(_impact(lanes[lane_id], lane_quotes, releases, daily[lane_id], receipt, carry)
                     for _, _, daily, receipt in scenarios)

    def impacts(quantities, setup):
        by_lane = [evaluate_lane(lane, tuple(quantities[index] for index in indices))
                   for lane, indices in local_indices.items()]
        result = []
        for row in zip(*by_lane):
            result.append(Impact(
                sum(item.missed for item in row), sum(item.contribution for item in row),
                sum(item.revenue_exposure for item in row), setup + sum(item.incremental_purchasing for item in row),
                sum(item.carrying for item in row), setup + sum(item.receipt_cash for item in row)))
        return result

    weights = [weight for _, weight, _, _ in scenarios]

    def expected(rows, field):
        return sum(weight * getattr(impact, field) for weight, impact in zip(weights, rows))

    def summarize(quantities, cash, rows):
        return {
            "order": sum(quantities),
            "allocation": [{"quote_id": quote.id, "supplier_id": quote.supplier_id,
                            "lane_id": quote.lane_id, "lots": quantity}
                           for quote, quantity in zip(quotes, quantities) if quantity],
            "objective": _usd(expected(rows, "cost"), BPS),
            "objective_exact": {"cent_numerator": str(expected(rows, "cost")), "denominator": BPS},
            "procurement_cash_upper_bound_usd": _usd(cash),
            "expected_missed_lots": expected(rows, "missed") / BPS,
            "expected": {field + "_usd": _usd(expected(rows, field), BPS) for field in MONEY_FIELDS},
            "outcomes": [
                {"id": identifier, "weight_bps": weight, "missed_lots": impact.missed,
                 "objective_usd": _usd(impact.cost), **_outcome_fields(impact)}
                for (identifier, weight, _, _), impact in zip(scenarios, rows)
            ],
        }

    no_order = (0,) * len(quotes)
    baseline_rows = impacts(no_order, 0)
    baseline = summarize(no_order, 0, baseline_rows)
    grid_size = prod(map(len, ranges))
    lane_grids = {lane: prod(len(ranges[index]) for index in indices)
                  for lane, indices in local_indices.items()}
    model_work = grid_size * len(scenarios) * len(lanes) + sum(
        count * len(lanes[lane].commitments) * sum(max(1, len(daily[lane])) for _, _, daily, _ in scenarios)
        for lane, count in lane_grids.items())
    result = {"model": FORMAT, "currency": "USD", "synthetic": True, "baseline": baseline,
              "grid_size": grid_size, "evaluated": 0, "feasible": 0, "recommendation": None}
    available = sum(min(suppliers[supplier][0], sum(ranges[index][-1] for index in indices))
                    for supplier, indices in vendor_indices.items())
    if minimum > min(limit, available):
        return {**result, "status": "infeasible", "reason": "Minimum order exceeds eligible capacity or order cap."}
    if grid_size > MAX_GRID or model_work > MAX_WORK or sum(lane_grids.values()) * len(scenarios) > MAX_IMPACTS:
        return {**result, "status": "search_limit",
                "reason": "Exact grid exceeds the declared work bound. Use larger release increments or fewer quotes."}
    best_key = best = None
    evaluated = feasible = 0
    for quantities in product(*ranges):
        evaluated += 1
        total = sum(quantities)
        if not minimum <= total <= limit:
            continue
        use = {supplier: sum(quantities[index] for index in indices)
               for supplier, indices in vendor_indices.items()}
        if any(quantity > suppliers[supplier][0] for supplier, quantity in use.items()):
            continue
        setup = sum(suppliers[supplier][1] for supplier, quantity in use.items() if quantity)
        cash = setup + sum(q * (quote.unit_cash + quote.freight) for quote, q in zip(quotes, quantities))
        if cash > budget:
            continue
        feasible += 1
        rows = impacts(quantities, setup)
        key = expected(rows, "cost"), total, quantities
        if best_key is None or key < best_key:
            best_key = key
            best = quantities, cash, rows
    result.update(evaluated=evaluated, feasible=feasible)
    if best is None:
        return {**result, "status": "infeasible", "reason": "No permitted release meets the required commitment."}
    recommendation = summarize(*best)
    recommendation["savings_usd"] = _usd(expected(baseline_rows, "cost") - best_key[0], BPS)
    recommendation["reversals"] = [
        {"scenario": base["id"], "savings_vs_no_order_usd": round(base["objective_usd"] - option["objective_usd"], 2)}
        for base, option in zip(baseline["outcomes"], recommendation["outcomes"])
        if option["objective_usd"] > base["objective_usd"]
    ]
    return {**result, "status": "proven_optimal", "recommendation": recommendation}


def _scenario_draws(stress_plan, seed, draws):
    plan = stress_plan["recommendation"]
    if plan is None:
        return None
    rng = Random(seed)
    baseline = stress_plan["baseline"]["outcomes"]
    observations = plan["outcomes"]
    bounds = []
    ceiling = 0
    for outcome, no_action in zip(observations, baseline):
        ceiling += outcome["weight_bps"]
        bounds.append((ceiling, outcome["objective_usd"], outcome["objective_usd"] < no_action["objective_usd"]))
    sampled = []
    wins = 0
    for _ in range(draws):
        pick = rng.randrange(BPS)
        for ceiling, cost, win in bounds:
            if pick < ceiling:
                sampled.append(cost)
                wins += win
                break
    sampled.sort()
    return {"seed": seed, "draws": draws, "mean_usd": round(sum(sampled) / draws, 2),
            "p50_usd": sampled[(draws * 50 + 99) // 100 - 1],
            "p95_usd": sampled[(draws * 95 + 99) // 100 - 1],
            "share_better_than_no_order": wins / draws}


def run_stress(days=14, stock=600, capacity=800, *, model_version=DEFAULT_MODEL_VERSION, cutoff=None,
               demand_percent=0, duration_delta=0, failed_suppliers=(), recovery_percent=0,
               recovery_day=7, lead_risk=False, budget=500_000, supplier_limits=None,
               minimum_lots=0, seed=2403, draws=512):
    """Dispatch transparent analyst counterfactuals without changing model state."""
    inputs = {"days": days, "stock": stock, "capacity": capacity}
    record = model_record(model_version, cutoff=cutoff)
    reference = reproduce_plan(inputs, record)
    _integer(demand_percent, "Demand percentage change", -99, 200)
    _integer(duration_delta, "Additional disruption days", -90, 90)
    _integer(recovery_percent, "Daily demand restored after recovery day (%)", 0, 100)
    _integer(budget, "Budget in whole USD", 0, 100_000_000)
    _integer(minimum_lots, "Minimum total release in lots", 0, 100_000)
    _integer(seed, "Random seed", 0, 2**32 - 1)
    _integer(draws, "Monte Carlo draws", 32, 8_192)
    if type(lead_risk) is not bool:
        raise ValueError("Lead-time risk must be a boolean.")
    _integer(recovery_day, "Recovery starts on day", 0, 177 if lead_risk else 180)
    if not isinstance(failed_suppliers, Iterable) or isinstance(failed_suppliers, (str, bytes, dict)):
        raise ValueError("Use a collection of supplier IDs for supplier failure.")
    failures = {_id(identifier) for identifier in failed_suppliers}
    suppliers = _supply_options(record, supplier_limits)
    if failures - {supplier.id for supplier in suppliers}:
        raise ValueError("Unknown failed supplier. Use a registered supplier ID.")
    adjusted = {**inputs, "days": _integer(days + duration_delta, "Adjusted disruption duration", 0, 90)}
    demand = (record["demand_lots_per_day"] * (100 + demand_percent) + 50) // 100
    revised = {**record, "demand_lots_per_day": _integer(demand, "Adjusted daily demand", 1, 10_000)}
    projection = None
    if not (failures or lead_risk or recovery_percent or minimum_lots or
            budget != 500_000 or supplier_limits is not None):
        projection = reproduce_plan(adjusted, revised)

    lane_id = "fab-a-chip-x"
    lane = {
        "id": lane_id, "facility_id": "fab-a", "product_id": "chip-x", "stock_lots": stock,
        "commitments": [
            {"id": group.id, "daily_lots": group.daily_lots,
             "contribution_cents": group.contribution, "revenue_cents": group.revenue}
            for group in _customer_groups(revised)
        ],
    }
    vendor_constraints = [{"id": supplier.id, "capacity_lots": supplier.capacity,
                           "setup_cents": supplier.setup} for supplier in suppliers]
    quotes = [
        {"id": supplier.id, "supplier_id": supplier.id, "lane_id": lane_id,
         "qualified": supplier.qualified and supplier.id not in failures,
         "capacity_lots": supplier.capacity, "release_lots": supplier.release_lots,
         "acquisition_cents": supplier.acquisition, "premium_cents": supplier.premium,
         "freight_cents": supplier.freight}
        for supplier in suppliers
    ]
    uncertainty = []
    for index, outcome in enumerate(record["duration_distribution"]):
        disruption = max(0, adjusted["days"] + outcome["offset_days"])
        slow_weight = outcome["weight_bps"] // 5 if lead_risk else 0
        for delay, weight in ((0, outcome["weight_bps"] - slow_weight), (3, slow_weight)):
            if weight == 0:
                continue
            uncertainty.append({
                "id": f"duration-{index}-delay-{delay}", "weight_bps": weight,
                "lanes": [{"lane_id": lane_id, "days": disruption, "recovery_day": recovery_day + delay,
                           "recovery_bps": recovery_percent * 100,
                           "demand_steps": [{"day": 0, "demand_bps": BPS}]}],
                "arrivals": [{"quote_id": supplier.id, "day": supplier.lead_days + delay, "fill_bps": BPS}
                             for supplier in suppliers],
            })
    document = {"format": FORMAT, "currency": "USD", "quantity_unit": "lot", "budget_cents": budget * 100,
                "capacity_lots": capacity, "minimum_lots": minimum_lots,
                "carry_cents_per_lot_day": 165, "carry_days": 14,
                "lanes": [lane], "suppliers": vendor_constraints, "quotes": quotes, "scenarios": uncertainty}
    stress_plan = optimize_network(document)
    reversals = None
    if projection is not None:
        threshold = next((duration for duration in range(91)
                          if reproduce_plan(dict(adjusted, days=duration), revised)["order"]), None)
        reversals = {"recommendation_changes_between_order_and_hold":
                     bool(projection["order"]) != bool(reference["order"]),
                     "first_duration_with_positive_order": threshold}
    return {
        "format": "atlas.finance.stress.v1", "classification": "synthetic", "model_version": model_version,
        "reference": reference, "projection": projection, "stress_plan": stress_plan, "reversals": reversals,
        "trace": {
            "input": inputs, "adjusted_input": adjusted,
            "demand_lots_per_day": revised["demand_lots_per_day"], "demand_percent": demand_percent,
            "duration_delta": duration_delta, "failed_suppliers": sorted(failures),
            "recovery_percent": recovery_percent, "recovery_day": recovery_day,
            "lead_risk": lead_risk, "budget_usd": budget, "minimum_lots": minimum_lots, "source_cutoff": cutoff,
            "baseline_model": record["method"],
            "network_method": "exhaustive release grid; integer cents and joint scenario weights",
            "scenarios": uncertainty,
        },
        "monte_carlo": _scenario_draws(stress_plan, seed, draws),
        "limits": [
            "Business economics and scenario probabilities are illustrative.",
            "The joint model scores selected hypothetical shocks and retains a shared upfront cash reserve.",
            "The legacy counterfactual does not model quote qualifications, lead risk, recovery or an invoice budget.",
        ],
    }


def load_network(path):
    """Read one local JSON model with a bounded size and unambiguous keys."""
    with Path(path).open("rb") as handle:
        content = handle.read(256 * 1024 + 1)
    if len(content) > 256 * 1024:
        raise ValueError("Network JSON exceeds 256 KiB.")

    def distinct_keys(pairs):
        record = {}
        for key, value in pairs:
            if key in record:
                raise ValueError(f"Duplicate network JSON key: {key}.")
            record[key] = value
        return record

    return json.loads(content, object_pairs_hook=distinct_keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, help="Validate and optimize a local network JSON file.")
    parser.add_argument("--demand-percent", type=int, default=0)
    parser.add_argument("--duration-delta", type=int, default=0)
    parser.add_argument("--failed-supplier", action="append", default=[])
    parser.add_argument("--recovery-percent", type=int, default=0)
    parser.add_argument("--recovery-day", type=int, default=7)
    parser.add_argument("--lead-risk", action="store_true")
    parser.add_argument("--budget", type=int, default=500_000)
    parser.add_argument("--minimum-lots", type=int, default=0)
    args = parser.parse_args()
    try:
        if args.network is not None:
            result = optimize_network(load_network(args.network))
        else:
            result = run_stress(
                demand_percent=args.demand_percent, duration_delta=args.duration_delta,
                failed_suppliers=args.failed_supplier, recovery_percent=args.recovery_percent,
                recovery_day=args.recovery_day, lead_risk=args.lead_risk,
                budget=args.budget, minimum_lots=args.minimum_lots)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
