# Offline geography

The V3 workspace uses one point-selection model for its globe and flat map. Both use local geographic assets and the current registry snapshot. The globe uses an orthographic projection and a WebGL fragment shader. The flat view draws an equirectangular overview with latitude-adjusted horizontal scaling at local zoom. The map fills the available workspace without a fixed stage height.

## Sources and preparation

`static/v3-earth.json` is packed from Natural Earth v5.1.2. It includes global 1:110m country geometry, seven neighboring European countries at 1:50m for regional context, and 1:10m country geometry for Portugal and the Netherlands. It includes a bounded subset of 1:10m urban footprints around Lisbon, Porto, Faro, Rotterdam, Amsterdam, and Eindhoven. These are cartographic reference layers. They are independent of the date selected in the intelligence timeline. [Pinned source data](https://github.com/nvkelso/natural-earth-vector/tree/v5.1.2/geojson) · [Public-domain terms](https://www.naturalearthdata.com/about/terms-of-use/)

`build_v3_earth.py` checks each input SHA-256 before packing. The script keeps relevant geometry, rounds coordinates to four decimal degrees, and simplifies the local urban outlines using a 0.001° tolerance. The current packed asset SHA-256 is `7dd51626eed8a87efbb1c0fdc6994544e9b143044e3e1bfeb4addf00c463db04`. The browser's map attribution opens the Natural Earth terms.

```sh
python3 -B -m scripts.build_v3_earth /path/to/pinned-geojson static/v3-earth.json
```

Provide `ne_110m_admin_0_countries.geojson`, `ne_50m_admin_0_countries.geojson`, `ne_10m_admin_0_countries.geojson`, and `ne_10m_urban_areas.geojson` from the pinned source.

## Map behavior

- Coarse geography is textured once for each palette and boundary setting. At close zoom, the renderer uses projected source vectors directly and filters off-screen rings by geographic bounds. The result stays crisp as the camera moves from the world to a city.
- Event markers carry admitted public or synthetic classification. Marker rendering clusters nearby points and places selected labels before general place names. Documented links show registry relationships between visible geographic points. They are schematic. Route observations or travel directions require a separate source.
- Drag to pan, use the wheel or the zoom buttons, or focus the map and use the arrow keys, plus, minus, and Home. Use the **Map locations** button for keyboard selection. The boundaries layer supports picking a country by clicking its geometry. Detailed location briefings are available for the two configured countries and their six cities.
- Reduced-motion settings snap camera focus changes. Rendering is driven by changes, camera transitions, or resizes. The map cancels scheduled frames when the tab is hidden.
- WebGL failure switches to the flat map. If the local geography file is also unavailable, the fallback retains its grid, coordinates, selection controls, and admitted event and location points. It reports the missing boundaries in the attribution area.
- The approximately 55-pixel scale bar measures a short horizontal distance at the map center using a spherical Earth radius. Distances and generalized boundaries support browsing and broad screening. Metro outlines provide background context. Street-by-street basemaps, turn-by-turn navigation, administrative determination, and precise surveying are outside this release.

## Browser verification

With the optional browser requirements and Chrome installed:

```sh
python3 -B -m scripts.v3_geo_smoke --report /tmp/atlas-v3-map-runtime.json
```

Chrome on the Apple M5 Metal renderer exercised the real application static responses under its Content Security Policy. At 1512 × 982, the checks covered the globe, Portugal selection, 2D Lisbon marker selection, keyboard panning, zoom, layer controls and the light palette. The 393 × 852 check disabled WebGL and blocked the local boundary file. Selecting Rotterdam still worked and the viewport stayed within its width.

The isolated map harness measured a 57.5 ms mount and a 77.7 ms paint mark from navigation. Across 60 scripted rotation frame intervals, median and p95 both measured 16.7 ms. The browser made 14 loopback requests across the two contexts. These are map-harness measurements. [Raw timing](../../evaluation/v3-map-runtime.json)

## 3.3 regional island layer

The 50 layer includes 15 regional replacements from QGIS world_map.gpkg, generalized Natural Earth v4.1.0 1:10m. See regional_islands in static/v3-earth.json for provenance. Run build_island_detail.py with the original base, QGIS GeoPackage and output path. GDAL only applies to rebuilding. Cuba uses 1,059 vertices across 41 rings at regional scale. Coordinates are for display only.
