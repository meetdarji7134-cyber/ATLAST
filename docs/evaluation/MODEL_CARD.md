# ATLAS V3 model card

ATLAS uses versioned deterministic models to compare synthetic alternatives. It shows the assumed inputs, modeled effects, limits and evidence available to the analyst at a replay cutoff. The Analyst interprets prose and retrieves public records. Scenario code performs calculations and stores their declared assumptions when a person submits a proposal.

## Model catalog

| Model | Objective and input scope |
| --- | --- |
| Shelter allocation | Minimize unmet shelter places, then new cost. Uses person and bed counts, reserve and mutual-aid limits, and a USD budget. |
| Port congestion | Minimize end queue, then modeled queue-days and spending. Compares normal and additional handling, diversion, and their combination over explicit days. |
| Energy storage coverage | Minimize unserved kWh, then cost. Uses load, grid supply, storage, charging, temporary supply and the modeled horizon. |
| Civilian relief cargo | Minimize unmet tonnes, then cost. Trip capacity, available trips and budget constrain delivered tonnage. |
| Passenger transport | Minimize unmet seats, then cost. Compares existing service, detours, shuttles and combined capacity. |
| Manufacturing inventory | Minimize expected shortage, expedite and setup cost over bounded integer lots. Uses outage duration, on-hand lots, cap and a versioned cost model. |

Each model declares units, bounds, candidate policies, a recommendation rule and measurable outcome fields. The exact claim applies to the candidate policies or integer domain documented for that model. Higher-load sensitivity reruns the installed calculator with an explicitly changed input. It provides a comparison under stress. [Model contracts and default outputs](../reference/WORLD_SIMULATIONS.md)

## Numerical interpretation

The Analyst binds an explicit value to its model field, preserves a recognized zero, converts supported units exactly and marks the origin of each value as explicit, derived, prior, exercise default or model default. An ambiguity, a conflicting quantity, an unsupported unit or an out-of-bounds value may require clarification. Explicit and derived values are visible in the editable preview.

Asking about 90 people who need shelter, 35 existing beds and a zero incremental budget binds all three values and yields **55 unmet shelter places**. On the frozen evaluation, V3 matched 22 of 24 requested natural-language outcomes and all 24 typed simulation outcomes. Its independent input challenge preserved all 43 explicit values on 14 answerable prompts and abstained on all six counterexamples. These counts describe the evaluation sets. [Method, limits and fixtures](AI_EVALUATION.md)

## Manufacturing benchmark and financial method

The original fictional case uses 600 on-hand lots, USD 200 contribution per missed lot, USD 70 expedite premium, USD 26,000 setup and 100 lots/day of demand. Three equally spaced disruption scenarios use 25% / 50% / 25% weights around the central duration. For each possible order, the objective combines modeled missed contribution, procurement premium and setup. It uses integer-cent arithmetic and an explicit tie-break.

Both `engine.simulate` and `finance.simulate_versioned` reproduced these outputs in V3.

| Duration | Backup cap | Recommended order | Expected cost without order | Expected cost with plan | Expected savings |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 14 days | 800 lots | 800 lots | $160,000 | $97,000 | $63,000 |
| 6 days | 800 lots | 0 lots | $15,000 | $15,000 | $0 |
| 14 days | 400 lots | 400 lots | $160,000 | $134,000 | $26,000 |

The original integer optimization evaluates zero, the first positive order, the capacity ceiling and each clipped shortage breakpoint. Its expected cost is piecewise linear between breakpoints. In the more detailed manufacturing release model, discrete order commitments, supplier qualification, arrival timing, budget and customer priority alter the comparison. The app enumerates the declared lot grid, caps oversized searches and exposes the exact rational expected value for supported grids.

Cost terms separate operating contribution foregone from cash paid for purchase, freight and setup. The budget constrains purchasing cash. Expected risk uses the stated weights, and seeded Monte Carlo shows sampled dispersion without changing the exact objective. Supplier and demand inputs are fictional. The numerical outputs have no live supplier confirmation or field calibration. [Financial audit, reproducibility and solver comparison](FINANCIAL_VALIDATION.md)

## Verification

```sh
python3 -B -m unittest -q tests.test_engine tests.test_finance tests.test_stress tests.test_patch tests.test_world_simulations tests.test_world tests.test_world_audit
```

This focused V3 check passed 40 tests covering inherited numerical behavior, exact allocation and stress paths, argument guards, temporal evidence, decision authority and recorded outcomes.
