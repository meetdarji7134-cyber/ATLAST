# ATLAS bug register

These defects were reproduced in local disposable databases or focused calculator cases. The regression column identifies the check for each correction.

## Global platform

| Defect | Reproduction | Correction and regression |
| --- | --- | --- |
| Corrected event could create a second active authorization | Accept a shelter proposal, replace the source event with a corrected event ID, then accept an independent proposal for the corrected event. Both authorizations were active because scope used the latest raw event ID. | Resolve scope through the logical event correction chain and validate replacement ancestry in the review transaction. The updated test rejects the independent proposal with HTTP-equivalent status 409 and permits a linked replacement. [Review regression](../../tests/test_world.py) |
| Outcome accepted before the modeled horizon | Authorize a 12-hour energy scenario and enter an outcome one second after the review cutoff. The earlier gate required only a later timestamp. | Require a later current authorization and the declared hour or day horizon where present. The test checks the time boundary and concurrent review behavior. [Outcome and review regressions](../../tests/test_world.py) |
| Invalid event model declaration survived import | Register a copy of a synthetic event with `scenario_models: 1`. The package saved and scenario lookup subsequently failed with a type error. | Validate the model list during registry import. The independent check confirms a malformed package returns 400 and leaves no event to propose against. [Registry validation](../../src/world.py) |
| Evidence changed while a proposal was pending | Propose the bundled shelter action, then import a correction to its attached assumptions before review. An acceptance based on the stale proposal would rely on evidence unavailable at that cutoff. | Capture the attached proof digests and check them against the review snapshot. The test confirms that review rejects the stale proposal and that rewind preserves its original record. [Evidence audit](../../tests/test_world_audit.py) |
| A stored result could appear valid after its digest was recomputed | Change a saved shelter result and compute a matching new digest. The envelope alone cannot establish that the stored number follows from its inputs. | Check the saved model identity and recompute under the installed captured model version. The test rejects the altered result even with a matching digest. [Result audit](../../tests/test_world_audit.py) |

The ledger audit also verifies identical proposal requests return one record, restricted proof stays out of the saved public evidence set, competing review attempts produce one authority, and replay excludes records that were unavailable or outside their validity interval. [Ledger tests](../../tests/test_world.py) · [Independent audit tests](../../tests/test_world_audit.py) · [Fixture replay tests](../../tests/test_world_fixture.py) · [Ingestion replay tests](../../tests/test_world_ingest.py)

## Manufacturing reference

| Defect | Correction and regression |
| --- | --- |
| Competing plans could both appear operationally approved. | Scenario disposition and operational authority are separate. The inherited integrity tests check concurrent review, scenario-only replacement and cutoff rewind. [Review integrity](../../tests/test_v1_integrity.py) |
| Manually supplied priority strings could act as true flags, and an impossible minimum supplier order could hit the search bound. | Enforce typed priority input and evaluate lane feasibility before enumeration. Supplier identifiers provide a stable tie break. [Finance and stress regressions](../../tests/test_stress.py) |
| A saved model could ignore imported inventory quantities or display the wrong historical evidence. | Bind validated inputs to cutoff-scoped inventory, preserve the captured evidence and verify model reproduction on read. [Inventory regressions](../../tests/test_inventory.py) · [Snapshot integrity](../../tests/test_v1_integrity.py) |
| Isolated cases could inherit unrelated dependencies during replay. | Apply case and temporal scope to records and relationships. The regressions include unrelated synthetic cases, relationship validity and rollback on failed migration. [Core audit](../../tests/test_core_audit.py) |

Open product and deployment boundaries are tracked in [Limitations](../reference/LIMITATIONS.md). Test run details are in the [release test report](TEST_REPORT.md).

## Confirmed and corrected in V3

| Finding | Correction and evidence |
| --- | --- |
| A spoken zero budget fell through to the model or exercise default. | The structured parser binds zero as an explicit value. The frozen shelter reproduction now uses budget 0 with 90 people and 35 beds, returning 55 unmet places. The editable form carries the same values. |
| Phrase parsing confused unit names and nearby digits, and a follow-up could forget established assumptions. | Quantity bindings use field boundaries, units, typed defaults and previous-turn provenance. Ambiguous values are rejected before the solver runs. The separate challenge preserved 43/43 supplied values and abstained on all six counterexamples on the final run. |
| Chile, Suez and Panama evidence requests abstained despite admitted publications. | Added scoped comparisons and dated attribution. The immutable benchmark improved from 73/76 to 76/76 evidence matches. |
| A failed rewind retained reports and location data from the previous cutoff. | Clear scoped cards, map markers, briefing, Analyst results and future density immediately. Restore only data from the completed request and expose persistent retry after failure. Tested with delayed requests and a forced 503. |
| Region and domain filters left timeline counts from the full registry and lost keyboard focus. | Bins now use scoped events. Re-rendering returns focus to the active control. |
| Map controls and overlays competed at small widths, and a country marker used city zoom. | Separated toolbar, focus label, legend and coordinates. Country and city selections now use their distinct zoom levels. Chrome verified desktop and mobile. |
| A legacy transport banner could obscure scope or data availability. | Location comparisons show each record's geography, units, source and period. Unavailable groups remain explicit and forecasts carry acquisition state. |

[Browser and engineering checks](TEST_REPORT.md) · [Remaining limits](../reference/LIMITATIONS.md)
