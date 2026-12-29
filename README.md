# ATLAST | Global Intelligence & Decision Platform

**What’s happening around the world, what changed in the last 24 hours, and which sources support it?**

ATLAST brings public news, country briefings, maps and transport observations into one workspace. Pick a place, compare reporting across publishers, and follow the evidence behind a headline. Use Scenario Lab to test how different assumptions change a decision.

I built ATLAST because I wanted to answer a question that a list of headlines leaves open. **Are more publishers covering a story, or is one outlet publishing more often?**

## Investigate a country in a minute

1. **Choose a country** on the globe. Open **Ask ATLAST** and request recent headlines for that country. Follow the links to read the original reporting.
2. **Open Intelligence feed** and filter by place, topic or publisher. The analytics update with the search, including results beyond the first page.
3. **Compare coverage.** Check the last 24 hours against the previous 24, then look at the leading publisher’s share and the most common topics. Several outlets can repeat the same wire story.
4. **Add geographic context.** Explore a region, switch to satellite imagery or check available aircraft and vessel observations. Proximity alone cannot establish a connection to a headline.
5. **Track what changes.** Set a baseline in the news desk. After the next refresh, use **Since review** to inspect newly collected reports.

## 6.0 · Ask ATLAST with local Qwen

Run the app with Python as described below. For optional model analysis, install and start [Ollama](https://ollama.com/download) on the same machine. From the repository directory, run

```sh
ollama pull qwen3:4b
python3 check_qwen.py
```

The second command uses two fictional headlines to exercise the local model. Check whether the brief distinguishes the interrupted cargo service from the passenger service. A successful response alone cannot establish accuracy.

1. Open **Ask ATLAST → Public reports**. Ask “What is happening in Portugal in the last 48 hours?” or investigate a headline from the feed.
2. Review the search results. Choose **Analyze with Qwen** when there are matches. Allow time for five sequential calls.
3. Review the evidence links next to each finding. A missing role means the model did not supply an accepted, cited draft.

| Pass | Responsibility |
| --- | --- |
| Research | Identify a reported development and time limitations. |
| Geopolitics | Explain actors and reported policy actions. |
| Economics | Identify possible business effects and assumptions. |
| Scenario | Outline a conditional outcome and an indicator that could challenge it. |
| Verification | Compare drafts with the headlines and flag gaps or conflicting accounts. |

The five roles share one model. The final pass is a self-review, not independent corroboration. Python checks the returned citation IDs against up to six recent cached headlines. It cannot prove that the text follows from those headlines. Full articles, map traffic and live prices are outside this prompt. The model cannot operate tools, change records or approve decisions.

Queries and headline excerpts go to the local Ollama service on 127.0.0.1 port 11434 only when you select model analysis. Loading public reports still contacts external data providers. Ordinary search and scenario calculations run without Ollama. Model weights are downloaded separately. The automated suite uses test doubles for generation.

[Project board](https://github.com/users/meetdarji7134-cyber/projects/1) (access may be restricted) · [On-device validation](https://github.com/meetdarji7134-cyber/ATLAST/issues/1)

## Intelligence feed

Open **Intelligence feed** in the Python app. Search a country, publisher or topic. The analysis follows that filter. Use **Refresh reports** if the cache is empty.

- **Daily brief** selects up to three headlines from the last 24 hours. It ranks shared terms by frequency and rarity, adds a recency weight and suppresses similar titles. Links preserve the original words. This is extractive ranking without an external language model.
- **Volume alert** compares distinct report URLs against the prior six daily windows. At least four prior windows must have data. An alert needs at least five reports, twice the mean and a count at least two square roots of the mean above that mean. This heuristic can reflect changes in collection coverage.
- **Compare publishers** shows the closest matching headline from another named publisher for each lead when at least three terms overlap and the intersection covers at least 45% of the combined vocabulary. This measures similarity, not independent verification.
- **Economic coverage** groups headlines by trade, currencies, commodities and transport keywords. Check EUR/USD requests the ECB reference series through a rate-limited cache. Compare the last two published observations and check the dates and cache status. No live commodity quote feed is included.
- **Stress test a shipment cost** applies two user-entered percentage changes in sequence. A $10,000 shipment with a 5% exchange-rate increase followed by a 10% logistics increase costs $11,550 under those assumptions. This sensitivity calculation makes no forecast. It works without a feed.

The standalone 5.1 HTML file is a map preview only. For 6.0 use the Python app. [Open the local feed after startup](http://127.0.0.1:8811/workbench?view=feed).

## Reading the analytics

| Measure | How ATLAST calculates it |
| --- | --- |
| Report volume | Groups matching reports into seven rolling 24-hour windows using publication or indexing time. |
| Publisher concentration | Counts distinct named sources after trimming and lowercasing. Divides the largest source count by all matching reports. |
| Topic mix | Ranks up to four topic labels by report count. Unlabeled reports are grouped as unclassified. |

These measures describe the collected sample. Coverage gaps, duplicate stories and provider outages can change the numbers. They cannot establish whether a claim is true.

## Under the hood

Python handles source requests, evidence retrieval and simulations. SQLite stores local records and decisions. JavaScript renders the map and calculates the filtered feed metrics in the browser.

The **news desk** collects recent reports. The **historical registry** preserves what was available at a selected time. Today’s headlines cannot silently change the evidence behind a past decision.

| Question | Where to look |
| --- | --- |
| What changed since my last review? | Set a baseline in the news desk and compare it after a refresh. |
| What does the area look like? | Select Canada, open Alberta, then zoom into Calgary or Edmonton. |
| Where is that aircraft headed? | Select a marker in Traffic. Compare its observed position with the route matched by callsign. A route match can be wrong. |
| Would a different decision help? | Change one assumption in Scenario Lab and compare the modeled outcomes. |

## Run locally

Use Python 3.12 and Git.

```sh
git clone https://github.com/meetdarji7134-cyber/ATLAST.git
cd ATLAST
python3 app.py
```

Open [127.0.0.1:8811](http://127.0.0.1:8811/). The default demo runs without a paid API key. Keep the server on your own machine. It is designed for one operator.

## What to trust

- **Ask ATLAST** retrieves matching records and uses structured rules for scenarios. It can miss a relevant source. Check the citations.
- **Coverage varies.** Aircraft observations depend on OpenSky coverage. The included ship feed samples Finnish waters. Camera snapshots can be delayed.
- **Satellite imagery is archival.** Zooming requests tiles from external providers and reveals the area being viewed. A sharper image doesn't mean a newer image.
- **News can be incomplete.** A failed refresh or an empty search is not evidence that nothing happened.

## Check the work

With Node.js 22 or later available alongside Python, run `python3 -m unittest discover`. Run `python3 build_globe_preview.py` to rebuild the standalone HTML map preview. It embeds geographic data and imagery for offline viewing. External service tests use fixtures. Provider availability and visual quality require separate checks.

I built this project with AI-assisted development. My focus was deciding what an analyst should see, testing real workflows, and catching misleading behavior. One example was a country search that returned headlines while the main feed showed zero reports. Country results now remain searchable when the global refresh fails.

**Found a case where ATLAST misleads you?** Open an issue with the location, date, question, and source you expected to see. Please leave out credentials and private data.
