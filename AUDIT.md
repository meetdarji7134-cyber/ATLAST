# ATLAS design review · 26 December 2026

## Decision

Build one workflow for an operations analyst deciding whether to buy emergency semiconductor inventory. Use an independent implementation. Treat OSIRIS as a reference for how to explore many layers while keeping the first screen responsive. A map earns its place when clicking an affected site changes the evidence, the assumptions or the proposed action.

## What the public source establishes

This review covered selected sections of the [OSIRIS main page](https://raw.githubusercontent.com/simplifaisoul/osiris/master/src/app/page.tsx) and [license](https://github.com/simplifaisoul/osiris/blob/master/LICENSE). The branch is mutable. The retrieved page had 2,378 lines. No pinned checkout, lockfile audit, local build, full API review or runtime profiling was completed here. The author's priorities below are interpretations of code and comments.

| Source location | Observation | Implication for ATLAS |
|---|---|---|
| [Lines 27–35](https://github.com/simplifaisoul/osiris/blob/master/src/app/page.tsx#L27-L35) | Next.js loads map and panel modules dynamically and disables server rendering on the map. | Mount the map on demand. Keep the evidence and numeric results usable without tiles or WebGL. |
| [Lines 1012–1036](https://github.com/simplifaisoul/osiris/blob/master/src/app/page.tsx#L1012-L1036) | Fetches can skip hidden tabs, bypass the browser cache, merge transformed JSON into a ref and increment a render version. Any success can set a shared connected flag. A non-OK status returns false without setting an error there. | Track each source separately. Force one feed to return 503 while a second succeeds. The failed feed must retain its own warning and last-good timestamp. |
| [Lines 1037–1048](https://github.com/simplifaisoul/osiris/blob/master/src/app/page.tsx#L1037-L1048) | The browser reads [USGS GeoJSON](https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson) alongside application news and weather endpoints. Missing coordinate components can become zero. | Validate longitude then latitude, ranges, finite numeric values and geometry type. Preserve valid zeros. Exclude invalid points from spatial joins and log the cause. |
| [Lines 1049–1059](https://github.com/simplifaisoul/osiris/blob/master/src/app/page.tsx#L1049-L1059) | Market loading retries an empty result up to three times at 15-second intervals to avoid a blank panel. | Define empty semantics per source. A valid empty earthquake list may be meaningful. Bound retries and expose stale data. |

These observations suggest a priority on quick first use and resilient visual exploration. A shared connection flag alone cannot tell a planner whether a specific recommendation is supported. Missing evidence must not silently become operational certainty.

## Before importing code

1. In a separate directory clone [upstream](https://github.com/simplifaisoul/osiris) without running installation scripts. Record the full commit SHA and recheck the lines above. Inspect manifests, lockfiles, package scripts, environment templates, external requests and asset origins. Inventory routes and data contracts. Use an isolated environment with no personal credentials for experiments.
2. MIT permits modification and redistribution with the required notices. Preserve the entire upstream LICENSE including Copyright (c) 2026 simplifaisoul in distributed copies or substantial portions. Maintain a provenance table with source URL, pinned revision, imported paths, local changes and license. Check terms for each feed, tile provider, font, image and model separately.
3. Prototype a standalone site layer first. Compare cold load, memory, offline behavior and maintenance cost against importing the upstream map. Keep the simpler implementation that passes the same tests. Leave unrelated panels and services out. Document rejected alternatives.

## Implementation sequence for the next workspace

- **Evidence.** Store immutable source records with source URL, content digest, source publication time, first observation time, retrieval time and superseded version. Derive objects for facility, supplier, part, inventory, order and event. Give each relationship an evidence ID, effective interval, known-at interval and status. Distinguish declared synthetic dependencies from confirmed public disclosures. Geographical proximity only triggers review.
- **Replay.** Use UTC. For a real-time replay filter by when the system actually knew each version. For reconstructed public history use verifiable publication timestamps and label that mode separately. Exclude undated evidence by default. Test a correction published tomorrow that describes yesterday. Yesterday's replay must be unchanged. Maintain separate synthetic inputs when historical stock levels are unavailable.
- **Decision.** Bind each candidate plan to a snapshot ID, assumptions, model version, units, costs, unresolved facts and human approval state. A stale critical input blocks approval. Record who reviewed the scenario and why. Simulated approvals must never place an order. Verify totals against a hand-computed case and exhaustive small cases.
- **Deployment exercise.** Import a messy synthetic CSV. Preview duplicate entities and invalid rows. Require a human to resolve ambiguous matches. Reimporting the same dataset must be idempotent. Compare a planner using the tool with the same task performed in a spreadsheet. Measure time, wrong decisions and unsupported claims. Publish actual results and sample size only.

## Optional components and adoption tests

All are candidates. No benchmark on the user's 16 GB Apple Silicon Mac or integration is implied.

| Candidate and displayed license | Adopt when | Test |
|---|---|---|
| [DuckDB Spatial](https://github.com/duckdb/duckdb-spatial) · MIT | Repeated joins over site and event snapshots outgrow simple distance checks. | Compare known distances and boundary points, verify axis order and units, preinstall matching extension for offline use. |
| [Google OR-Tools](https://github.com/google/or-tools) · Apache-2.0 | Multiple suppliers share budget, lot, qualification or lead-time constraints. | Use integer units and cents. Compare tiny problems with exhaustive search. Display infeasible, feasible and proven optimal distinctly. |
| [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) · MIT | Document retrieval misses paraphrased queries. | Compare against keyword retrieval and MiniLM on identical held-out questions. |
| [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · Apache-2.0 | A lightweight English semantic baseline is needed. | Measure recall at five, p95 latency and peak resident memory under identical chunking and date filters. |

Start with deterministic keyword search and source excerpts. Pin revisions and review license files before installing. Prefer local model files with remote code disabled. Compare on a frozen labeled set with absent answers and near-duplicate filings. Rebuild or filter the candidate index before retrieval for each replay cutoff. Retain keyword search if neither model materially improves recall within the local resource budget. Keep arithmetic and approvals outside language models.
