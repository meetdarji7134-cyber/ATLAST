# ATLAST

![ATLAST in replay mode with the interactive globe and a dated list of public reports](docs/assets/overview.jpg)

When coverage of a story doubles, are more publishers reporting it, or is one outlet publishing more often? I built ATLAST to compare the two. Choose a place on the globe, filter the reports and follow each headline to its source.

The screenshot shows an archived replay. You can explore the bundled data without an API key or a local language model.

## Run locally

Use Python 3.12 and Git.

```sh
git clone https://github.com/meetdarji7134-cyber/ATLAST.git
cd ATLAST
python3 app.py
```

Open [127.0.0.1:8811](http://127.0.0.1:8811/). The default demo runs without a paid API key. Keep the server on your own machine. It is designed for one operator.

## Investigate a country in a minute

1. **Choose a country** on the globe. Open **Ask ATLAST** and request recent headlines for that country. Follow the links to read the original reporting.
2. **Open Intelligence feed** and filter by place, topic or publisher. The analytics update with the search, including results beyond the first page.
3. **Compare coverage.** Check the last 24 hours against the previous 24, then look at the leading publisher’s share and the most common topics. Several outlets can repeat the same wire story.
4. **Add geographic context.** Explore a region, switch to satellite imagery or check available aircraft and vessel observations. Proximity alone cannot establish a connection to a headline.
5. **Track what changes.** Set a baseline in the news desk. After the next refresh, use **Since review** to inspect newly collected reports.

## How it works

Python retrieves evidence and runs scenarios. SQLite keeps a local history. The browser renders the globe and computes coverage statistics for the selected reports. The optional Qwen workflow runs through Ollama and checks citation IDs against the retrieved records.

| Start here | Purpose |
| --- | --- |
| [app.py](app.py) | HTTP routes and local server |
| [src](src) | Source ingestion, analysis, storage and database migrations |
| [static](static) | Globe, news desk and other browser views |
| [fixtures](fixtures) | Reproducible inputs for tests and replay |
| [Tests](tests) · [Scripts](scripts) | Regression checks, evaluation and data preparation |

[Architecture](docs/reference/ARCHITECTURE.md) · [Sources](docs/reference/DATA_SOURCES.md) · [Local AI setup and limitations](docs/usage.md) · [Third-party credits](THIRD_PARTY.md)

## What to trust

- **Ask ATLAST** retrieves matching records and uses structured rules for scenarios. It can miss a relevant source. Check the citations.
- **Coverage varies.** Aircraft observations depend on OpenSky coverage. The included ship feed samples Finnish waters. Camera snapshots can be delayed.
- **Satellite imagery is archival.** Zooming requests tiles from external providers and reveals the area being viewed. A sharper image doesn't mean a newer image.
- **News can be incomplete.** A failed refresh or an empty search is not evidence that nothing happened.

## Check the work

With Node.js 22 or later available alongside Python, run `python3 -m unittest discover`. Run `python3 scripts/build_globe_preview.py` to rebuild the standalone HTML map preview. It embeds geographic data and imagery for offline viewing. External service tests use fixtures. Provider availability and visual quality require separate checks.

I built this project with AI-assisted development. My focus was deciding what an analyst should see, testing real workflows, and catching misleading behavior. One example was a country search that returned headlines while the main feed showed zero reports. Country results now remain searchable when the global refresh fails.

**Found a case where ATLAST misleads you?** Open an issue with the location, date, question, and source you expected to see. Please leave out credentials and private data.
