# ATLAS V3 test report

The hardware was an Apple M5 Mac with 16 GiB unified memory, macOS 27.2.1, Python 3.14.0, SQLite 3.50.4, Playwright 1.57.0 and Chrome 159.0.8154.113. Each run used disposable local state.

| Check | Observed result |
| --- | --- |
| Untouched V2 archive | 157 tests passed. Chrome verified the launcher, old workspaces and portfolio export. The 100-question replay reproduced 73/76 evidence criteria and 12/24 prose outcomes. |
| V3 regression suite | 176 tests passed. Inherited cases, calculations, source outages, unsupported input, corrected evidence, simultaneous review, decision scope, and typed outcomes were exercised. |
| Migration compatibility | An authorized proposal created in the extracted V2 app opened unchanged through V3's API, with active scope, evidence, result, rationale and zero budget preserved. |
| V3 Chrome workbench | All six viewport sizes passed. Tested globe/flat, filters, keyboard search, both countries and city flows, live-cache health display, dated aviation/maritime panels, analyst, typed handoff, comparison, approval and rewind. Requests stayed on loopback. |
| Async replay and focus | A held 2020 response instantly removed newer cards, markers and density. A location request deliberately failed while rewinding. Old briefing data stayed hidden, and retry remained available. Filtered bins reflected scoped events and the Domain control retained keyboard focus. |
| Fallback and heritage | The new map passed simultaneous WebGL and boundary failure. The classic world, manufacturing, legacy geospatial and Analyst checks and original guided story also passed in Chrome. |
| AI | 120 questions across the original and separate V3 fixtures. 76/76 evidence, 34/34 required abstentions, 6/6 cutoff checks, 24/24 typed scenarios, 90/90 numeric checks and 22/24 frozen prose outcomes. All 43 independently labeled explicit inputs were preserved after fixes. [Methods, model runs and remaining misses](AI_EVALUATION.md) |
| Source adapters | USGS, NASA EONET and NOAA/NWS added 743 public events and 2,229 records on first live import. A repeat added zero. Actual Open-Meteo reads for six cities and ECB publication checks passed. SEC EDGAR is fixture and mock verified. [Source receipts and limits](DATA_SOURCES.md) |
| Packaging and presentation | Both ZIPs were checked after fresh extraction. The original presentation directory, builder and template retained their bytes. All evaluation fixture hashes and nine sanitized payload digests were checked. |

## Visual review

1. **Layout and hierarchy.** The first desktop and phone captures exposed map-key and toolbar overlap, and location briefings led with empty categories. Controls moved into different corners. Briefings now lead with sourced values and group unavailable categories.
2. **Interaction and consistency.** The action workflow exposed an unclear distinction between reviewing a comparison and authorizing a feasible option. The final selector respects feasibility. Country and city zoom use different focus levels. The analyst displays the requested modeled outcome and editable inputs. Light-theme screenshots show a clean world reset.
3. **Refinement and accessibility.** Controlled rewinds exposed content retained after failed loads and a lost keyboard focus. The workbench clears stale scope, provides persistent retry, filters density and restores control focus. Source Health has its own inspector, and saved feedback clears when leaving its workspace. The final Chrome run checked desktop, tablet and phone.

[Before and after](demo/atlas-v3-compare.html) · [Dark](demo/v3/01-global-dark.png) · [Light](demo/v3/14-global-light.png) · [Phone](demo/v3/15-mobile.png) · [Performance](PERFORMANCE_REPORT.md)
