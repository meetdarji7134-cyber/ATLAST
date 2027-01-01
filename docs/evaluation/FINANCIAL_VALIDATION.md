# V2 Financial validation

The original inventory optimizer remains available and its economics are unchanged. V2 adds a separate stress path for multiple facility and product lanes with shared procurement constraints. All quantities and losses below are modeled.

## Baseline and audit

| Days | Starting lots | Backup cap | Recommended lots | Cost without an order | Cost with plan | Modeled savings |
|---:|---:|---:|---:|---:|---:|---:|
| 14 | 600 | 800 | 800 | $160,000 | $97,000 | $63,000 |
| 6 | 600 | 800 | 0 | $15,000 | $15,000 | $0 |
| 14 | 600 | 400 | 400 | $160,000 | $134,000 | $26,000 |

ATLAS 1.2 returned all three rows before changes. The new focused tests retain the supplier-iterator and duplicate-customer regressions delivered in `test_patch.py` and reproduce the original optimum with `simulate_versioned`.

| Finding | Evidence from ATLAS 1.2 | V2 response |
|---|---|---|
| Medium, invalid priority input | `optimize(policy, prioritize="false")` accepted a nonempty string and evaluated a priority allocation. | The public solver requires an explicit boolean and rejects invalid allowlist containers. |
| Medium, impossible commitment misclassified | With two 1,000-lot vendor offers, a 1,000-lot total cap and a 1,001-lot minimum, the solver raised the 120,000-allocation search-limit error. | The solver returns `infeasible` before generating a search grid when the minimum exceeds eligible capacity or the cap. |
| Medium, input-order-dependent supplier tie | Equivalent vendor quotes A and B gave the same cost and quantity but chose opposite vendors when the tuple order was reversed. | Exact ties use supplier IDs in a canonical order. Original objective and quantity tie-breaks are preserved. |
| Low, unclear sensitivity scope | The Lab could evaluate custom duration weights while its threshold still came from the recorded single-supplier weights. | The response labels the original sensitivity calculation’s scope. V2 stress outputs label their separate forecast and model explicitly. |

## V2 stress model

Run `python3 -B src/stress.py --network fixtures/stress-network-synthetic.json` for a two-facility, two-product example. Run `python3 -B src/stress.py --demand-percent 20` for an original-style demand counterfactual with a simultaneous comparison under the joint model.

- The network model uses integer USD cents, integer lots and positive outcome weights summing to 10,000 basis points. The request declares one lane per facility and product pair. Commitments have globally unique IDs and a supplier can supply a lane only once in the quote grid.
- A release is chosen before any outcome is known. Qualification, per-quote release multiples, per-supplier lot limits, the total commitment bound and one upfront full-invoice reserve bound all apply. A supplier setup fee is charged once for all of its committed lanes.
- Each outcome sets lane disruption duration, day-indexed demand multipliers, regional recovery and quote-specific arrivals. Day zero is the start of the incident. Demand multipliers use nearest-lot rounding, partial shipments and recovery use floor quantity. Both the delivered amount and arrival day may vary jointly between outcomes. A shared shipping delay can therefore affect several sites in the same outcome.
- Allocation uses same-day normal recovery first, then existing stock, then emergency stock. Within a lane, lots serve higher contribution commitments first and are counted once. Unfilled daily demand expires. There are no backorders or cross-product substitutions. Unused or late delivered emergency inventory has a fixed carry horizon.
- Expected incremental cost includes foregone contribution, nonrefundable supplier setup, per-received-unit premium and freight, and carrying charges. The invoice cash ceiling includes all commitments at quoted acquisition and freight. Realized cash within each hypothetical outcome is projected from received units and setup, including units arriving after the disruption window. Revenue exposure describes the same missed lots and stays separate from contribution. Neither modeled savings nor receipt estimates are recorded as actual results.
- Possible reversals compare the fixed recommended plan against no order in each supplied joint outcome. Seeded draws estimate the distribution of that fixed plan; exact optimization uses the enumerated weights. The reported modeled optimum is conditional on the declared grid and its assumptions.

The supplied network fixture has 648 candidate release vectors. Its exact solution commits eight lots across the two facilities for $36.60 expected incremental cost, versus $63.00 with no order. Those small values make the fixture easy to inspect by hand. Exact search limits are 120,000 grid combinations, 3,000,000 estimated work units and 100,000 per-lane scenario impacts. A problem above a limit returns `search_limit` and a modeled no-order baseline, with no recommendation. Widen release increments or reduce quote combinations before retrying.

