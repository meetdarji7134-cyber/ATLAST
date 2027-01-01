# Third-party license and provenance inventory

| Item | Use and distribution | Rights and credit |
| --- | --- | --- |
| ATLAS code, scenario, schematic and synthetic business fixtures | Transferred ATLAS work and original implementation for this milestone. | The project owner selects the repository license before public release. |
| CPython and SQLite | Host runtime and the standard-library `sqlite3` module. Runtime binaries are installed separately. | CPython uses the Python Software Foundation license and bundled notices. SQLite is dedicated to the public domain. [Python license](https://docs.python.org/3.14/license.html) · [SQLite copyright](https://www.sqlite.org/copyright.html) |
| OSIRIS by simplifaisoul | Design reference at `e28429f78e4890d2c9ebc8d922eeb56b4ff5a311`. The isolated checkout is outside the distributable ATLAS tree. | MIT, copyright 2026 simplifaisoul. No OSIRIS implementation files or assets were imported. Include the complete upstream notice with any future copied portions covered by it, and record their exact paths and revision. [Pinned OSIRIS license](https://github.com/simplifaisoul/osiris/blob/e28429f78e4890d2c9ebc8d922eeb56b4ff5a311/LICENSE) |
| U.S. Geological Survey | Credit, title or identifying label, factual paraphrases and source URLs for the April 2024 Hualien event. | USGS-authored data and information are generally in the U.S. public domain. USGS requests credit. Its policy treats third-party images and other separately credited material independently. [USGS policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) · [Feature](https://www.usgs.gov/news/featured-story/strong-quake-and-aftershocks-rattle-eastern-taiwan) · [Event origin](https://earthquake.usgs.gov/earthquakes/eventpage/us7000m9g4/origin/detail) |
| TSMC investor relations / Refinitiv | Factual paraphrase of TSMC management's tool-recovery disclosure and link to the public document. No transcript file or images are included. | The document credits Refinitiv and reserves its rights. Preserve the original link and distinguish the call timestamp from the document publication timestamp. [Transcript and notice](https://investor.tsmc.com/schinese/encrypt/files/encrypt_file/reports/2024-04/34ff75e23e53246302ce3a8d90d0423c57c6b120/TSMC%201Q24%20Transcript.pdf#page=5) |
| Playwright and Chromium | Optional developer browser verification. Packages and browser binaries are provisioned separately from the application. | Playwright is Apache-2.0. Chromium's root license is BSD-style and its distribution includes component notices. [Playwright license](https://github.com/microsoft/playwright/blob/main/LICENSE) · [Playwright notice](https://github.com/microsoft/playwright/blob/main/NOTICE) · [Chromium license](https://github.com/chromium/chromium/blob/main/LICENSE) |

## Mapping materials reviewed but omitted

- MapLibre GL JS carries a BSD-3-Clause license, which is separate from rights to the tiles, styles, sprites, fonts and satellite imagery a map displays. [OSIRIS vendored MapLibre license](https://github.com/simplifaisoul/osiris/blob/e28429f78e4890d2c9ebc8d922eeb56b4ff5a311/public/vendor/maplibre/6.7.0/LICENSE.txt)
- OpenStreetMap data is ODbL and has attribution requirements. Protomaps documents its basemap tiles as a Produced Work with OpenStreetMap attribution. OpenFreeMap's demo credits OpenFreeMap, OpenMapTiles and OpenStreetMap. Check the exact styles, glyphs and sprites if adopting them later. [OpenStreetMap terms](https://www.openstreetmap.org/copyright) · [Protomaps downloads](https://docs.protomaps.com/basemaps/downloads) · [OpenFreeMap](https://openfreemap.org/)
- CARTO's hosted tiles have separate current service terms and visible-attribution requirements. OSIRIS's satellite route points at Esri World Imagery. Review the imagery provider's applicable terms before any direct use or distribution. ATLAS uses its own fictional schematic and system fonts. [CARTO basemap terms](https://carto.com/legal/basemap-terms/) · [CARTO attribution](https://carto.com/attribution/) · [Esri imagery item and credits](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9)

DuckDB Spatial, OR-Tools, BGE and MiniLM are research candidates. Their artifact licenses and adoption tests are covered in [RESEARCH.md](docs/reference/RESEARCH.md). No model weights, downloaded evidence documents, hosted map assets or research checkouts are distributed with ATLAS.

## V1 additions

| Material | Use and attribution |
|---|---|
| Natural Earth 1:110m land | Offline spherical geometry generated from Natural Earth data. Credit and public-domain terms are in [data sources](docs/reference/DATA_SOURCES.md). [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/) |
| SEC EDGAR and issuer filings | Selected factual values with original identifiers and links. The adapter follows fair-access guidance and requires an operator contact for live SEC use. Corporate disclosures included as summaries and linked facts retain their applicable issuer rights. [SEC developer resources](https://www.sec.gov/about/developer-resources) |
| Renesas issuer records | Dated paraphrases and recovery milestones. Corporate reports remain with their respective rights holders. The package includes derived assessment data and source links. [Historical evaluation](docs/evaluation/EVALUATION.md) |
| Optional local model runtime | ONNX Runtime, NumPy and Hugging Face Tokenizers are separately installed under the pinned optional lockfile. The pinned ranks use MiniLM and BGE under their published model terms. No binaries or weights ship in the repository. [AI evaluation](docs/evaluation/AI_EVALUATION.md) · [Repository and model metadata](docs/reference/ECOSYSTEM.md) |
| Globe, application and presentation | Original ATLAS components and actual app captures. No OSIRIS interface, code or hosted map asset was copied. |

## V3 globe, themes and local inputs

| Material | Use and rights |
|---|---|
| Natural Earth Admin 0 boundaries, focus country coastlines, and metropolitan footprints | Pinned Natural Earth vector data trimmed for the offline map. Natural Earth data is public domain. The release preserves source, revision and transformation details. [Map geography](docs/reference/MAP_GEOGRAPHY.md) · [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/) |
| Public publications and official feeds | Curated facts, aggregate values and source links. Access and reuse differ by provider. Live tracking, photographs, provider map assets and full copyrighted publications are outside the bundle. [Source inventory](docs/reference/DATA_SOURCES.md) |
| Workbench type, mark and icons | The browser uses locally installed font families. The V3 logo and controls use original ATLAS paths. No design reference screenshots or fonts are redistributed with the packaged application. [Design research](docs/decisions/DESIGN_RESEARCH.md) |
| Local Qwen3/MLX experiment | The optional evaluation provisioned a published quantized model outside the repository under its recorded terms. Weights and local model caches are excluded. [AI evaluation](docs/evaluation/AI_EVALUATION.md) |
