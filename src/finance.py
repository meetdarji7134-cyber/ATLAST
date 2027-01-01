"""Versioned inventory economics and bounded integer-lot planning.

This module has no dependence on retrieval, evidence classification, or network access.
"""

import argparse
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
from random import Random
import re


DEFAULT_MODEL_VERSION = "atlas-inventory-1"
MODEL_SCHEMA = "atlas.finance.assumptions.v1"
MODEL_METHOD = "single-supplier-breakpoints-v1"
MODEL_PATH = Path(__file__).resolve().parents[1].joinpath("fixtures") / "finance_models.json"
INPUT_LIMITS = {"days": 90, "stock": 100_000, "capacity": 100_000}
WEIGHT_TOTAL = 10_000
MAX_CANDIDATES = 120_000
BACKUP_ALTERNATIVE = "Harbor Alternate"


def _integer(value, name, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum:,} through {maximum:,}.")
    return value


def _timestamp(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError) as error:
        raise ValueError("Use a timezone-aware ISO timestamp.") from error
    if stamp.tzinfo is None:
        raise ValueError("Use a timezone-aware ISO timestamp.")
    return stamp


def _duration_rows(distribution):
    if not isinstance(distribution, list) or not 1 <= len(distribution) <= 16:
        raise ValueError("Provide between one and sixteen weighted duration outcomes.")
    outcomes = []
    for item in distribution:
        if not isinstance(item, dict) or set(item) != {"offset_days", "weight_bps"}:
            raise ValueError("Each duration outcome needs an offset and a weight in basis points.")
        offset = _integer(item["offset_days"], "Duration offset", -90, 90)
        weight = _integer(item["weight_bps"], "Outcome weight in basis points", 1, WEIGHT_TOTAL)
        outcomes.append((offset, weight))
    if sum(weight for _, weight in outcomes) != WEIGHT_TOTAL:
        raise ValueError("Duration weights must sum to 10,000 basis points.")
    if len({offset for offset, _ in outcomes}) != len(outcomes) or 0 not in {offset for offset, _ in outcomes}:
        raise ValueError("Provide distinct duration offsets with a central outcome at offset zero.")
    return sorted(outcomes)


def _validated_model(record):
    if not isinstance(record, dict) or record.get("schema") != MODEL_SCHEMA or record.get("method") != MODEL_METHOD:
        raise ValueError("Unsupported financial assumption schema or calculation method.")
    if not isinstance(record.get("version"), str) or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,63}", record["version"]):
        raise ValueError("The financial assumption version is invalid.")
    if record.get("currency") != "USD" or record.get("minor_unit") != "cent":
        raise ValueError("The financial model requires USD expressed in cents.")
    if record.get("quantity_unit") != "lot" or record.get("demand_unit") != "lots/day":
        raise ValueError("The financial model requires lots and lots per day.")
    if not isinstance(record.get("label"), str) or not record["label"].strip():
        raise ValueError("The financial assumption record needs a label.")
    provenance = record.get("provenance")
    if (not isinstance(provenance, dict) or provenance.get("kind") != "synthetic"
            or not all(isinstance(provenance.get(key), str) and provenance[key].strip()
                       for key in ("reference", "description"))):
        raise ValueError("The exercise assumptions require synthetic provenance.")
    _timestamp(record.get("effective_from"))
    _timestamp(record.get("available_at"))
    defaults = record.get("defaults")
    if not isinstance(defaults, dict) or set(defaults) != set(INPUT_LIMITS):
        raise ValueError("The financial assumptions need defaults for days, stock and capacity.")
    for key, limit in INPUT_LIMITS.items():
        _integer(defaults[key], key, 0, limit)
    _integer(record.get("demand_lots_per_day"), "Daily demand", 1, 10_000)
    for name in ("contribution_cents_per_lot", "revenue_cents_per_lot", "expedite_cents_per_lot", "setup_cents"):
        _integer(record.get(name), name, 0, 100_000_000)
    if record["contribution_cents_per_lot"] > record["revenue_cents_per_lot"]:
        raise ValueError("Contribution per missed lot cannot exceed the associated revenue.")
    _duration_rows(record.get("duration_distribution"))
    return record


