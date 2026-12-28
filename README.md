# ATLAST

**What did we know when we had to make the call?**

An earthquake hits Myanmar. A relief appeal appears days later. A report on food distribution follows. On a map, those events sit close together. If you're deciding where to send supplies on day one, only some of that evidence is available to you.

I built ATLAST to let you move the clock back and see the difference.

`Python` · `SQLite` · `JavaScript` · `Local workbench`

## Try the Mandalay investigation

1. **Find the earthquake.** Search for **Mandalay earthquake**. Open the evidence panel and compare when the earthquake happened with when the report became available.
2. **Follow the evidence.** Open **Trace links**. Inspect the sources connecting the earthquake to the humanitarian response. A nearby marker alone doesn't prove impact.
3. **Change the date.** In the historical registry, compare March 29 and April 20, 2025. Look for the relief appeal and the food distribution update. Which conclusions would have been premature in March?
4. **Challenge the answer.** Ask ATLAST “Which sources connect the Mandalay earthquake to the humanitarian response?” Open the cited records and check the answer yourself.

## How it works

```mermaid
flowchart LR
    A[Public reports] --> B[Source and timestamp]
    B --> C[Current news desk]
    D[Historical records] --> E[Filter by date]
    E --> F[Map and evidence]
    F --> G[Ask ATLAST]
    F --> H[What-if scenarios]
    H --> I[Decision log]
```

The current news desk and the historical registry have separate clocks. Refreshing today's headlines cannot quietly change the evidence available in a past decision.

| Question | Where to look |
| --- | --- |
| What changed since my last review? | Set a baseline in the news desk and compare it after a refresh. |
| What does the area look like? | Select Canada, open Alberta, then zoom into Calgary or Edmonton. |
| Where is that aircraft headed? | Select a marker in Traffic. Compare its observed position with the route matched by callsign. A route match can be wrong. |
| Would a different decision help? | Change one assumption in Scenario Lab and compare the modeled outcomes. |

## A decision you can reproduce

In the manufacturing exercise, change the assumed outage from **6 days** to **14 days**. The recommended order changes from **0** to **800 lots**. At 14 days, the modeled cost falls from $160,000 to $97,000.

The calculator checks order limits and the points where the cost curve changes slope. The $63,000 difference is a simulation result. No purchase is made.

## Run locally

From the extracted source directory, use Python 3.12.

```sh
python3 app.py
```

Open [127.0.0.1:8811](http://127.0.0.1:8811/). The default demo runs without a paid API key. Keep the server on your own machine. It is designed for one operator.

## What to trust

- **Ask ATLAST** retrieves matching records and uses structured rules for scenarios. It can miss a relevant source. Check the citations.
- **Coverage varies.** Aircraft observations depend on OpenSky coverage. The included ship feed samples Finnish waters. Camera snapshots can be delayed.
- **Satellite imagery is archival.** Zooming requests tiles from external providers and reveals the area being viewed. A sharper image doesn't mean a newer image.
- **News can be incomplete.** A failed refresh or an empty search is not evidence that nothing happened.

## Check the work

With Node.js 22 or later available alongside Python, run `python3 -m unittest discover`. The 5.1 release passed 223 automated tests in a clean extraction. External service tests use fixtures. Provider availability and visual quality require separate checks.

I built this project with AI-assisted development. My focus was deciding what an analyst should see, testing real workflows, and catching misleading behavior. One example was a country search that returned headlines while the main feed showed zero reports. Country results now remain searchable when the global refresh fails.

**Found a case where ATLAST misleads you?** Open an issue with the location, date, question, and source you expected to see. Please leave out credentials and private data.
