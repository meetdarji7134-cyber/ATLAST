# Historical outcome evaluation

The public reconstruction is separate from the fictional procurement exercise and can be opened offline at `/evaluation`. The JSON contract is `/api/evaluation?cutoff=naka-april`. An independent model retrieval evaluation, where available, uses a different corpus and task.

## Corpus and gates

The bundled [historical summaries](../../fixtures/historical_recovery.json) record the source and document version, reported effective date, dated release, exact publication time when known, local replay gate, and a digest of the paraphrased record including case scope. Date-only releases enter at the next UTC day. Unknown publication dates remain excluded. For the first Renesas release, the March 28 page and March 29 signature differ, so the gate is March 30. Most records have unknown original ingestion times. The digest detects unexpected modifications to the bundled text. Authenticity still depends on evaluating its official source and context.

| Case | Public snapshots and interpretation |
|---|---|
| Renesas Naka, 2011 | The first company update describes equipment damage and a limited July target. The April 22 update advances the 200 mm wafer-input target to June 15. May 11 targets June 1 and June 6 for mass production on the 200 and 300 mm lines. On June 10 the company reported both dates occurred as planned. On August 2 Renesas reported ¥11,857 million in disaster loss across the group for the quarter ended June 30. The June shipment-capacity statement remains a forecast with additional supply from other fabs. [March update](https://www.renesas.com/en/about/newsroom/impact-march-11-tohoku-district-pacific-offshore-earthquake-renesas-electronics-operations-and-its) · [April update](https://www.renesas.com/en/about/newsroom/renesas-electronics-announces-schedule-resumption-operation-naka-factory-0) · [May update](https://www.renesas.com/en/about/newsroom/update-2-renesas-electronics-announces-schedule-resumption-operation-naka-factory-0) · [June update](https://www.renesas.com/en/about/newsroom/update-3-renesas-electronics-announces-resumption-wafer-lines-production-naka-factory-moves-schedule) · [August financial notice](https://www.renesas.com/en/about/newsroom/notice-concerning-recording-special-loss-resulting-great-east-japan-earthquake-0) |
| TSMC Hualien, 2024 | The April 3 USGS feature describes geographic exposure. On April 18 TSMC reported full fab tool recovery by the third day. Its 2023 Form 20-F filed April 18 gave a preliminary estimate of roughly NT$3 billion net of insurance to be recognized in Q2. The August 14 6-K exhibit, note 34, records approximately NT$3 billion in the same scope. Neither supplies order-level shipment dates. [USGS feature](https://www.usgs.gov/news/featured-story/strong-quake-and-aftershocks-rattle-eastern-taiwan) · [TSMC call, p. 5](https://investor.tsmc.com/schinese/encrypt/files/encrypt_file/reports/2024-04/34ff75e23e53246302ce3a8d90d0423c57c6b120/TSMC%201Q24%20Transcript.pdf#page=5) · [April filing](https://www.sec.gov/Archives/edgar/data/1046179/000119312524099840/R41.htm) · [August filing index](https://www.sec.gov/Archives/edgar/data/1046179/000104617924000094/0001046179-24-000094-index.htm) · [August exhibit](https://www.sec.gov/Archives/edgar/data/1046179/000104617924000094/tsmc2024q2consolidatdfinan.htm) |

The reviewed USGS origins enter only when their included revisions were available. The reviewed 9.1 Tohoku magnitude was updated in November 2016, and the preferred Hualien origin version was updated in June 2024. The March 2011 and April 2024 decision cutoffs use the earlier documents. Renesas's annual-report retrospective describes factory output rather than the prior shipment-capacity target. Its exact release date was unestablished in this review, so it does not enter the replay. [Tohoku reviewed origin](https://earthquake.usgs.gov/earthquakes/eventpage/official20110311054624120_30) · [Hualien origin versions](https://earthquake.usgs.gov/earthquakes/eventpage/us7000m9g4/origin/detail) · [Renesas annual report, PDF p. 4](https://www.renesas.com/en/document/rep/annual-report-2011#page=4)

## Comparison at the complete dated cutoff

Elapsed days use local calendar dates. A positive result is an operational milestone taking more than seven days. The fixed 14-day baseline exactly repeats the original exercise duration for each endpoint. The evidence comparison uses the latest like-for-like company forecast available before the outcome. It abstains when the corpus has no comparable advance forecast. Test outcomes are available to scoring only after their public disclosure.

| Method | Scored | True positives | False positives | True negatives | False negatives | Abstentions |
|---|---:|---:|---:|---:|---:|---:|
| Fixed 14-day duration | 3 | 2 | 1 | 0 | 0 | 0 |
| Dated company forecasts | 2 | 2 | 0 | 0 | 0 | 1 |

The April 22 Naka 200 mm target was **14 days later** than the subsequent company-reported June 1 restart. The May 11 revisions matched the two reported restart dates. The fixed baseline wrongly classified TSMC tool recovery as longer than seven days. The public evidence method had no comparable advance forecast for that milestone. Its outcome is an upper bound of three days. The two Naka lines share an incident and restoration program, and the TSMC metric concerns tools rather than mass production. This deliberately small worked evaluation supports an audit of temporal discipline. Generalization to other incidents needs a larger pre-registered cohort with consistent outcome definitions.

TSMC's estimate and recognized loss matched at the rounded amount disclosed in the filings. The case excludes currency conversion and evaluates no dollar accuracy at the individual fab, order or shipment level. The fictional ATLAS costs have a different scope from both companies' reported losses.

```sh
python3 -B src/historical.py --cutoff naka-april
python3 -B src/historical.py --cutoff archive
python3 -B -m unittest -v tests.test_historical
```