@lru_cache(maxsize=1)
def _catalog():
    records = [_validated_model(record) for record in json.loads(MODEL_PATH.read_text(encoding="utf-8"))]
    by_version = {record["version"]: record for record in records}
    if len(records) != len(by_version) or DEFAULT_MODEL_VERSION not in by_version:
        raise ValueError("The model catalog must contain one record per version and the legacy version.")
    return by_version


def _visible(record, cutoff):
    return cutoff is None or (
        _timestamp(record["effective_from"]) <= cutoff and _timestamp(record["available_at"]) <= cutoff
    )


def model_versions(cutoff=None):
    """Return copies of versions that were available by the exercise cutoff."""
    at = _timestamp(cutoff) if cutoff is not None else None
    return [deepcopy(record) for record in _catalog().values() if _visible(record, at)]


def model_record(version=DEFAULT_MODEL_VERSION, *, cutoff=None):
    """Resolve a stable assumption record for an explicit version."""
    for record in model_versions(cutoff):
        if record["version"] == version:
            return record
    raise ValueError("That financial assumption version is unavailable at the selected cutoff.")


def _inputs(days, stock, capacity):
    return {key: _integer(value, key, 0, INPUT_LIMITS[key])
            for key, value in (("days", days), ("stock", stock), ("capacity", capacity))}


def _outcomes(days, distribution):
    return [(max(0, days + offset), weight, offset == 0)
            for offset, weight in _duration_rows(distribution)]


def _dollars(cents, denominator=1):
    return float(Fraction(cents, denominator * 100))


def reproduce_plan(inputs, record):
    """Recompute from a pinned record, even if the active catalog changes."""
    if not isinstance(inputs, dict) or set(inputs) != set(INPUT_LIMITS):
        raise ValueError("The snapshot requires days, stock and capacity.")
    values = _inputs(**inputs)
    days, stock, capacity = values["days"], values["stock"], values["capacity"]
    record = _validated_model(record)
    demand = record["demand_lots_per_day"]
    margin = record["contribution_cents_per_lot"]
    premium = record["expedite_cents_per_lot"]
    fixed = record["setup_cents"]
    cases = [(duration, weight, max(0, duration * demand - stock))
             for duration, weight, _ in _outcomes(days, record["duration_distribution"])]

    def cost(quantity, shortage):
        return fixed * bool(quantity) + premium * quantity + margin * max(0, shortage - quantity)

    def expected(quantity):
        return sum(weight * cost(quantity, shortage) for _, weight, shortage in cases)

    candidates = {0, min(1, capacity), capacity}
    candidates.update(min(capacity, shortage) for _, _, shortage in cases)
    order = min(candidates, key=lambda quantity: (expected(quantity), quantity))
    baseline = expected(0)
    optimized = expected(order)
    contribution_spread = margin - premium
    break_even = ((fixed + contribution_spread - 1) // contribution_spread
                  if contribution_spread > 0 else None)
    return dict(
        **values, shortage=max(0, days * demand - stock), order=order,
        baseline=_dollars(baseline, WEIGHT_TOTAL), cost=_dollars(optimized, WEIGHT_TOTAL),
        savings=_dollars(baseline - optimized, WEIGHT_TOTAL), break_even=break_even,
        scenarios=[dict(days=duration, weight=weight / WEIGHT_TOTAL, shortage=shortage,
                        baseline=_dollars(cost(0, shortage)), cost=_dollars(cost(order, shortage)))
                   for duration, weight, shortage in cases],
        assumptions=dict(demand=demand, margin=_dollars(margin),
                         premium=_dollars(premium), fixed=_dollars(fixed)),
    )


def simulate_versioned(days=14, stock=600, capacity=800, *, model_version=DEFAULT_MODEL_VERSION,
                       cutoff=None):
    """Retain the original response shape while selecting explicit assumptions."""
    return reproduce_plan(dict(days=days, stock=stock, capacity=capacity),
                          model_record(model_version, cutoff=cutoff))


@dataclass(frozen=True)
class Supplier:
    id: str
    name: str
    capacity: int
    release_lots: int
    lead_days: int
    qualified: bool
    group: str
    acquisition: int
    premium: int
    freight: int
    setup: int


@dataclass(frozen=True)
class Customer:
    id: str
    name: str
    daily_lots: int
    contribution: int
    revenue: int


