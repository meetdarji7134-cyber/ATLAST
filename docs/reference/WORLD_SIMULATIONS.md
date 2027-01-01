# Domain simulation registry

The intelligence core has six registered, read-only simulation plugins in `world_simulations.py`. The registry supplies validation, input labels, units, defaults, scenario alternatives, assumptions, selected results and outcome metrics to the app. An investigation or numeric stress test does not record or authorize an operational decision.

## Python contract

- `simulation_catalog()` returns plain metadata records. Each model has `id`, `label`, `domain`, `model_version`, `inputs` and `outcome_metrics`. Input descriptions include the unit and allowed integer range.
- `simulate(model_id, inputs=None)` accepts partial input overrides and rejects unknown inputs, booleans, fractional amounts, and out-of-range values. The `atlas.simulation.result.v1` record emits normalized inputs, feasible and infeasible options, a recommendation ID or null, status, and a deterministic higher-load sensitivity. Budget feasibility and meeting the modeled service goal are separate fields.
- `evaluate_outcome(model_id, option_id, observations, inputs=None)` recalculates the option using the supplied inputs. It accepts only declared metrics and units. An observation may use the declared default unit or an explicit `{"value": 12, "unit": "people"}` envelope. The comparison distinguishes its synthetic projection from unverified user-provided measurements.

The six models are declared in application code. Uploaded records supply data, with no executable simulation logic. This protects the trusted calculator boundary and keeps adding a reviewable domain model straightforward.

| Simulation | Domain | Alternatives and selection | Default exercise result |
|---|---|---|---|
| `shelter-allocation` | Natural hazards | Existing beds, reserve, mutual aid or budget-limited combination. Minimize people without beds, then new spending. | 349 people housed, 11 unmet, USD 14,990. |
| `port-congestion` | Maritime | Normal shifts, additional handling, incoming-vessel diversion or both. Minimize end queue, then model queue-days and spending. | Additional shift, 18 vessels in the end queue, USD 63,000. |
| `energy-storage-coverage` | Energy | Existing service and storage, or add temporary supply. Minimize unserved kWh, then expense. | Temporary supply, 1,080 kWh served with no modeled shortage, USD 800. |
| `civilian-relief-cargo` | Civilian relief logistics | Local fleet, contracted trips, or contracted trips within budget. Minimize undelivered tonnes, then expense. | 104 metric tonnes delivered, 16 unmet, USD 1,600. |
| `transport-disruption` | Transportation | Operating service, detour, shuttle or budget-limited combination. Minimize passengers without seats, then expense. | 802 passengers served, 18 delayed, USD 4,192. |
| `manufacturing-inventory` | Manufacturing reference | No order versus the exact original integer-lot optimum. | 800 lots, USD 97,000 expected cost and USD 63,000 modeled savings. |

The registry’s synthetic case exercises may override these model defaults. Tests confirm that all six bundled scenario records resolve to the right domain and validate against their registered model. Fixture case records are distinct from public event evidence.

## Guarantees and limits

`best_of_modeled_options` selects the highest-ranked policy from the explicitly enumerated alternatives. It does not assert a universal policy optimum. `proven_optimal` applies here only to the original manufacturing release, solved over its stated integer domain. The higher-load run is an illustrative sensitivity. It recalculates the same policy definitions against a specified higher input rather than assigning a probability or holding a variable policy’s quantities fixed.

The models preserve their respective conservation rules for shelter places, vessel queues, energy, mass and passengers. They use transparent budget and capacity conventions. Real locations, operating decisions, emergency logistics, physical safety and realized financial impacts still require independent evidence and qualified human review. An imported exercise is not a factual claim about the public event displayed beside it.

```sh
python3 -B -m unittest -v tests.test_world_simulations
```

This suite checks the registry contract, hand-derived cases, 60 generated flow-conservation and feasibility probes, outcome labels and unit safety, plus integration with all six bundled synthetic case inputs.