The `atlas.finance.stress.v1` response retains the original calculation under `reference`. A simple demand or duration change uses `projection`. A modeled supplier failure, recovery or uncertain lead time instead depends on the distinct `stress_plan`. Under original terms, adding 20% demand produces an 800-lot projection and $74,000 modeled savings. Ten extra outage days produce an 800-lot projection and $78,000 modeled savings. When Harbor Alternate fails, the separate joint model recommends 775 lots from the remaining qualified supplier. If both qualified backups fail it recommends zero.

### Prepare an unseen test case

Copy the supplied local JSON and give each lane a unique facility and product ID. Define exact offer currencies and integer unit economics, group all outcomes that may occur together and include each lane and quote in every outcome. Each lane’s demand steps must start on day zero. Use `fill_bps=0` for an unavailable receipt in a particular outcome or `qualified=false` to exclude an offer from every commitment. The validator rejects duplicate JSON keys, duplicate scopes and commitment IDs, incompatible units, incomplete settlement schedules and out-of-range values.

## Checks and performance

The focused finance suite passed 22 tests. The original test code includes 100 reference-calculator comparisons and 120 independent bounded allocation cases. V2 adds 60 independently enumerated one-day shared-network cases, with two outcome weights and varied qualifications, fill rates, cash limits and release sizes. It also checks correlated delays, recovery, variable demand, inactive suppliers, typed input rejection and solver limits.

On Darwin arm64 with Python 3.14.0, each built-in stress timing used 10 warmups and 100 timed calls with 512 draws. These measurements include scenario construction and output assembly. [Raw stress timing](../../evaluation/financial-stress-runtime.json)

| Call | p50 | p95 |
|---|---:|---:|
| Default comparison | 11.855 ms | 12.589 ms |
| Correlated backup lead risk, 50% recovery | 22.137 ms | 43.630 ms |

The timed process peaked at 25.80 MiB RSS. It did not include HTTP, browser or model-serving processes.

## Optional native CP-SAT experiment

Google OR-Tools offers integer CP-SAT and related optimization tools. The tested `9.15.6755` package has a native macOS arm64 wheel and Apache 2.0 license. Its separately installed environment occupied about 204 MiB including Python package dependencies and setup tooling. [Official releases](https://github.com/google/or-tools/releases) · [PyPI wheels and license](https://pypi.org/project/ortools/)

The experiment formulates a shared supplier/cash optimization independently with CP-SAT. Its overlap is one day, fixed demand, one commitment group per lane, no carrying and full-or-zero same-day arrivals. On 100 generated cases both implementations agreed on 75 feasible optima, including exact objective and the minimum ordered quantity under an objective tie, and 25 infeasible cases. Main-run solve-plus-build p50 was 0.247 ms for CP-SAT and 0.097 ms for the built-in enumeration. In a four-lane, twelve-quote case outside the grid bound, CP-SAT returned an optimum of 969 lots in 4.029 ms. The repeat run measured 4.141 ms on that large case. Both runs attained about 106 MiB peak RSS, and library imports took about 6.98 s on first run and 0.35 s on repeat. [Original results](../../evaluation/financial-ortools.json) · [Repeat results](../../evaluation/financial-ortools-repeat.json)

No CP-SAT dependency was added to the application. The experiment does not establish equivalence for multi-day allocation, carrying cost or arbitrary fractional risk. Keep the exact grid path for covered operations. Reconsider CP-SAT after validating those extensions and benchmarking the target problem sizes.

```sh
python3 -B -m unittest tests.test_engine tests.test_finance tests.test_patch tests.test_stress
python3 -B src/stress.py --network fixtures/stress-network-synthetic.json
python3 -m venv .venv-ortools
.venv-ortools/bin/python -m pip install --only-binary=:all: -r requirements-ortools-experiment.lock
.venv-ortools/bin/python -B -m scripts.evaluate_ortools --samples 100
```

The exact OS and dependency measurements apply to the tested hardware and lockfile. Use derived results as scenario inputs. The laboratory model uses no real supplier quotes, financing agreements, foreign exchange conversion or audited historical loss data.

## Evaluation labels

`fixtures/eval_finance_v2.json` contains 33 labeled finance and scope prompts (12 developer, 21 holdout), including 10 expected abstentions. It was frozen before inspecting analyst scores. Its SHA-256 is `c2a0b7ad0613c0d8998966522824487335a1615ea458861283b567c60fb2d1b4`. The author checked single-supplier values by enumerating the integer quantity range with rational scenario weights and checked the joint counterfactuals against the recorded stress assumptions. A gold financial result is a model expectation. It does not justify accepting fabricated company or supplier claims.