@dataclass(frozen=True)
class Policy:
    suppliers: tuple[Supplier, ...]
    customers: tuple[Customer, ...]
    durations: tuple[tuple[int, int, bool], ...]
    stock: int
    cap: int
    budget: int
    carry_cents_per_lot_day: int
    carry_days: int

    @property
    def daily_demand(self):
        return sum(customer.daily_lots for customer in self.customers)


@dataclass(frozen=True)
class Arrival:
    day: int
    lots: int


@dataclass(frozen=True)
class Impact:
    missed: int
    remaining_emergency: int
    contribution_scaled: int
    revenue_scaled: int
    carry_scaled: int


def _validate_policy(policy, minimum):
    if not isinstance(policy, Policy) or not 1 <= len(policy.suppliers) <= 5 or not policy.customers:
        raise ValueError("Provide one to five suppliers and at least one customer group.")
    if (any(not isinstance(supplier, Supplier) or not isinstance(supplier.id, str) or not supplier.id.strip()
            for supplier in policy.suppliers) or
            any(not isinstance(customer, Customer) or not isinstance(customer.id, str) or not customer.id.strip()
                for customer in policy.customers)):
        raise ValueError("Use named supplier and customer groups with nonempty stable IDs.")
    if len({supplier.id for supplier in policy.suppliers}) != len(policy.suppliers):
        raise ValueError("Supplier IDs must be unique.")
    if len({customer.id for customer in policy.customers}) != len(policy.customers):
        raise ValueError("Customer IDs must be unique.")
    _integer(policy.stock, "Stock", 0, 100_000)
    _integer(policy.cap, "Total capacity", 0, 100_000)
    _integer(policy.budget, "Available purchase budget in cents", 0, 100_000_000_000)
    _integer(minimum, "Minimum committed quantity", 0, 100_000)
    _integer(policy.carry_days, "Carrying horizon", 0, 365)
    _integer(policy.carry_cents_per_lot_day, "Carrying rate", 0, 100_000)
    if not 1 <= len(policy.durations) <= 16:
        raise ValueError("Provide between one and sixteen duration outcomes.")
    for duration, weight, central in policy.durations:
        _integer(duration, "Outage duration", 0, 180)
        _integer(weight, "Outcome weight in basis points", 1, WEIGHT_TOTAL)
        if type(central) is not bool:
            raise ValueError("Each duration outcome needs a central classification.")
    if sum(weight for _, weight, _ in policy.durations) != WEIGHT_TOTAL:
        raise ValueError("Duration weights must sum to 10,000 basis points.")
    if sum(central for _, _, central in policy.durations) != 1:
        raise ValueError("Mark exactly one central duration outcome.")
    for supplier in policy.suppliers:
        _integer(supplier.capacity, "Supplier capacity", 0, 100_000)
        _integer(supplier.release_lots, "Supplier release lot size", 1, 100_000)
        _integer(supplier.lead_days, "Supplier lead days", 0, 180)
        if type(supplier.qualified) is not bool:
            raise ValueError("Supplier qualification must be explicit.")
        for field in ("acquisition", "premium", "freight", "setup"):
            _integer(getattr(supplier, field), f"Supplier {field} in cents", 0, 100_000_000)
        if supplier.premium > supplier.acquisition:
            raise ValueError("The incremental supplier premium cannot exceed the purchase unit price.")
    for customer in policy.customers:
        _integer(customer.daily_lots, "Daily customer demand", 1, 10_000)
        _integer(customer.contribution, "Customer contribution in cents", 0, 100_000_000)
        _integer(customer.revenue, "Customer revenue in cents", customer.contribution, 100_000_000)


def _purchase_cash(suppliers, quantities):
    return sum((supplier.acquisition + supplier.freight) * quantity + supplier.setup
               for supplier, quantity in zip(suppliers, quantities) if quantity)


def _incremental_cash(suppliers, quantities):
    return sum((supplier.premium + supplier.freight) * quantity + supplier.setup
               for supplier, quantity in zip(suppliers, quantities) if quantity)


def _arrivals(suppliers, quantities):
    return sorted((Arrival(supplier.lead_days, quantity)
                   for supplier, quantity in zip(suppliers, quantities) if quantity),
                  key=lambda arrival: arrival.day)


