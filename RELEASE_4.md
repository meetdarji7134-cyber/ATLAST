# ATLAS 4.0 verification and follow-up

## Release scope

The Python application uses port 8800 by default. The portable HTML is a globe and selected case viewer. It contains an archival image and public geolocated replay records. Online sources require network access. No embedded credentials or new provider subscriptions are needed for the offline demo.

## Audit

- Corrected missing satellite borders, pointer zoom, drag scale and projection seam handling. Tested spherical interpolation and flat coordinate invariants, including dateline crossings.
- Grouped related country headlines, retaining publisher links. Matches use text rules. Syndication does not count as corroboration. Samples may be incomplete or stale.
- Added persistent review baseline and time filters in the news desk. New means absent from the saved sample. A feed outage cannot establish that no events occurred.
- Compared consecutive public registry windows and exported evidence. Tested exclusions, interval endpoints, unsafe URLs and escaped text against the local HTTP API.
- Added documented connections and measurements to event inspection. Portable globe now has a source-linked event selector. Historical records, news, simulations and the separately dated Cuba case must be read independently.

Run python3 -m unittest discover with Node 22+ for full checks. Browser rendering, provider availability and Apple hardware timing require separate verification. Older verification documents apply to earlier builds only.

## Next acceptance checks

1. Capture desktop, mobile and reduced-motion workflows in a real browser. Check map selection after rotating across the dateline. Test 2D fallback without WebGL.
2. Benchmark dense traffic drawing and track the p95 update time, dropped frames and memory before choosing a new renderer. Compare deck.gl for batched point layers and MapLibre for progressive tile detail.
3. Instrument source publication, first ingestion and review time separately. Evaluate a multilingual test set with known duplicates and corrections before enabling automatic escalation.
