"""Server-rendered Global Intelligence workspace and no-GPU evidence table."""
from html import escape
import json
from urllib.parse import urlencode

from geo import SCREENING_RADII_KM, geography_data

ASSETS = {
    "geo.css": "text/css",
    "geo.js": "text/javascript",
    "earth-land.json": "application/json",
}
MILESTONES = ((0, "Alert"), (24, "USGS report"), (48, "Stale feed"), (384, "Disclosure"))


def _e(value):
    return escape(str(value), quote=True)


def _link(path, context, **changes):
    base = {k: v for k, v in context.items() if k != "radius"}
    return _e(f"{path}?{urlencode(base | changes)}")


def _hidden(context, ignore):
    return "".join(f'<input type="hidden" name="{_e(key)}" value="{_e(value)}">'
                   for key, value in context.items() if key not in ignore)


def _distance(point):
    km = point["distance_km"]
    if km is None:
        return "Distance unavailable"
    return f"{km:,.1f} km"


def _locations_data(data, context):
    rows = []
    for point in data["locations"]:
        name = _e(point["name"])
        site = point.get("site_id")
        if site:
            href = _link("/global", context, site=site, radius=data["radius_km"])
            selected = ' aria-current="location"' if site == data["selected_site"] else ""
            label = f'<a href="{href}"{selected}>{name}</a>'
        else:
            label = f'<span>{name}</span>'
        distance = point["distance_km"]
        if point["kind"] == "alternative":
            state = "Scenario route"
        elif distance is None:
            state = "Awaiting origin"
        else:
            state = "Inside screen" if point["within_screening_radius"] else "Outside screen"
        status = "Fictional site" if point["synthetic"] else "Public area"
        rows.append(f'''<tr data-location="{_e(point["id"])}">
          <th scope="row">{label}<small>{_e(point["location_precision"])}</small></th>
          <td>{_e(status)}</td><td>{_distance(point) if distance is not None else "Unavailable"}</td>
          <td class="{("geo-alert" if point["within_screening_radius"] else "")}">{state}</td>
          <td><button type="button" data-focus="{_e(point["id"])}" hidden>Locate</button></td>
        </tr>''')
    return "".join(rows) or '<tr><td colspan="5">No mapped locations for this case.</td></tr>'


def _incident(data):
    incident = data["incident"]
    if not incident:
        return '<h2>Initial earthquake alert</h2><p>The replay has no verified origin at this checkpoint.</p>'
    return f'''<p class="geo-event-type"><span></span> EARTHQUAKE</p>
      <h2>{_e(incident["name"])}</h2>
      <div class="geo-event-value"><strong>M {incident["magnitude"]:.1f}</strong><span>USGS reported magnitude</span></div>
      <dl class="geo-event-dl">
        <div><dt>Origin solution time</dt><dd>{_e(incident["effective_at"])}</dd></div>
        <div><dt>Screening origin</dt><dd>{incident["latitude"]:.2f}° N · {incident["longitude"]:.2f}° E</dd></div>
      </dl>
      <details id="incident-source"><summary>Inspect origin and evidence</summary>
        <p class="geo-muted">{_e(incident["origin_contributor"])}, {_e(incident["origin_revision_kind"])}.
        This solution reports M{incident["origin_solution_magnitude"]:.1f} and depth
        {incident["origin_solution_depth_km"]:g} km. Origin version
        <time>{_e(incident["origin_version_at"])}</time>.</p>
        <p><a href="{_e(incident["source_url"])}" target="_blank" rel="noopener noreferrer">USGS catalog</a>
        · <a href="{_e(incident["report_source_url"])}" target="_blank" rel="noopener noreferrer">April 3 USGS report</a></p>
      </details>'''


