# ATLAS V3 design research

Research preceded the front-end architecture decision. The product references are used for visual and interaction principles. ATLAS uses an original grid, workbench, mark and data model.

## Rendered product references

| Reference | What was accessible in Chrome | Decision for ATLAS |
| --- | --- | --- |
| [Palantir home](https://www.palantir.com/) and [Gotham](https://www.palantir.com/platforms/gotham/) | Public marketing rendered, including large operational visuals. The authenticated product was outside this review. | Give geography visual priority. Keep public civilian evidence, active scope and human review visible. |
| [Foundry](https://www.palantir.com/platforms/foundry/) and [Ontology](https://www.palantir.com/platforms/ontology/) | Public pages rendered linked data, workflow and object concepts. | Use a single entity scope across the inspector, evidence and directed relationships. |
| [AIP](https://www.palantir.com/platforms/aip/) | The public narrative rendered operation and decision examples. | Make the analyst contextual and give modeled inputs an editable handoff. |
| [Linear](https://linear.app/) | The public page rendered a dark workbench preview with compressed navigation, status and context. | Use compact labels, a restrained selection tint, command search and predictable panel focus. |
| [Vercel](https://vercel.com/) | Public site rendered its sparse grid and infrastructure hierarchy. | Use small typography differences and quiet dividers to distinguish controls from data. |
| [Stripe](https://stripe.com/) | Its product page rendered numeric demonstrations, compare cards and documentation links. | Keep large numbers tied to units, period and the original source. |
| [Bloomberg Terminal](https://www.bloomberg.com/professional/products/bloomberg-terminal/) | Chrome returned a 403 challenge. Terminal UI was unavailable for a rendered review. | Use stable column alignment and keyboard support as independent design requirements. |
| [ESA Earth observation portal](https://eo4society.esa.int/) and [Copernicus Browser guide](https://documentation.dataspace.copernicus.eu/Applications/Browser.html) | The ESA community portal rendered. Copernicus layer and timeline behavior was reviewed from its public guide. | Keep geographic layers and replay accessible without moving away from the map. |
| [NASA Worldview](https://worldview.earthdata.nasa.gov/) | The real browser map rendered a prominent layer stack and time control. | Put map mode, layers and timeline close to the viewport. Preserve an offline alternative for the app. |

The deck.gl examples listing returned a 404 in the rendered pass. Its repository examples and documentation remained accessible. Proprietary marks, captured sites and reference assets are outside the release. The local before/after comparison uses ATLAS's verified V2 screenshot and the running V3 product.

## Engineering reference screening

Repository documentation and selected source layouts were inspected for implementation fit. License descriptions concern upstream repository code. Retain notices and check data or optional products separately before any adoption. Evaluations below compare integration and offline behavior. ATLAS did not benchmark bundles that it did not ship.

| References | Relevant code or interface | V3 decision |
| --- | --- | --- |
| [Blueprint](https://github.com/palantir/blueprint), [Radix Primitives](https://github.com/radix-ui/primitives), [Lucide](https://github.com/lucide-icons/lucide) | React components, native focus patterns, icon consistency | Reference. Use native HTML controls and dialog, original icons, and a small token sheet. |
| [TanStack Table](https://github.com/TanStack/table), [TanStack Virtual](https://github.com/TanStack/virtual), [Motion](https://github.com/motiondivision/motion) | Headless selection, virtual lists, transitions | Deferred. The tested fixture fits a local scrollable table. Browser-native form controls and requestAnimationFrame meet this workload. |
| [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js), [deck.gl](https://github.com/visgl/deck.gl), [CesiumJS](https://github.com/CesiumGS/cesium), [kepler.gl](https://github.com/keplergl/kepler.gl) | Tiled vector maps, large GPU layers, terrain, and spatial exploration | Reference. Tiled geography needs provider rights, disk budget and offline packaging. World plus focused local vector geometry serves the release scope. |
| [three.js](https://github.com/mrdoob/three.js), [React Three Fiber](https://github.com/pmndrs/react-three-fiber), [Drei](https://github.com/pmndrs/drei), [COBE](https://github.com/shuding/cobe) | Scene and camera control, interaction helpers, small WebGL globe | Reference. Keep a specialized orthographic shader, a canvas fallback and one shared camera. |
| [OSIRIS](https://github.com/simplifaisoul/osiris) | Map-centered page with floating operational controls | Design reference only. ATLAS ships its own UI, renderer and public civilian data paths. |
| [xyflow](https://github.com/xyflow/xyflow), [Sigma.js](https://github.com/jacomyal/sigma.js), [3d-force-graph](https://github.com/vasturiano/3d-force-graph), [NetworkX](https://github.com/networkx/networkx) | Node visualization, large-graph layout and network algorithms | Defer. Directed, readable relationships with linked proof are useful at the current scale. |
| [D3](https://github.com/d3/d3), [Apache ECharts](https://github.com/apache/echarts) | Chart layouts and interactive data marks | Reference. Period comparisons use semantic HTML meters and numeric values. |
| [GraphRAG](https://github.com/microsoft/graphrag), [Graphiti](https://github.com/getzep/graphiti) | Graph-indexed retrieval and temporal records | Consider for larger evaluated corpora. V3 uses typed evidence and SQLite cutoffs directly. |
| [NASA Worldview source](https://github.com/nasa-gibs/worldview), [TerriaMap](https://github.com/TerriaJS/TerriaMap), [Scrollama](https://github.com/russellsamora/scrollama), [kbar](https://github.com/timc1/kbar) | Mission map, geographic layers and catalogs, scrollytelling and keyboard command search | Reference. Direct keyboard navigation and persistent map context match the workbench. Scrollytelling remains a separate experience. |
| [Inter](https://github.com/rsms/inter), [Geist](https://github.com/vercel/geist-font), [IBM Plex](https://github.com/IBM/plex) | UI typography and numeric variants, available under the SIL Open Font License | Reviewed. The core relies on local system sans and mono fallbacks without an additional font download. |

## Runtime choice

A React, TypeScript and Vite build would provide compile-time props and a larger ecosystem for a bigger state surface. The workbench has three clear boundaries today: shell and local requests, view renderers, and map. Native ES modules keep that structure directly inspectable and require no Node process, external asset host, or package installation to launch. The V2 Python APIs, ledger and calculations remain in service. The browser smoke suite verifies the native controls, keyboard workflow and scoped views in the packaged build.

[Design tokens and accessibility](DESIGN_SYSTEM.md) · [Geographic implementation and attribution](../reference/MAP_GEOGRAPHY.md) · [Third-party inventory](../../THIRD_PARTY.md)