def _consume(stock, days, demand, groups, prioritize):
    needed = demand * days
    if stock >= needed:
        return stock - needed, 0, 0, 0
    missed = needed - stock
    if not prioritize:
        return 0, missed, sum(group.daily_lots * group.contribution for group in groups) * missed, sum(
            group.daily_lots * group.revenue for group in groups) * missed
    covered_days, partial_lots = divmod(stock, demand)
    missed_contribution = 0
    missed_revenue = 0
    for group in groups:
        fill = min(partial_lots, group.daily_lots)
        partial_lots -= fill
        misses = (days - covered_days) * group.daily_lots - fill
        missed_contribution += misses * group.contribution
        missed_revenue += misses * group.revenue
    return 0, missed, missed_contribution * demand, missed_revenue * demand


def _impact(policy, quantities, duration, prioritize):
    groups = (sorted(policy.customers, key=lambda group: (-group.contribution, group.id))
              if prioritize else policy.customers)
    demand = policy.daily_demand
    stock = policy.stock
    loss = revenue = missed = arrived = late = last_day = 0
    for delivery in _arrivals(policy.suppliers, quantities):
        if delivery.day >= duration:
            late += delivery.lots
            continue
        stock, gap, contribution, sales = _consume(stock, delivery.day - last_day, demand, groups, prioritize)
        missed += gap
        loss += contribution
        revenue += sales
        stock += delivery.lots
        arrived += delivery.lots
        last_day = delivery.day
    stock, gap, contribution, sales = _consume(stock, duration - last_day, demand, groups, prioritize)
    remaining_emergency = min(arrived, stock) + late
    carrying = remaining_emergency * policy.carry_cents_per_lot_day * policy.carry_days
    return Impact(missed + gap, remaining_emergency, loss + contribution, revenue + sales, carrying * demand)


def _expected_cost(policy, quantities, prioritize):
    impacts = [_impact(policy, quantities, duration, prioritize)
               for duration, _, _ in policy.durations]
    weighted_cost = sum(weight * (impact.contribution_scaled + impact.carry_scaled)
                        for (_, weight, _), impact in zip(policy.durations, impacts))
    cash = _incremental_cash(policy.suppliers, quantities)
    return weighted_cost + cash * policy.daily_demand * WEIGHT_TOTAL, impacts


def _search_grid(policy, eligible, quantity_cap):
    count = 1
    ranges = []
    for supplier in policy.suppliers:
        limit = min(supplier.capacity, quantity_cap) if supplier.qualified and supplier.id in eligible else 0
        ranges.append(range(0, limit + 1, supplier.release_lots))
        count *= len(ranges[-1])
    if count > MAX_CANDIDATES:
        raise ValueError(f"The search exceeds {MAX_CANDIDATES:,} allocations. Increase the release lot size.")
    return ranges, count


def _cash_schedule(suppliers, quantities):
    timeline = {}
    for supplier, quantity in zip(suppliers, quantities):
        if quantity:
            timeline[0] = timeline.get(0, 0) + supplier.setup
            timeline[supplier.lead_days] = (timeline.get(supplier.lead_days, 0)
                                           + (supplier.acquisition + supplier.freight) * quantity)
    return [{"day": day, "cash": _dollars(cash)} for day, cash in sorted(timeline.items())]


def _plan_result(policy, plan, prioritize, tried, grid_size, feasible):
    quantities, cost_scaled, impacts = plan
    demand = policy.daily_demand
    scaled = demand * WEIGHT_TOTAL
    spend = _purchase_cash(policy.suppliers, quantities)
    incremental = _incremental_cash(policy.suppliers, quantities)
    setup = sum(supplier.setup for supplier, quantity in zip(policy.suppliers, quantities) if quantity)
    freight = sum(supplier.freight * quantity for supplier, quantity in zip(policy.suppliers, quantities))
    premium = sum(supplier.premium * quantity for supplier, quantity in zip(policy.suppliers, quantities))
    allocation = [
        {"supplier_id": supplier.id, "supplier": supplier.name, "lots": quantity, "lead_days": supplier.lead_days}
        for supplier, quantity in zip(policy.suppliers, quantities) if quantity
    ]
    rows = []
    for (days, weight, central), impact in zip(policy.durations, impacts):
        rows.append(dict(days=days, weight_bps=weight, central=central, missed_lots=impact.missed,
                         remaining_emergency_lots=impact.remaining_emergency,
                         contribution_exposure=_dollars(impact.contribution_scaled, demand),
                         revenue_exposure=_dollars(impact.revenue_scaled, demand),
                         carrying_cost=_dollars(impact.carry_scaled, demand),
                         objective=_dollars(incremental * demand + impact.contribution_scaled + impact.carry_scaled,
                                            demand)))
    return dict(status="proven_optimal", allocation=allocation, order=sum(quantities),
                objective=_dollars(cost_scaled, scaled), procurement_cash=_dollars(spend),
                objective_exact={"cent_numerator": str(cost_scaled), "denominator": scaled},
                contribution_exposure=_dollars(sum(weight * item.contribution_scaled for (_, weight, _), item
                                                   in zip(policy.durations, impacts)), scaled),
                revenue_exposure=_dollars(sum(weight * item.revenue_scaled for (_, weight, _), item
                                              in zip(policy.durations, impacts)), scaled),
                carrying_cost=_dollars(sum(weight * item.carry_scaled for (_, weight, _), item
                                           in zip(policy.durations, impacts)), scaled),
                expected_shortfall=round(sum(weight * item.missed for (_, weight, _), item
                                             in zip(policy.durations, impacts)) / WEIGHT_TOTAL, 4),
                setup_cost=_dollars(setup), freight_cost=_dollars(freight), supplier_premium=_dollars(premium),
                priority=prioritize, cash_schedule=_cash_schedule(policy.suppliers, quantities),
                grid_size=grid_size, evaluated=tried, feasible=feasible, scenarios=rows)