def _scenario(data, context):
    finance = data["finance"]
    site = next((item["name"] for item in data["locations"] if
                 item.get("site_id") == data["selected_site"]), data["selected_site"])
    if not finance:
        return f'<h2>{_e(site)}</h2><p class="geo-muted">No baseline procurement model for this site.</p>'
    cost = f'${finance["cost"]:,.0f}'
    baseline = f'${finance["baseline"]:,.0f}'
    path = _link("/", context) + "#decision-title"
    return f'''<h2>{_e(site)} scenario</h2>
      <div class="geo-comparison">
        <div><span>No order</span><strong>{baseline}</strong></div>
        <div><span>Recommended plan</span><strong>{cost}</strong></div>
      </div>
      <p class="geo-muted">{finance["days"]} assumed days · {finance["order"]:,} lots · simulated USD</p>
      <div class="geo-links"><a href="{path}">Investigate selected site</a>
        <a href="{_link("/global", context, days=6, radius=data["radius_km"])}">Compare 6 days</a>
        <a href="{_link("/global", context, days=14, radius=data["radius_km"])}">Compare 14 days</a></div>'''


def _dependencies(data):
    if not data["dependencies"]:
        return '<p class="geo-muted">No linked records at this checkpoint.</p>'
    return '<ul class="geo-trails">' + "".join(
        f'<li><strong>{_e(edge["source_name"])}</strong> { _e(edge["kind"]) } '
        f'<strong>{_e(edge["target_name"])}</strong> '
        f'<small>{_e(edge.get("evidence_id") or "No attached evidence")}</small></li>'
        for edge in data["dependencies"]
    ) + "</ul>"


def _public_evidence(data):
    public = [point for point in data["locations"] if point["kind"] == "public"]
    if not public:
        return ""
    rows = "".join(
        f'<li><strong>{_e(point["name"])}</strong> · {_e(point["source_section"])}. '
        f'<a href="{_e(point["source_url"])}" target="_blank" rel="noopener noreferrer">Filing</a> · '
        f'<a href="{_e(point["coordinate_source"])}" target="_blank" rel="noopener noreferrer">Coordinate source</a></li>'
        for point in public
    )
    disclosures = "".join(
        f'<li>FY2023 company-reported revenue: <strong>{item["value"]:,} {_e(item["unit"])}</strong>. '
        f'<a href="{_e(item["source_url"])}" target="_blank" rel="noopener noreferrer">SEC filing</a></li>'
        for item in data["disclosures"]
    )
    return f'''<details><summary>Public facility and financial references</summary>
    <ul class="geo-trails">{rows}{disclosures}</ul>
    <p class="geo-muted">These records describe public corporate context. The modeled facilities, orders and supply routes are fictional.</p>
    </details>'''


