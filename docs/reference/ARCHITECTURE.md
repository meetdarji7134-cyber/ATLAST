# ATLAS V3 architecture

ATLAS runs a native browser workbench against a Python standard-library HTTP server on loopback. The application starts from a dated public replay and synthetic exercises. SQLite holds the global registry and exercise decisions. Source adapters refresh separately, with explicit commands. An analyst can study the bundled evidence and run the models offline.

```mermaid
flowchart LR
    P[Published fixtures] --> R[Cutoff-scoped evidence]
    G[Global provider adapters] --> C[Local source caches]
    C --> X[Explicit World import]
    X --> DB[(SQLite World registry)]
    DB --> R
    C --> L[Location briefings]
    P --> L
    R --> W[V3 workbench]
    L --> W
    R --> A[Read-only Analyst]
    L --> A
    A --> T[Typed input preview]
    T --> M[Deterministic simulation]
    W --> M
    M --> D[Proposal]
    D --> V[Human review]
    V --> O[Later exercise outcome]
    D --> DB
    V --> DB
    O --> DB
```

## Components and interfaces

| Component | Responsibility |
| --- | --- |
| Browser workbench | `static/v3-workbench.html`, `static/v3-workbench.js` and `static/v3-views.js` share one selection and replay state across the globe, locations, feed, entities, graph, investigations, scenarios, decisions and source health. The UI displays server results and submits typed input. Native ES modules and CSS support local startup without a frontend build or runtime dependency. |
| Geography | `static/v3-map.js` renders a WebGL globe with bundled Natural Earth shapes, a flat map, keyboard navigation, zoom-dependent labels and clustering. Selectable markers lead to records or location briefings. Geometry and labels support geographic screening and coarse orientation. [Map sources and verification](MAP_GEOGRAPHY.md) |
| Global evidence | `world.py` and `world_schema.sql` maintain stable identifiers, evidence-linked relationships, verification and temporal bounds. Bundled data provides 22 replay events across ten domains. The existing Store migrations, model calculators and decision tables are reused. |
| Location evidence | `location_intelligence.py` combines the dated public fixture, eligible public registry events and optional cached forecasts or reference rates. It covers Lisbon, Porto, Faro, Rotterdam, Amsterdam and Eindhoven. Records retain their original city, airport, port, operator-network, regional, national or euro-area scope. |
| Analyst | `world_analyst.py` and `scenario_interpretation.py` bind visible subjects and schema-defined numerical inputs. The location Analyst uses its scoped briefing. Resolved scenario inputs appear with their provenance before the user applies or edits them. Lexical retrieval is the default, with an optional local ranker. [AI evaluation](../evaluation/AI_EVALUATION.md) |
| Source intake | `source_cache.py`, `world_ingest.py` and `location_sources.py` keep provider receipts and refresh state. USGS, EONET and NOAA/NWS snapshots can be imported to the global registry. The location workbench reads the Open-Meteo and ECB caches directly. [Source policies](DATA_SOURCES.md) |
| Simulation and review | `world_simulations.py` exposes six bounded deterministic models with named units, feasible alternatives and outcome metrics. `world.py` appends proposals, reviews and later synthetic outcomes to SQLite. The manufacturing reference retains the original single-supplier and structured financial calculators. [Model card](../evaluation/MODEL_CARD.md) |

The V3 workbench opens at `/` and also has a `/workbench` URL. The compatibility workspace remains at `/world`. Its World snapshot, model and Analyst endpoints retain the `/api/world` prefix. V3 pages additionally use `/api/locations`, `/api/locations/briefing`, `/api/locations/analyst` and `/api/v3/source-health`. The synthetic manufacturing reference and case catalog remain separate workspaces. The public portfolio retains its source files and reads exported fixtures through a separate documented format. [Portfolio export](PORTFOLIO_CONTRACT.md)

## Replay and attribution

- Record time, effective time and knowledge time serve different purposes. `observed_at` represents the event or observation, effective bounds control when a record applies, and `available_at` gates visibility. For refreshes, local receipt constrains the earliest availability. A forecast may describe a later date if its issuance was already known.
- The global snapshot checks local digests, applies access and availability gates and versions corrections. An edge requires both endpoints and its evidence in scope. Location retrieval applies equivalent availability and place gates to its publication and cache records. Publisher and transport reporting boundaries survive display, search and interpretation.
- A follow-up can carry forward admitted evidence and values in the same investigation scope. An earlier question rebuilds the earlier view. A later evidence request requires an explicit cutoff change. The browser can step the timeline, but the server applies the visibility gate.
- Testing a measurement discrepancy requires comparable units, scopes and periods. A nearby point, a dated schedule and an observed outcome describe different evidence types.

## Decisions and integrity

A scenario is computed from bounded whole-number values and an installed model. The analyst's preview can fill the form. The calculation and its model version, proof set and rationale become a proposal only on deliberate submission. An identical request key is idempotent.

The reviewer can accept, reject or record a comparison. Acceptance checks captured evidence and the reproduced installed model result. A transaction permits one active accepted proposal per logical event and model. A replacement can supersede it. A later outcome uses the active proposal and the model's declared observation horizon and unit when applicable. Replay shows only review and outcome records available by its cutoff.

The server checks its loopback host, request origin and mutation token. SQLite constraints protect the local history and digests verify consistency with captured data. The reviewer persona demonstrates a workflow inside a local process. [Deployment and trust boundaries](LIMITATIONS.md)