def optimize(policy, *, allowed=None, max_order=None, min_order=0, prioritize=False):
    """Prove the optimum over the stated discrete grid, with all-cash budget.

    Differentiated contribution and revenue are scored in integer cents scaled
    by daily demand and duration weight, avoiding an intermediate rounding rule.
    """
    _validate_policy(policy, min_order)
    if type(prioritize) is not bool:
        raise ValueError("Prioritize must be a boolean.")
    # Supply IDs define the tie-break order, independently of quote input order.
    suppliers = tuple(sorted(policy.suppliers, key=lambda supplier: supplier.id))
    if policy.suppliers != suppliers:
        policy = replace(policy, suppliers=suppliers)
    limit = policy.cap if max_order is None else min(policy.cap, _integer(max_order, "Order cap", 0, 100_000))
    eligible = {supplier.id for supplier in policy.suppliers}
    if allowed is not None:
        if isinstance(allowed, (str, bytes, dict)):
            raise ValueError("Provide a collection of allowed supplier IDs.")
        try:
            allowed_ids = set(allowed)
        except TypeError as exc:
            raise ValueError("Provide a collection of allowed supplier IDs.") from exc
        if not allowed_ids <= eligible:
            raise ValueError("The policy specified an unknown supplier.")
        eligible = allowed_ids
    available = sum(min(supplier.capacity, limit) // supplier.release_lots * supplier.release_lots
                    for supplier in policy.suppliers if supplier.qualified and supplier.id in eligible)
    if min_order > min(limit, available):
        return {"status": "infeasible", "grid_size": 0, "evaluated": 0, "feasible": 0,
                "reason": "Minimum order exceeds eligible capacity or the total order cap."}
    ranges, grid_size = _search_grid(policy, eligible, limit)
    best = best_key = None
    evaluated = feasible = 0
    for quantities in product(*ranges):
        evaluated += 1
        total = sum(quantities)
        if not min_order <= total <= limit or _purchase_cash(policy.suppliers, quantities) > policy.budget:
            continue
        feasible += 1
        cost, impacts = _expected_cost(policy, quantities, prioritize)
        key = cost, total, quantities
        if best_key is None or key < best_key:
            best_key = key
            best = (quantities, cost, impacts)
    if best is None:
        return {"status": "infeasible", "grid_size": grid_size, "evaluated": evaluated, "feasible": 0,
                "reason": "No allocation satisfies minimum order, budget, qualification and release lots."}
    return _plan_result(policy, best, prioritize, evaluated, grid_size, feasible)


DISTRIBUTIONS = {
    "recorded": ("Selected assumption record", None),
    "shorter": ("Shorter outages weighted more heavily", [
        {"offset_days": -4, "weight_bps": 4000},
        {"offset_days": 0, "weight_bps": 5000},
        {"offset_days": 4, "weight_bps": 1000},
    ]),
    "tail": ("Long disruption weighted more heavily", [
        {"offset_days": -3, "weight_bps": 1000},
        {"offset_days": 0, "weight_bps": 4000},
        {"offset_days": 8, "weight_bps": 5000},
    ]),
}