def render_global(view, plan, context, *, radius_km=100):
    data = geography_data(view, plan, radius_km)
    nav = "".join(
        f'<a href="{_link("/global", context, hours=hour, radius=radius_km)}" '
        f'{("aria-current=step" if hour == data["hours"] else "")}>'
        f'<strong>T+{hour}h</strong><span>{label}</span></a>' for hour, label in MILESTONES
    )
    options = "".join(f'<option value="{radius}" {("selected" if radius == radius_km else "")}>'
                      f'{radius} km</option>' for radius in SCREENING_RADII_KM)
    health = "".join(f'<li><span>{_e(row["name"])}</span><strong>{_e(str(row["state"]).capitalize())}</strong></li>'
                     for row in data["source_health"]) or '<li>No source checks for this case.</li>'
    payload = _e(json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Global Intelligence · ATLAS</title>
  <link rel="stylesheet" href="/static/geo.css">
  <script defer src="/static/geo.js"></script>
</head>
<body class="geo-page">
  <a class="geo-skip" href="#geo-content">Skip to map</a>
  <header class="geo-header">
    <a class="geo-brand" href="{_link("/", context)}">ATLAS</a>
    <nav aria-label="Workspaces"><a href="{_link("/", context)}">Command Center</a>
      <a href="{_link("/global", context, radius=radius_km)}" aria-current="page">Global Intelligence</a>
      <a href="{_link("/", context)}#evidence">Investigations</a></nav>
    <span class="geo-offline">Offline replay</span>
  </header>
  <main id="geo-content" class="geo-main">
    <div class="geo-title"><div><h1>Global Intelligence</h1>
    <p>Screen geographic exposure and trace the business records behind it.</p></div>
    <time datetime="{_e(data["as_of"])}">{_e(data["as_of"].replace("T", " ").replace("Z", " UTC"))}</time></div>
    <nav class="geo-clock" aria-label="Historical replay checkpoints">{nav}</nav>
    <div class="geo-layout">
      <section class="geo-map-card" aria-labelledby="geo-map-title" data-geo-globe data-auto-mount>
        <header class="geo-map-header"><div><h2 id="geo-map-title">Geographic exposure</h2>
           <p id="geo-engine" role="status">Geographic screening is available in the location table.</p></div>
          <div class="geo-toolbar" aria-label="Map controls" data-map-controls hidden>
            <button type="button" data-map-mode="3d" aria-pressed="true">3D</button>
            <button type="button" data-map-mode="2d" aria-pressed="false">2D</button>
            <button type="button" aria-label="Zoom in" data-map-zoom="1">+</button>
            <button type="button" aria-label="Zoom out" data-map-zoom="-1">−</button>
            <button type="button" data-map-reset>Reset</button>
          </div>
        </header>
        <div class="geo-stage" data-map-stage hidden>
          <div class="geo-stage-search" data-map-search hidden>
            <form data-geo-search-form><label class="geo-sr" for="geo-search">Find an incident or location</label>
              <input id="geo-search" type="search" autocomplete="off" list="geo-search-options" placeholder="Find a location">
              <datalist id="geo-search-options"></datalist><button type="submit">Locate</button>
            </form>
          </div>
          <canvas id="geo-webgl" aria-label="Interactive geographic globe, use arrows to rotate" tabindex="0"></canvas>
          <canvas id="geo-overlay" aria-hidden="true"></canvas>
          <div class="geo-stage-meta"><span>Natural Earth</span><span id="geo-view-mode"></span></div>
        </div>
        <noscript><p class="geo-muted">Use the location and exposure table below.</p></noscript>
        <footer class="geo-map-footer">
          <form method="get" action="/global">{_hidden(context, {"radius"})}
            <label for="geo-radius">Screening radius</label>
            <select name="radius" id="geo-radius">{options}</select><button type="submit">Apply</button>
          </form>
          <fieldset data-map-layers hidden><legend>Layers</legend>
            <label><input type="checkbox" data-map-layer="incidents" checked> Incidents</label>
            <label><input type="checkbox" data-map-layer="facilities" checked> Sites</label>
            <label><input type="checkbox" data-map-layer="paths" checked> Routes</label>
            <label><input type="checkbox" data-map-layer="radius" checked> Radius</label>
            <label><input type="checkbox" data-map-layer="finance"> Finance</label>
          </fieldset>
        </footer>
        <template data-map-payload>{payload}</template>
      </section>
      <aside class="geo-sidebar" aria-label="Selected incident and scenario">
        <section class="geo-panel geo-incident">{_incident(data)}</section>
        <section class="geo-panel">{_scenario(data, context)}</section>
        <section class="geo-panel geo-health"><h2>Source health</h2><ul>{health}</ul></section>
      </aside>
    </div>
    <div class="geo-bottom">
      <section class="geo-panel" aria-labelledby="geo-exposure-title"><h2 id="geo-exposure-title">Location exposure</h2>
        <p class="geo-muted">{_e(data["dependence_note"])}</p>
        <div class="geo-table" tabindex="0" role="region" aria-label="Location exposure table">
        <table><thead><tr><th scope="col">Location</th><th scope="col">Type</th><th scope="col">Distance</th>
          <th scope="col">Screen</th><th scope="col">Map</th></tr></thead><tbody>{_locations_data(data, context)}</tbody></table>
        </div>
        {_public_evidence(data)}
      </section>
      <section class="geo-panel"><h2>Business links</h2>{_dependencies(data)}
        <p class="geo-muted">Dotted map routes represent fictional alternatives. Inspect the case before evaluating capacity or lead time.</p>
        <a href="{_link("/", context)}#sites">Open site dependencies</a>
      </section>
    </div>
  </main>
</body>
</html>'''
