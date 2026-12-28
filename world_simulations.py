"""Trusted deterministic scenario plugins for multiple civilian intelligence domains."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from math import isfinite

from finance import simulate_versioned


@dataclass(frozen=True)
class Input:
    name: str
    label: str
    unit: str
    default: int
    min: int
    max: int
    description: str


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    domain: str
    inputs: tuple[Input, ...]
    metrics: tuple[tuple[str, str], ...]
    assumptions: tuple[str, ...]
    tradeoffs: tuple[str, ...]
    rank: tuple[str, ...]
    calculate: Callable
    sensitivity: tuple[str, int]
    version: str = "1.0.0"


def _option(identifier, label, cap, budget, **metrics):
    """Do not treat exhausted capacity as meeting demand."""
    return {"id": identifier, "label": label, "feasible": metrics["incremental_cost"] <= budget,
            "metrics": {"available_capacity": cap, **metrics}}


def _shelters(inputs):
    people = inputs["people"]
    regular = inputs["existing_beds"]
    reserve = inputs["reserve_beds"]
    mutual = inputs["mutual_aid_beds"]
    budget = inputs["budget"]
    options = []
    for identifier, label, reserve_cap, mutual_cap in (
        ("existing", "Use existing shelters", 0, 0),
        ("reserve", "Open reserve shelters", reserve, 0),
        ("mutual-aid", "Request mutual-aid beds", 0, mutual),
        ("combined", "Use a budget-limited combination", reserve, mutual),
    ):
        housed_regular = min(people, regular)
        need = people - housed_regular
        remaining_budget = budget
        if identifier == "combined":
            reserve_cap = min(reserve_cap, remaining_budget // 85)
        housed_reserve = min(need, reserve_cap)
        remaining_budget -= 85 * housed_reserve
        if identifier == "combined":
            mutual_cap = min(mutual_cap, max(0, remaining_budget) // 110)
        housed_mutual = min(need - housed_reserve, mutual_cap)
        housed = housed_regular + housed_reserve + housed_mutual
        options.append(_option(identifier, label, regular + reserve_cap + mutual_cap, budget,
                               sheltered_people=housed, unmet_people=people - housed,
                               reserve_people=housed_reserve, mutual_aid_people=housed_mutual,
                               incremental_cost=85 * housed_reserve + 110 * housed_mutual))
    return options


def _ports(inputs):
    options = []
    arrivals = inputs["arrivals_per_day"]
    days = inputs["days"]
    for identifier, label, additional, diversion in (
        ("normal", "Keep normal berth allocation", 0, 0),
        ("additional-shift", "Staff additional berth shifts", inputs["extra_capacity"], 0),
        ("schedule-diversion", "Divert a share of new arrivals", 0, inputs["divert_per_day"]),
        ("combined", "Combine shifts and new-arrival diversion", inputs["extra_capacity"], inputs["divert_per_day"]),
    ):
        capacity = inputs["base_capacity"] + additional
        queue = inputs["initial_queue"]
        processed = ship_days = diverted = 0
        for _ in range(days):
            rerouted = min(arrivals, diversion)
            diverted += rerouted
            queue += arrivals - rerouted
            served = min(queue, capacity)
            processed += served
            queue -= served
            ship_days += queue
        options.append(_option(identifier, label, capacity * days, inputs["budget"],
                               processed_vessels=processed, ending_queue=queue,
                               modeled_queue_ship_days=ship_days, diverted_vessels=diverted,
                               incremental_cost=additional * days * 1800 + diverted * 5000))
    return options


def _energy(inputs):
    options = []
    capacity = inputs["initial_charge"]
    for identifier, label, temporary in (
        ("storage", "Use grid and available storage", 0),
        ("temporary-supply", "Lease temporary civilian supply", inputs["lease_power"]),
    ):
        charge, covered, from_storage = capacity, 0, 0
        direct = min(inputs["demand"], inputs["grid_supply"] + temporary)
        for _ in range(inputs["hours"]):
            charge = min(capacity, charge + inputs["recharge_power"])
            discharged = min(charge, inputs["demand"] - direct)
            charge -= discharged
            from_storage += discharged
            covered += direct + discharged
        cost = 0 if not temporary else 200 + temporary * inputs["hours"] * 2
        options.append(_option(identifier, label, covered, inputs["budget"],
                               covered_kwh=covered, unserved_kwh=inputs["demand"] * inputs["hours"] - covered,
                               discharged_kwh=from_storage, remaining_storage_kwh=charge, incremental_cost=cost))
    return options


def _relief(inputs):
    options = []
    burden = inputs["required_tonnes"]
    cargo = inputs["trip_capacity"]
    baseline = inputs["local_trips"]
    missing = max(0, burden - baseline * cargo)
    needed = (missing + cargo - 1) // cargo
    for identifier, label, contracted in (
        ("local", "Use available civilian cargo capacity", 0),
        ("contract", "Contract declared civilian cargo trips", min(inputs["contract_trips"], needed)),
        ("contract-within-budget", "Contract only trips within budget",
         min(inputs["contract_trips"], needed, inputs["budget"] // 400)),
    ):
        capacity = (baseline + contracted) * cargo
        served = min(burden, capacity)
        options.append(_option(identifier, label, capacity, inputs["budget"],
                               delivered_tonnes=served, unmet_tonnes=burden - served,
                               contracted_trips=contracted, incremental_cost=400 * contracted))
    return options


def _transport(inputs):
    options = []
    passengers = inputs["passengers"]
    base = inputs["base_capacity"]
    for identifier, label, detour, shuttle in (
        ("normal", "Use available transit seats", 0, 0),
        ("detour", "Run the modeled detour service", inputs["detour_capacity"], 0),
        ("shuttle", "Use local civilian shuttles", 0, inputs["shuttle_capacity"]),
        ("combined", "Combine detour and shuttle seats within budget", inputs["detour_capacity"],
         inputs["shuttle_capacity"]),
    ):
        budget = inputs["budget"]
        needed = max(0, passengers - base)
        if identifier == "combined":
            detour = min(detour, budget // 8)
        riders_detour = min(detour, needed)
        if identifier == "combined":
            shuttle = min(shuttle, max(0, budget - riders_detour * 8) // 16)
        riders_shuttle = min(shuttle, needed - riders_detour)
        served = min(base, passengers) + riders_detour + riders_shuttle
        options.append(_option(identifier, label, base + detour + shuttle, budget,
                               served_passengers=served, delayed_passengers=passengers - served,
                               detour_passengers=riders_detour, shuttle_passengers=riders_shuttle,
                               incremental_cost=8 * riders_detour + 16 * riders_shuttle))
    return options


def _inventory(inputs):
    result = simulate_versioned(**inputs)
    options = [{
        "id": "no-order", "label": "Keep inventory purchases unchanged", "feasible": True,
        "metrics": {"ordered_lots": 0, "expected_cost": result["baseline"], "modeled_savings": 0},
    }]
    if result["order"]:
        options.append({
            "id": "optimized-order", "label": "Order the proven minimum-cost quantity", "feasible": True,
            "metrics": {"ordered_lots": result["order"], "expected_cost": result["cost"],
                        "modeled_savings": result["savings"]},
        })
    return options


BUDGET_DESCRIPTION = "Whole USD available for new commitments. Existing capacity costs are treated as sunk."

MODELS = (
    Model("shelter-allocation", "Emergency shelter allocation", "natural-hazards", (
        Input("people", "People needing shelter", "people", 360, 0, 100_000, "One civilian household member per bed."),
        Input("existing_beds", "Existing shelter capacity", "beds", 190, 0, 100_000, "Beds available now."),
        Input("reserve_beds", "Reserve shelter capacity", "beds", 100, 0, 100_000, "Additional beds at USD 85 per use."),
        Input("mutual_aid_beds", "Mutual-aid capacity", "beds", 120, 0, 100_000, "Additional beds at USD 110 per use."),
        Input("budget", "Allocation budget", "USD", 15_000, 0, 100_000_000, BUDGET_DESCRIPTION),
    ), (("sheltered_people", "people"), ("unmet_people", "people"), ("incremental_cost", "USD")),
        ("One person uses one mutually exclusive bed.", "The two reserve options have synthetic, linear unit costs.",
         "Real placements need capacity confirmation, accessibility checks and consent."),
        ("Minimize uncovered places before incremental cost.",), ("unmet_people", "incremental_cost"),
        _shelters, ("people", 120)),
    Model("port-congestion", "Port congestion response", "maritime", (
        Input("initial_queue", "Initial queue", "vessels", 32, 0, 100_000, "Vessels already awaiting service."),
        Input("arrivals_per_day", "Arrivals", "vessels/day", 12, 0, 100_000, "Uniform daily new arrivals."),
        Input("base_capacity", "Existing service", "vessels/day", 9, 0, 100_000, "Normal handling limit."),
        Input("extra_capacity", "Additional shift service", "vessels/day", 5, 0, 100_000, "Extra slots, at USD 1,800 per slot-day."),
        Input("divert_per_day", "Divertible arrivals", "vessels/day", 2, 0, 100_000, "At USD 5,000 per incoming vessel diverted."),
        Input("days", "Planning horizon", "days", 7, 1, 90, "Distinct operating days in the model."),
        Input("budget", "Port response budget", "USD", 120_000, 0, 100_000_000, BUDGET_DESCRIPTION),
    ), (("ending_queue", "vessels"), ("modeled_queue_ship_days", "vessel-days"),
        ("processed_vessels", "vessels"), ("diverted_vessels", "vessels"), ("incremental_cost", "USD")),
        ("Daily arrivals enter before service. Only new arrivals may be diverted.",
         "Queue exposure is the sum of end-of-day queue length.", "No vessel-specific costs or slot booking is implied."),
        ("Minimize remaining queue, then aggregate queue exposure, then synthetic spending.",),
        ("ending_queue", "modeled_queue_ship_days", "incremental_cost"), _ports, ("arrivals_per_day", 120)),
    Model("energy-storage-coverage", "Civilian energy storage coverage", "energy", (
        Input("hours", "Planning horizon", "hours", 12, 1, 168, "One-hour service and charging steps."),
        Input("demand", "Civilian demand", "kW", 90, 0, 100_000, "Constant electric demand."),
        Input("initial_charge", "Usable storage", "kWh", 270, 0, 100_000, "Initially full, usable rather than nameplate capacity."),
        Input("grid_supply", "Grid service", "kW", 45, 0, 100_000, "Grid power available directly to the load."),
        Input("recharge_power", "Independent charging supply", "kW", 10, 0, 100_000, "Available to storage, separate from grid service."),
        Input("lease_power", "Temporary supply", "kW", 25, 0, 100_000, "At USD 2 per offered kWh and USD 200 mobilization."),
        Input("budget", "Temporary supply budget", "USD", 1000, 0, 100_000_000, BUDGET_DESCRIPTION),
    ), (("covered_kwh", "kWh"), ("unserved_kwh", "kWh"), ("discharged_kwh", "kWh"),
        ("remaining_storage_kwh", "kWh"), ("incremental_cost", "USD")),
        ("Usable energy excludes conversion losses. Charging is limited by storage headroom.",
         "The independent charging supply is not counted as direct grid service.",
         "Real use requires engineering checks for inverter, backup power and co-location constraints."),
        ("Minimize unserved energy, then modelled additional cost.",),
        ("unserved_kwh", "incremental_cost"), _energy, ("demand", 120)),
    Model("civilian-relief-cargo", "Humanitarian cargo capacity", "civilian-relief-logistics", (
        Input("required_tonnes", "Requested civilian cargo", "metric tonnes", 120, 0, 100_000, "Aggregate food, water and relief cargo demand."),
        Input("trip_capacity", "Usable payload per trip", "metric tonnes/trip", 8, 1, 100_000, "Uniform safe payload within the exercise."),
        Input("local_trips", "Available local trips", "trips", 9, 0, 10_000, "Already scheduled trips."),
        Input("contract_trips", "Contractible trips", "trips", 9, 0, 10_000, "Additional civilian trips cost USD 400 each."),
        Input("budget", "Cargo commitment budget", "USD", 1600, 0, 100_000_000, BUDGET_DESCRIPTION),
    ), (("delivered_tonnes", "metric tonnes"), ("unmet_tonnes", "metric tonnes"),
        ("contracted_trips", "trips"), ("incremental_cost", "USD")),
        ("Trips carry interchangeable civilian relief cargo with no dangerous goods.",
         "Last-trip load may be partial; the whole trip cost remains payable.",
         "This model does not identify real routes, departure times or warehouses."),
        ("Minimize unmet payload, then new trip costs.",),
        ("unmet_tonnes", "incremental_cost"), _relief, ("required_tonnes", 120)),
    Model("transport-disruption", "Passenger transport disruption", "transportation", (
        Input("passengers", "Passenger demand", "people", 820, 0, 100_000, "Unique passengers in the analysis window."),
        Input("base_capacity", "Operating service seats", "seats", 410, 0, 100_000, "Uninterrupted service capacity."),
        Input("detour_capacity", "Detour service seats", "seats", 260, 0, 100_000, "Seats cost USD 8 per boarded passenger."),
        Input("shuttle_capacity", "Supplemental shuttle seats", "seats", 290, 0, 100_000, "Seats cost USD 16 per boarded passenger."),
        Input("budget", "New service budget", "USD", 4200, 0, 100_000_000, BUDGET_DESCRIPTION),
    ), (("served_passengers", "people"), ("delayed_passengers", "people"),
        ("detour_passengers", "people"), ("shuttle_passengers", "people"), ("incremental_cost", "USD")),
        ("Each passenger occupies at most one seat.", "Reported seats are available capacity, not route assurance.",
         "The exercise does not predict actual wait times or service safety."),
        ("Minimize passengers left without seats, then additional cost.",),
        ("delayed_passengers", "incremental_cost"), _transport, ("passengers", 115)),
    Model("manufacturing-inventory", "Manufacturing inventory reference", "manufacturing", (
        Input("days", "Central outage duration", "days", 14, 0, 90, "Central estimate with −3/+3-day stress paths."),
        Input("stock", "Starting inventory", "lots", 600, 0, 100_000, "Interchangeable modeled units."),
        Input("capacity", "Qualified backup capacity", "lots", 800, 0, 100_000, "Upfront order limit."),
    ), (("ordered_lots", "lots"), ("expected_cost", "USD"), ("modeled_savings", "USD")),
        ("The preserved original price, fee, demand, margin and duration weights apply.",
         "Expected cost is missed contribution plus emergency incremental cost.",
         "Actual factory exposure requires separate evidence."),
        ("Minimize exact modeled expected cost over feasible integer releases, then ordered quantity.",),
        ("expected_cost", "ordered_lots"), _inventory, ("days", 120), version="atlas-inventory-1"),
)
REGISTRY = {plugin.id: plugin for plugin in MODELS}


def simulation_catalog():
    """Return disconnected metadata for app or portfolio consumers."""
    return [
        {"id": plugin.id, "label": plugin.label, "domain": plugin.domain, "model_version": plugin.version,
         "inputs": [asdict(parameter) for parameter in plugin.inputs],
         "outcome_metrics": [{"id": key, "unit": unit} for key, unit in plugin.metrics]}
        for plugin in MODELS
    ]


def _model(model_id):
    if not isinstance(model_id, str) or model_id not in REGISTRY:
        raise ValueError("Choose a supported simulation model.")
    return REGISTRY[model_id]


def _inputs(model, values):
    values = {} if values is None else values
    if not isinstance(values, dict) or set(values) - {item.name for item in model.inputs}:
        raise ValueError("Use only the declared simulation inputs.")
    result = {}
    for item in model.inputs:
        value = values.get(item.name, item.default)
        if type(value) is not int or not item.min <= value <= item.max:
            raise ValueError(f"{item.label} must be a whole number between {item.min:,} and {item.max:,}.")
        result[item.name] = value
    return result


def _choose(model, options):
    return min((option for option in options if option["feasible"]),
               key=lambda option: tuple(option["metrics"][key] for key in model.rank),
               default=None)


def simulate(model_id, inputs=None):
    """Run the selected plugin. Results declare the comparison and stress scope."""
    plugin = _model(model_id)
    values = _inputs(plugin, inputs)
    options = plugin.calculate(values)
    best = _choose(plugin, options)
    name, percent = plugin.sensitivity
    bound = next(item.max for item in plugin.inputs if item.name == name)
    high = min(bound, (values[name] * percent + 99) // 100)
    uncertainty = []
    if high != values[name]:
        changed = plugin.calculate(values | {name: high})
        selected = next((item for item in changed if best and item["id"] == best["id"]), None)
        alternative = _choose(plugin, changed)
        uncertainty.append({
            "label": "Illustrative higher-load sensitivity, recalculating each policy", "changed_inputs": {name: high},
            "selected_option": ({"id": selected["id"], "feasible": selected["feasible"],
                                 "metrics": selected["metrics"]} if selected else None),
            "best_modeled_option": alternative["id"] if alternative else None,
            "is_probability_estimate": False,
        })
    status = ("infeasible" if best is None else
              "proven_optimal" if model_id == "manufacturing-inventory" else "best_of_modeled_options")
    return {
        "format": "atlas.simulation.result.v1", "synthetic": True, "model_id": model_id, "model_version": plugin.version,
        "label": plugin.label, "domain": plugin.domain, "inputs": values, "options": options,
        "recommendation": best["id"] if best else None, "status": status,
        "service_goal_met": best["metrics"][plugin.rank[0]] == 0 if best and model_id != "manufacturing-inventory" else None,
        "outcome_metrics": [{"id": key, "unit": unit} for key, unit in plugin.metrics],
        "assumptions": list(plugin.assumptions), "explain": list(plugin.tradeoffs), "uncertainty": uncertainty,
    }


def evaluate_outcome(model_id, selected_option, observations, *, inputs=None):
    """Compare user-labeled measurements with a reproducible recorded scenario."""
    recommendation = simulate(model_id, inputs)
    option = next((item for item in recommendation["options"] if item["id"] == selected_option), None)
    if option is None:
        raise ValueError("Choose an option from the reproducible simulation.")
    if not option["feasible"]:
        raise ValueError("The selected option exceeded the modeled budget.")
    units = {row["id"]: row["unit"] for row in recommendation["outcome_metrics"]}
    if not isinstance(observations, dict) or not observations or set(observations) - set(units):
        raise ValueError("Provide at least one named measurement using declared outcome metrics.")
    comparisons = []
    for field, value in observations.items():
        measure = value if isinstance(value, dict) else {"value": value, "unit": units[field]}
        measured = measure.get("value")
        if (set(measure) != {"value", "unit"} or measure["unit"] != units[field] or
                type(measured) not in (int, float) or not 0 <= measured <= 1_000_000_000 or not isfinite(measured)):
            raise ValueError("Outcome measurements must be bounded, finite, nonnegative and use the declared units.")
        predicted = option["metrics"][field]
        comparisons.append({"metric": field, "unit": units[field], "projected": predicted,
                            "user_observation": measured, "difference": round(measured - predicted, 6)})
    return {"format": "atlas.simulation.outcome.v1", "model_id": model_id, "option_id": selected_option,
            "model_version": recommendation["model_version"], "comparisons": comparisons,
            "projection_classification": "synthetic", "observation_classification": "unverified-user-provided"}