def _customer_groups(record):
    demand = record["demand_lots_per_day"]
    margin = record["contribution_cents_per_lot"]
    revenue = record["revenue_cents_per_lot"]
    critical, strategic = demand * 40 // 100, demand * 35 // 100
    groups = (
        ("commitment-critical", "Time-critical commitment", critical, 8_000, 12_000),
        ("commitment-strategic", "Contracted customer", strategic, -2_000, -3_000),
        ("commitment-standard", "Standard allocation", demand - critical - strategic, -10_000, -15_000),
    )
    return tuple(Customer(identifier, name, lots, min(max(0, margin + margin_delta), max(0, revenue + revenue_delta)),
                          max(0, revenue + revenue_delta))
                 for identifier, name, lots, margin_delta, revenue_delta in groups if lots)


def _supply_options(record, supplier_limits):
    premium = record["expedite_cents_per_lot"]
    primary_acquisition = 21_000 + premium
    default = (
        Supplier("pacific-backup", "Pacific Backup", 800, 25, 0, True, "primary",
                 primary_acquisition, premium, 800, record["setup_cents"]),
        Supplier("harbor-alternate", BACKUP_ALTERNATIVE, 550, 25, 4, True, "alternate",
                 24_500, 3_500, 1_350, 1_200_000),
        Supplier("inland-candidate", "Inland Candidate", 1_000, 25, 2, False, "alternate",
                 21_500, 500, 550, 550_000),
    )
    if supplier_limits is None:
        return default
    if not isinstance(supplier_limits, dict) or set(supplier_limits) - {supplier.name for supplier in default}:
        raise ValueError("Reconciled backup capacity must identify a registered supplier.")
    return tuple(
        Supplier(supplier.id, supplier.name, _integer(supplier_limits.get(supplier.name, 0),
                 "Reconciled supplier capacity", 0, 100_000), supplier.release_lots, supplier.lead_days,
                 supplier.qualified, supplier.group, supplier.acquisition, supplier.premium,
                 supplier.freight, supplier.setup)
        for supplier in default
    )


