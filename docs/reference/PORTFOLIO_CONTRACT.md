# Portfolio data contract

`atlas.portfolio.v1` defines a static, read-only JSON directory. The current release includes one export under `portfolio-data/`. To reproduce it or validate a copy:

```sh
python3 -B -m scripts.portfolio_export --output /tmp/atlas-portfolio-data
python3 -B -m scripts.portfolio_export --verify portfolio-data
```

The exporter only reads the bundled fixtures and evaluator summary. It creates a fresh disposable SQLite database, builds the payloads, validates them, and atomically renames the completed directory into place. The destination must be new. Each payload is UTF-8 JSON with stable keys and a final newline. `manifest.json` records exact byte counts and SHA-256 digests for the nine named payloads.

| Payload | Shape and consumer join |
| --- | --- |
| `capabilities.json` | Object with `primary_case`, workflow names and analyst/runtime descriptions. |
| `cases.json` | Array keyed by `id`, with title, classification and dated checkpoints. |
| `evidence.json` | Array keyed by scoped `id` in the form `case_id/record_id`, with source, cutoff fields, classification and content digest. |
| `scenarios.json` | Array with case, cutoff, model version, assumptions, model outputs, and optional event or approval eligibility. |
| `analyst-examples.json` | Array with case, cutoff, question, answer and status, scoped evidence references, calculation trace, assumptions, confidence, classification, model version and limitations. Non-applicable trace or model fields can be null. |
| `relationships.json` | Array with case, cutoff, relationship ID, two endpoints, classification and one scoped evidence reference per row. Use case, cutoff, ID and evidence ref as the composite key. |
| `historical-results.json` | Array with case, cutoff, outcome data and scoped evidence references. |
| `evaluation-summary.json` | Object with availability, scoped aggregate metrics and scoring metadata. |
| `model-metadata.json` | Object with model versions, public plug-in schemas, units and deterministic method metadata. |

The contract checker rejects modified bytes, duplicate evidence IDs, cross-case citations and citations published after the example cutoff. It does not read operator databases, provider caches, model weights, or installed case packages. The presentation source is outside this export surface.

V3 adds scoped city and country examples, their admitted source references, and aggregate evaluator results. The public dataset excludes timing and local machine metadata, operator caches and external model artifacts. The manifest still covers the same nine payloads and preserves the `atlas.portfolio.v1` format.
