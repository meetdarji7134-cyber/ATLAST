# ATLAS V3 local performance

Measured on an Apple M5 with 16 GiB unified memory, macOS 27.2.1, arm64 Python 3.14.0 and Chrome 159.0.8154.113. The runs use the bundled default replay unless specified.

## Workbench and map

The browser check records loaded milestones from navigation start and a sample keyboard selection. Marks indicate readiness of the shell, map mount and loaded intelligence. The separate map test measures first paint and 60 rotation frame intervals. Browser JavaScript heap, server RSS and model-process allocations measure distinct scopes. [Raw workbench](../../evaluation/v3-browser-runtime.json) · [Isolated map](../../evaluation/v3-map-runtime.json)

- At 1440 × 900 the map stage was 919 × 707 CSS pixels. At 1920 × 1080 it was 1399 × 887. All four desktop sizes, 820 × 1180 tablet and 390 × 844 phone passed overflow and interaction checks.
- The final workbench run recorded the shell at 54.9 ms, current intelligence at 84.2 ms and map mount at 119.8 ms. A keyboard country selection took 40.83 ms. The sampled browser JavaScript heap was 7.31 MiB after the workflow.
- The isolated map marked its first paint at 77.7 ms, with a 16.7 ms median and p95 across 60 scripted rotation intervals on Chrome’s Apple Metal renderer. Forced 2D fallback passed without WebGL and when boundary geometry failed.
- The shell and map HTML, JavaScript, CSS and icon total about 135 KiB uncompressed and 39 KiB under per-file gzip. The country and city geometry is 416 KiB uncompressed and 138 KiB gzipped. The current local server sends uncompressed bytes.

## HTTP and SQLite

Each route had 10 warm-up requests and 200 sequential timed reads over loopback. The process announced its bound address in 97.97 ms and reached 40.31 MiB sampled server RSS. The launch mark precedes lazy rendering and world initialization.

| Route | Median | p95 |
| --- | ---: | ---: |
| V3 HTML shell | 0.21 ms | 0.30 ms |
| World snapshot | 2.34 ms | 3.32 ms |
| One world Analyst query | 1.98 ms | 2.48 ms |
| Lisbon briefing | 1.53 ms | 2.03 ms |
| One Rotterdam Analyst query | 1.46 ms | 1.82 ms |
| V3 source health | 0.33 ms | 0.46 ms |
| Manufacturing Simulation Lab API | 6.44 ms | 7.69 ms |

The in-process registry recorded 50 trials per fixture size. The default historical cutoff reached 1.095 ms median and 1.274 ms p95. The imported current sample with 1,556 visible entities and 774 links reached 28.825 ms median and 30.511 ms p95. [Raw HTTP timings](../../evaluation/v3-http-runtime.json) · [Source workload](../reference/DATA_SOURCES.md)

The lexical, MiniLM, BGE, hybrid and MLX model experiments have separately measured latency, memory and answer scores. [AI evaluation](AI_EVALUATION.md)

These figures cover one machine and dataset. Concurrent operators, long-running streams, and alternative GPU/OS combinations require new measurements.
