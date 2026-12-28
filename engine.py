"""Synthetic single-product planning model. No live orders or company data.

One lot is an interchangeable unit of semiconductor inventory. An alternate
source delivers q lots immediately. Unused lots retain normal inventory value,
but the expedite premium is nonrefundable. Unfilled demand is lost, not delayed.
A stockout costs forgone contribution, not gross revenue. Fixed and variable
costs are incremental USD. No discounting, safety stock or replenishment during
the outage. Scenario weights are illustrative, not calibrated probabilities.
"""

DEMAND = 100  # lots/day
MARGIN = 200  # USD/lot
PREMIUM = 70  # USD/lot expedited
FIXED = 26000  # USD per nonempty emergency order


def simulate(days=14, stock=600, capacity=800):
    """Minimize expected incremental cost, breaking ties toward smaller orders.

    break_even is the deterministic order size at which the fee is covered
    assuming all ordered lots are needed. It is not a stochastic decision rule.
    The central duration may be zero, in which case the adverse case is 3 days.
    """
    for name, value, upper in (("days", days, 90), ("stock", stock, 100000),
                               ("capacity", capacity, 100000)):
        if type(value) is not int or not 0 <= value <= upper:
            raise ValueError(f"{name} must be an integer in [0, {upper}]")

    cases = []
    for duration, weight in ((max(0, days - 3), 1), (days, 2), (days + 3, 1)):
        gap = max(0, duration * DEMAND - stock)
        cases.append(dict(days=duration, weight=weight / 4, shortage=gap,
                          baseline=gap * MARGIN))

    def loss(q, case):
        return (FIXED if q else 0) + PREMIUM * q + MARGIN * max(0, case["shortage"] - q)

    def expected(q):
        # Quarter weights and whole dollars are exact within our input range.
        return sum(c["weight"] * loss(q, c) for c in cases)

    # For q >= 1 the objective is affine between successive shortage levels.
    # Integer breakpoints, domain endpoints and zero suffice even with a setup fee.
    candidates = {0, min(1, capacity), capacity}
    candidates.update(min(capacity, c["shortage"]) for c in cases)
    order = min(candidates, key=lambda q: (expected(q), q))
    for case in cases:
        case["cost"] = loss(order, case)
    baseline, cost = expected(0), expected(order)
    return dict(days=days, stock=stock, capacity=capacity, shortage=cases[1]["shortage"],
                order=order, cost=cost, baseline=baseline, savings=baseline - cost,
                break_even=(FIXED + MARGIN - PREMIUM - 1) // (MARGIN - PREMIUM),
                scenarios=cases, assumptions=dict(demand=DEMAND, margin=MARGIN,
                                                   premium=PREMIUM, fixed=FIXED))