def _sensitivity(inputs, record):
    selected = reproduce_plan(inputs, record)
    stock_delta = max(100, inputs["stock"] // 4)
    margin_delta = max(100, record["contribution_cents_per_lot"] // 5)
    premium_delta = max(100, record["expedite_cents_per_lot"] // 5)
    variants = (
        ("Six-day disruption", {**inputs, "days": 6}, record, dict(days=6)),
        ("Three more disruption days", {**inputs, "days": min(90, inputs["days"] + 3)}, record,
         dict(days=min(90, inputs["days"] + 3))),
        ("Additional stock", {**inputs, "stock": min(100_000, inputs["stock"] + stock_delta)}, record,
         dict(stock=min(100_000, inputs["stock"] + stock_delta))),
        ("Half backup capacity", {**inputs, "capacity": inputs["capacity"] // 2},
         record, dict(capacity=inputs["capacity"] // 2)),
        ("Higher expedite premium", inputs,
         {**record, "expedite_cents_per_lot": record["expedite_cents_per_lot"] + premium_delta},
         dict(expedite_premium=_dollars(record["expedite_cents_per_lot"] + premium_delta))),
        ("Lower contribution per lot", inputs,
         {**record, "contribution_cents_per_lot": max(0, record["contribution_cents_per_lot"] - margin_delta)},
         dict(contribution=_dollars(max(0, record["contribution_cents_per_lot"] - margin_delta)))),
    )
    rows = []
    for label, changed, assumptions, changes in variants:
        result = reproduce_plan(changed, assumptions)
        rows.append(dict(label=label, changes=changes, lots=result["order"], savings=result["savings"],
                         change_in_savings=round(result["savings"] - selected["savings"], 4),
                         reverses=bool(result["order"]) != bool(selected["order"])))
    threshold = next((days for days in range(91)
                      if reproduce_plan({**inputs, "days": days}, record)["order"]), None)
    return dict(assumption_version=record["version"], first_positive_duration=threshold,
                scope="original single-supplier calculator with the recorded duration distribution",
                deterministic_break_even_lots=selected["break_even"], rows=rows)


def _monte_carlo(reference, selected, seed, draws):
    rng = Random(seed)
    cumulative = []
    ceiling = 0
    for scenario in selected["scenarios"]:
        ceiling += scenario["weight_bps"]
        cumulative.append(ceiling)
    samples = []
    improvements = []
    for _ in range(draws):
        pick = rng.randrange(WEIGHT_TOTAL)
        index = next(index for index, limit in enumerate(cumulative) if pick < limit)
        cost = selected["scenarios"][index]["objective"]
        samples.append(cost)
        improvements.append(reference["scenarios"][index]["objective"] - cost)
    samples.sort()

    def nearest_rank(percent):
        return round(samples[(draws * percent + 99) // 100 - 1], 2)

    return dict(seed=seed, draws=draws, algorithm="Python Random with integer categorical weights",
                mean_objective=round(sum(samples) / draws, 2), p50=nearest_rank(50), p90=nearest_rank(90),
                p95=nearest_rank(95), probability_beating_no_intervention=round(
                    sum(improvement > 0 for improvement in improvements) / draws, 4))


def run_lab(days=14, stock=600, capacity=800, *, model_version=DEFAULT_MODEL_VERSION, cutoff=None,
            budget=500_000, seed=2403, draws=1024, distribution="recorded", min_order=0,
            supplier_limits=None, custom_distribution=None):
    """Compare policies while keeping the original single-supplier benchmark separate."""
    inputs = _inputs(days, stock, capacity)
    _integer(budget, "Purchase budget in whole USD", 0, 100_000_000)
    _integer(seed, "Random seed", 0, 2**32 - 1)
    _integer(draws, "Monte Carlo draws", 32, 8_192)
    _integer(min_order, "Minimum committed lots", 0, 100_000)
    if distribution not in DISTRIBUTIONS:
        raise ValueError("Choose a supported uncertainty distribution.")
    label, offsets = DISTRIBUTIONS[distribution]
    record = model_record(model_version, cutoff=cutoff)
    if custom_distribution is not None:
        _duration_rows(custom_distribution)
        label = "Explicit analyst probability distribution"
        offsets = custom_distribution
    selected_offsets = record["duration_distribution"] if offsets is None else offsets
    policy = Policy(
        suppliers=_supply_options(record, supplier_limits), customers=_customer_groups(record),
        durations=tuple(_outcomes(days, selected_offsets)), stock=stock, cap=capacity, budget=budget * 100,
        carry_cents_per_lot_day=165, carry_days=14,
    )
    primary = {supplier.id for supplier in policy.suppliers if supplier.group == "primary"}
    alternatives = {supplier.id for supplier in policy.suppliers if supplier.group == "alternate"}
    definitions = (
        ("none", "No intervention", {"max_order": 0}, False),
        ("expedite", "Expedited inventory", {"allowed": primary}, True),
        ("alternate", "Alternative qualified supplier", {"allowed": alternatives}, True),
        ("partial", "Partial fulfillment", {"max_order": capacity // 2}, True),
        ("priority", "Demand prioritization", {"max_order": 0, "prioritize": True}, False),
        ("combined", "Combined supply and prioritization", {"prioritize": True}, True),
    )
    strategies = []
    for identifier, name, constraints, buys_inventory in definitions:
        required = min_order if buys_inventory else 0
        result = optimize(policy, **constraints, min_order=required)
        eligible = result["status"] == "proven_optimal" and (not min_order or buys_inventory)
        strategies.append(dict(id=identifier, name=name, eligible=eligible, **result))
    reference = strategies[0]
    objective_reference = int(reference["objective_exact"]["cent_numerator"])
    objective_denominator = reference["objective_exact"]["denominator"]
    for item in strategies:
        if item["status"] == "proven_optimal":
            distance = objective_reference - int(item["objective_exact"]["cent_numerator"])
            item["savings_against_none"] = _dollars(distance, objective_denominator)
    recommendation = min((item for item in strategies if item["eligible"]),
                         key=lambda item: (int(item["objective_exact"]["cent_numerator"]), item["order"]),
                         default=None)
    original = reproduce_plan(inputs, record)
    return dict(
        format="atlas.finance.lab.v1", synthetic=True, model=record, models=model_versions(cutoff),
        inputs=inputs, budget=budget, min_order=min_order, seed=seed, draws=draws,
        distribution=distribution, distribution_label=label, selected_distribution=deepcopy(selected_offsets),
        distribution_choices=[{"id": key, "label": definition[0]} for key, definition in DISTRIBUTIONS.items()],
        supplier_capacity_source="reconciled records" if supplier_limits is not None else "synthetic quote catalog",
        supplier_terms=[dict(
            id=supplier.id, name=supplier.name, capacity=supplier.capacity, qualified=supplier.qualified,
            release_lots=supplier.release_lots, lead_days=supplier.lead_days,
            unit_purchase_cash=_dollars(supplier.acquisition), incremental_premium=_dollars(supplier.premium),
            freight=_dollars(supplier.freight), setup=_dollars(supplier.setup),
        ) for supplier in policy.suppliers],
        customer_commitments=[dict(id=customer.id, name=customer.name, daily_lots=customer.daily_lots,
                                   contribution_per_lot=_dollars(customer.contribution),
                                   revenue_per_lot=_dollars(customer.revenue))
                              for customer in policy.customers],
        carry_rate_per_lot_day=_dollars(policy.carry_cents_per_lot_day), carry_days=policy.carry_days,
        nominal_inventory_coverage_days=round(stock / policy.daily_demand, 4),
        original=original, sensitivity=_sensitivity(inputs, record), strategies=strategies,
        recommendation=recommendation,
        recommendation_status="proven_optimal" if recommendation else "infeasible",
        monte_carlo=_monte_carlo(reference, recommendation, seed, draws) if recommendation else None,
    )


def generate_twin(seed=20240403, profile="demo"):
    """Generate scoped, synthetic manufacturing records for repeatable program tests."""
    _integer(seed, "Enterprise seed", 0, 2**32 - 1)
    if profile not in ("demo", "benchmark"):
        raise ValueError("Choose the demo or benchmark enterprise profile.")
    rng = Random(seed)
    large = profile == "benchmark"
    facility_count, product_count, customer_count, order_count = (48, 80, 160, 6_000) if large else (3, 3, 3, 9)
    facilities = []
    for i in range(facility_count):
        identifier = ("fab-a", "fab-b", "test-and-pack")[i] if not large else f"bench-facility-{i:03}"
        facilities.append({"id": identifier, "name": f"Exercise facility {i + 1}",
                           "daily_production_capacity_lots": rng.randrange(80, 601)})
    products = [{"id": ("chip-x", "chip-y", "chip-z")[i] if not large else f"bench-product-{i:03}",
                 "facility_id": facilities[i % facility_count]["id"], "unit": "lot",
                 "currency": "USD", "unit_revenue_cents": rng.randrange(38_000, 90_001)}
                for i in range(product_count)]
    customers = [{"id": f"exercise-customer-{i:03}", "commitment": ("critical", "contracted", "standard")[i % 3]}
                 for i in range(customer_count)]
    stock = [{"id": f"exercise-stock-{i:04}", "facility_id": item["facility_id"],
              "product_id": item["id"], "lots": 600 if item["id"] == "chip-x" else rng.randrange(15, 2_001),
              "effective_at": "2024-04-02T23:58:12Z"}
             for i, item in enumerate(products)]
    orders = [{"id": f"exercise-order-{i:05}", "product_id": products[i % product_count]["id"],
               "customer_id": customers[rng.randrange(customer_count)]["id"],
               "lots": rng.randrange(5, 101), "due_day": rng.randrange(1, 121)}
              for i in range(order_count)]
    suppliers = [
        {"id": item.id, "name": item.name, "qualified": item.qualified, "capacity_lots": item.capacity,
         "quoted_lead_days": item.lead_days, "purchase_price_cents": item.acquisition,
         "qualified_products": [item_["id"] for item_ in products if item.qualified and
                                (item_["id"] == "chip-x" or rng.randrange(3) == 0)]}
        for item in _supply_options(model_record(), None)
    ]
    return dict(format="atlas.finance.twin.v1", seed=seed, profile=profile, synthetic=True, currency="USD",
                facilities=facilities, products=products, customers=customers, suppliers=suppliers,
                inventory_positions=stock, orders=orders)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reproduce ATLAS financial analyses and exercise data.")
    parser.add_argument("--profile", choices=("demo", "benchmark"))
    parser.add_argument("--seed", type=int, default=20240403)
    args = parser.parse_args()
    result = generate_twin(seed=args.seed, profile=args.profile) if args.profile else run_lab(seed=args.seed)
    print(json.dumps(result, indent=2, allow_nan=False))
