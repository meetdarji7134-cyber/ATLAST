# ATLAST 5.1

A local workbench for exploring public reporting, geographic context, observed transport positions and scenario exercises. The public report feed and historical decision registry use separate clocks.

## Run locally

Extract the archive, open its folder, then run `python3 app.py` and visit [ATLAST](http://127.0.0.1:8811/). Use Python 3.12 for the tested setup. No account or paid connector is required for the local demo. Keep the server on loopback. The portable HTML is a map preview only. Do not deploy this single-operator server as a public service.

## Explore Alberta

Search for Alberta or select Canada and choose Alberta in the region selector. Try Calgary and Edmonton in the detailed viewer. Zooming requests progressively finer tiles. The globe uses an archival overview and requests Esri imagery for closer satellite views even with traffic disabled. Tile requests disclose the viewed area to the provider. Disable online detail in Satellite for the overview. Detailed maps require network access. Resolution varies by area and provider.

## A two-minute walkthrough

1. Open **Intelligence feed**. ATLAST requests current public reporting and keeps a seven-day window. Select **Investigate** to compare source headlines. **Historical registry** holds dated cases and simulated exercises. A failed check or empty feed says nothing about whether an event occurred.
2. Choose a country on the globe, click **Ask ATLAST**, and try “What is happening in Cuba?” Public reports uses recency and keyword retrieval, not a generative model or a fact checker. **Registry & scenarios** uses the time-scoped evidence analyst. Read original evidence before drawing conclusions.
3. Open **Traffic → Aircraft**. Select a marker or search a callsign, then choose **Detailed map**. OpenSky reports positions, ground track and sometimes altitude. ADSBdb matches models by aircraft identifier and routes by callsign. A match does not confirm actual departure, destination or future movement. Blank fields remain unknown. Zoomed imagery is archival and external. **Ships** samples Finnish waters. **Aircraft + ships** queries both. Markers thin at low zoom. Simulated routes are labeled.
4. **Cameras → Singapore** requests the [LTA traffic feed](https://data.gov.sg/datasets/d_6cdb6b405b25aaaacbaf7689bcc6fae0/view). [Arizona 511](https://www.az511.gov/help/endpoint/cameras) requires an authorized developer key. Set AZ511_KEY in the server environment before launch. Never commit keys. National Park Service views remain available separately. Camera images are snapshots and may be delayed or unavailable.
5. Try **Regions → United States → Arizona → Tempe → Streets**. See [regional map notes](RELEASE_45.md) for coverage limits and permissions.

## External services

The news feed requests GDELT or English-language Google News RSS on opening and refresh. Country briefs send the selected country. Position requests use OpenSky and Digitraffic. Selecting an aircraft can send its broadcast identifier and callsign to [ADSBdb](https://www.adsbdb.com/). Camera images and map layers load directly from public providers. Use is subject to provider terms, availability, quotas and attribution. No credentials, recordings or provider tile caches are included.

## Release checks

Run `python3 -m unittest discover` with Node 22+ installed. Regenerate the self-contained preview with `python3 build_globe_preview.py`. External API tests use fixtures. Browser and live source checks are separate. Earlier documentation describes historical builds. See [third-party inventory](THIRD_PARTY.md). Select distribution terms and review data-provider rights before a public release.

## Additional workflows

- Select **What changed?** beside the global filters. Compare 7, 30 or 90 days of public event availability against the previous equal period. The scope follows the domain and region filters, independent of map zoom and country selection. Export JSON for the exact comparison. Unmapped events open the feed.
- Open Mandalay earthquake to compare observation time with registry availability, inspect the measurement and explore documented connections. These links do not establish causality.
- For new reporting open the news strip, refresh, choose Set baseline, and use Since review after the next refresh. Local browser settings track your review. Freshness refers to publication or indexing time. The news desk is separate from the registry.
- For the standalone demo choose an event from Explore events and inspect its source. Use the Python application for comparisons, provider queries and analyst tools.

## Geography and coverage

- Select Satellite → Satellite globe. The standalone file starts with the archival mosaic. The optional date picker requests an online NASA GIBS image in the current projection. Dates, cloud cover and availability vary.
- Choose Cuba through search or Regions. Intel shows an archived UN report, a changeable coverage calculation and public replay markers. Adjust the slider to distinguish the observed baseline from an assumption. The target is 2 million people, with 1.7 million reached in the UN account. People outside the target are excluded from this calculation.
- Choose Check recent reports to query Google News RSS by the mapped country name. Up to 60 English-language headline links from seven days, cached for five minutes. Published dates and publisher counts are shown. Mentions are not verified events. The separate News desk tries a World RSS fallback if GDELT fails.
- Traffic → Play simulated air & sea routes draws illustrative paths with no claim of real-world movement. Select an icon. Stop via Clear combined layer. No hidden substitution when a provider fails.
- Traffic → Aircraft + ships requests OpenSky aircraft globally and Fintraffic AIS around Finland. It updates every 90 seconds while visible. Focus Finnish AIS coverage to inspect both. Position freshness limits are 3 minutes for aircraft and 15 for Finnish AIS. Up to 25,000 aircraft, with marker thinning at low zoom. Motion between two samples is interpolated. Counts are observed positions and cannot establish congestion, intent or future destinations. Country counts use land boundaries.
- Local OpenSky samples cover a limited area every minute. For other ports set DATALASTIC_API_KEY in your local environment before launch. A confirmed manual port scan requests 10 nautical miles, excludes positions older than an hour, and may consume paid credits. No subscriptions included. Legacy AISStream is scheduled to close December 31, 2026. Do not depend on that integration.
- External data requires network access and provider permission. The build runs without paid services. Test doubles cover provider contracts. Live results, browser rendering, and external availability have not been validated for this release.

## Attribution and engineering

NASA Visible Earth / SVS, Blue Marble archive https://svs.gsfc.nasa.gov/2915/ (JPEG rendition embedded). Fintraffic / Digitraffic, CC BY 4.0 https://www.digitraffic.fi/en/marine-traffic/ (filtered, rendered and interpolated). OpenSky Network https://opensky-network.org/ and Datalastic https://docs.datalastic.com/ subject to their own terms. Country analysis source https://un-dco.org/stories/inside-cubas-deepening-crisis-how-un-keeping-essential-services-alive . Offline generalized QGIS Natural Earth v4.1.0 Admin 1, 4,556 records. See MAP_GEOGRAPHY.md.

Design references reviewed via public GitHub materials include koala73/worldmonitor (feed fallback), garrytan/gstack (browser QA), pinchtab/pinchtab (tab interaction), openskynetwork/opensky-api and aisstream/aisstream. No third-party browser-control package installed. No external tracker links needed.

Run python3 -m unittest discover with Node 22+ for JavaScript checks. Run python3 build_globe_preview.py to regenerate the portable globe. Pre-3.5 reports and screenshots refer to historical builds. Public site and earlier archives remain separate.
