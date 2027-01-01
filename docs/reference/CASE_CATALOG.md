# Reference case catalog

The case catalog supports bounded replays of specific incidents with dated evidence and optional synthetic comparisons. The World workspace has its own multi-domain registry and replay clock. Reference cases and World events can cite the same publication. Each opens with its own record set and cutoff. [Global source registry](WORLD_SOURCES.md)

| Case | Source-backed chronology | Scenario |
| --- | --- | --- |
| Suez Canal blockage, 2021 | The IMO closure statement, the insurer's dated refloat, and restored two-way navigation appear in separate steps. | Compare waiting and rerouting. A later counterfactual uses the elapsed time from the planning checkpoint through the reported refloat. |
| Panama Canal drought, 2023–24 | The October advisory's planned 20 daily bookings, the revised 24-daily-transit plan, and a later report of the operating schedule become available in order. | Compare waiting and rerouting using fictional delay, costs, cash budget and timing. |
| Renesas Naka factory fire, 2021 | The initial fire notice, the 88% end-May capacity report and the November full-production disclosure become available in order. The first day of full recovery remains unknown. | Illustrative inventory and procurement comparison. |
| Taiwan Hualien earthquake, 2024 | The mainshock, release-era origin, later origin revision, and TSMC disclosure have distinct availability times. | Manufacturing reference workflow with fictional inventory, suppliers, price and decision records. |
| Renesas Naka recovery after the 2011 Tohoku earthquake | Dated issuer updates follow recovery from the March earthquake. | Read historical reports across replay checkpoints. |

The routing model compares total modeled costs subject to a cash budget. The outcome panel describes only the public record available at the selected cutoff. In particular, Suez reopening and the Panama operating schedule describe the waterway. Individual shipment delays or customer costs require separate evidence. [Case sources](DATA_SOURCES.md#v2-public-case-packages)

## Use a local package in the catalog

The app provides `/cases`, and the CLI lists the same built-in cases. A local package is bounded UTF-8 JSON using `atlas.case-package.v1`. Use a distinct case ID, ISO timestamps with time zones, stable entity and evidence IDs, one or more dated checkpoints, and evidence IDs on each relationship. Model inputs must follow the declared model's units. The shipped JSON packages provide complete examples. Locally installed evidence is labeled unverified from upload through replay. [Suez package](../../fixtures/public_cases/suez-2021.json) · [Panama package](../../fixtures/public_cases/panama-drought-2023.json)

```sh
python3 src/case_catalog.py
python3 src/case_catalog.py --case suez-2021 --cutoff closure
python3 src/case_catalog.py --import-file /path/to/local-case.json
```

Use `--directory` to select an isolated case directory. The default path is `.atlas/case-data/cases`. The catalog supports the two-option routing comparison, the reference inventory model, and observation-only packages.
