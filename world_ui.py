"""Global data-driven workspaces. The separately maintained presentation is untouched."""
from html import escape
import json
from urllib.parse import urlencode
from uuid import uuid4

from world import REGIONS, distance_km, traverse

TABS = (("globe", "Global overview"), ("feed", "Intelligence feed"), ("entities", "Entity explorer"),
        ("graph", "Relationships"), ("investigate", "Investigations"), ("scenario", "Scenario lab"),
        ("decisions", "Decision center"))
DOMAINS = {
    "natural-hazards": "Natural disasters", "maritime": "Maritime logistics", "energy": "Energy infrastructure",
    "trade": "Economics and trade", "humanitarian": "Humanitarian response",
    "civilian-relief-logistics": "Civilian relief logistics", "enterprise": "Enterprise operations",
    "environment": "Environmental intelligence", "transportation": "Transportation",
    "manufacturing": "Manufacturing reference",
}


def e(value):
    return escape(str(value), quote=True)


def href(params, **overrides):
    return "/world?" + e(urlencode({key: value for key, value in (params | overrides).items() if value is not None}))


def _hidden(values):
    return "".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">' for key, value in values.items()
                   if value is not None)


def _source(item):
    reference = item.get("source_url")
    return f'<a href="{e(reference)}" rel="noreferrer">Open source</a>' if reference else "Local exercise record"


def _chip(item):
    classification = "Synthetic exercise" if item["classification"] == "synthetic" else "Public evidence"
    return f'<span class="chip">{classification}</span>'


def _event_detail(event, snapshot, params):
    if not event:
        in_focus = []
        seen = set()
        for item in snapshot["events"]:
            if item["domain"] in seen:
                continue
            seen.add(item["domain"])
            metadata = DOMAINS.get(item["domain"], item["domain"])
            category = "Exercise" if item["classification"] == "synthetic" else "Public evidence"
            in_focus.append(f'<li><small>{e(metadata)} · {category}</small>'
                            f'<a href="{href(params, event=item["id"])}">{e(item["name"])}</a></li>')
            if len(in_focus) == 6:
                break
        records = "".join(in_focus) or "<li>No events at this cutoff.</li>"
        return (f'<section class="panel event-detail"><h2>Events in view</h2>'
                f'<ul class="world-item-list world-in-focus">{records}</ul>'
                f'<p><a href="{href(params, tab="feed")}">Open intelligence feed</a></p></section>')
    visible = {row["id"]: row for row in snapshot["entities"]}
    related = traverse(snapshot, event["id"], "downstream")["relationships"]
    selected = set(ref for edge in related for ref in edge["evidence_ids"])
    sources = "".join(f'<li>{e(visible[ref]["name"])} · {_source(visible[ref])}</li>' for ref in sorted(selected)
                      if ref in visible)
    scenarios = (f'<a href="{href(params, tab="scenario")}">Compare scenarios</a>'
                 if event["attributes"].get("scenario_models") else "")
    return f"""<section class="panel event-detail" aria-label="Selected event">
      {_chip(event)} <span class="muted">{e(DOMAINS.get(event["domain"], event["domain"]))}</span>
      <h2>{e(event["name"])}</h2><p>{e(event.get("description", ""))}</p>
      <p class="muted">Available at {e(event["available_at"][:19])} UTC · {e(event["verification"])}</p>
      <p>{_source(event)}</p><ul>{sources}</ul>
      <div class="button-group"><a href="{href(params, tab="graph", entity=event["id"])}">Trace dependencies</a>
        <a href="{href(params, tab="investigate")}">Investigate</a>{scenarios}</div></section>"""


def _globe(snapshot, event, params):
    entities = {item["id"]: item for item in snapshot["entities"]}
    event_ids = {item["id"] for item in snapshot["events"]}
    mapped = [item for item in snapshot["entities"] if item.get("coordinates") is not None and
              item["kind"] in ("event", "location", "infrastructure", "asset", "organization") and
              (item["kind"] != "event" or item["id"] in event_ids)]

    def marker(item):
        return {"id": item["id"], "name": item["name"], "kind": "incident" if item["kind"] == "event" else "public",
                "longitude": item["coordinates"][0], "latitude": item["coordinates"][1], "site_id": item["id"]}

    selected = event["id"] if event else None
    incident = marker(event) if event and event.get("coordinates") is not None else None
    links = [{"from": row["origin_id"], "to": row["target_id"]} for row in snapshot["relationships"]
             if row["origin_id"] in entities and row["target_id"] in entities]
    payload = {"incident": incident, "selected_site": selected,
               "locations": [marker(row) for row in mapped if not incident or row["id"] != selected],
               "paths": links, "radius_km": 100, "finance": None}
    safe = json.dumps(payload, ensure_ascii=False).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    table = []
    for item in mapped:
        identifier, label = item["id"], item["name"]
        target = href(params, event=identifier) if item["kind"] == "event" else href(params, tab="entities", entity=identifier)
        distance = f'{distance_km(event["coordinates"], item["coordinates"]):,.1f} km' if incident else ""
        table.append(f'<li data-location="{e(identifier)}"><a href="{target}">{e(label)}</a>'
                     f'<span class="muted"> · {e(item["kind"])} · {e(DOMAINS.get(item["domain"], item["domain"]))}'
                     f'{(" · " + distance) if distance else ""}</span></li>')
    return f"""<div class="world-map-grid"><section class="world-globe" data-geo-globe data-auto-mount
      aria-label="Global event globe">
    <div class="world-map-header"><h2>Global globe</h2><div class="geo-toolbar" data-map-controls hidden>
       <button type="button" data-map-mode="3d">3D</button><button type="button" data-map-mode="2d">2D</button>
       <button type="button" data-map-zoom="1" aria-label="Zoom in">+</button>
       <button type="button" data-map-zoom="-1" aria-label="Zoom out">−</button>
       <button type="button" data-map-reset>Reset view</button></div></div>
    <div class="geo-map-stage" data-map-stage><canvas id="geo-webgl" tabindex="0" aria-label="Global event map"></canvas>
      <canvas id="geo-overlay" aria-hidden="true"></canvas><span id="geo-engine">Location list available below</span></div>
    <div class="world-map-footer" data-map-layers hidden>
      <label><input type="checkbox" data-map-layer="incidents" checked> Events</label>
      <label><input type="checkbox" data-map-layer="facilities" checked> Locations</label>
      <label><input type="checkbox" data-map-layer="paths" checked> Documented links</label>
      <label><input type="checkbox" data-map-layer="radius" checked> Screening circle</label>
      <span>Natural Earth</span></div>
    <p class="world-map-note" id="geo-status" aria-live="polite">Drag to rotate. Use 2D or the list below for an alternative.</p>
    <template data-map-payload>{safe}</template></section>{_event_detail(event, snapshot, params)}</div>
    <section class="panel linked-locations"><h2>Mapped records</h2>
    <p>Distances are geographic screening only. Select a record to inspect it.</p>
    <ul class="world-item-list">{"".join(table) or "<li>No coordinates at this cutoff.</li>"}</ul></section>"""


def _scenario(state, event, params, csrf, result, models):
    if not event:
        labels = {model["id"]: model["label"] for model in models}
        options = []
        for item in state["events"]:
            for model in item["attributes"].get("scenario_models", ()):
                if model in labels:
                    link = href(params, event=item["id"], model=model)
                    options.append(f'<li><a href="{link}">{e(labels[model])}</a> · {e(item["name"])}</li>')
        available = "".join(options) or "<li>No registered exercises are available in this view.</li>"
        return (f'<section class="panel"><h2>Domain exercises</h2>'
                f'<ul class="world-item-list">{available}</ul></section>')
    allowed = {item for item in event["attributes"].get("scenario_models", [])}
    model = next((item for item in models if result and item["id"] == result["model_id"]), None)
    options = "".join(f'<option value="{e(item["id"])}" {"selected" if model and item["id"] == model["id"] else ""}>'
                      f'{e(item["label"])}</option>' for item in models if item["id"] in allowed)
    if not options:
        return '<section class="panel"><h2>Scenario lab</h2><p>This event has no registered comparison model.</p></section>'
    common = {key: params.get(key) for key in ("cutoff", "event", "domain", "region", "role")}
    chooser = f"""<section class="panel"><h2>Scenario lab</h2>
      <p>Compare explicit exercise assumptions against the selected event.</p>
      <form action="/world" class="scenario-form">{_hidden(common | {"tab":"scenario"})}
      <label>Domain model<select name="model">{options}</select></label><button>Open model</button></form></section>"""
    if model is None:
        return chooser
    fields = "".join(f'<label>{e(field["label"])} ({e(field["unit"])})<input name="x_{e(field["name"])}" '
                     f'type="number" step="1" min="{field["min"]}" max="{field["max"]}" '
                     f'value="{e(result["inputs"][field["name"]])}" required></label>' for field in model["inputs"])
    rows = []
    for option in result["options"]:
        metrics = ", ".join(f'{name.replace("_", " ")} {metric:,}' if type(metric) in (int, float) else
                            f'{name.replace("_", " ")} {metric}' for name, metric in option["metrics"].items())
        rows.append(f'<tr><th>{e(option["label"])}</th><td>{"Feasible" if option["feasible"] else "Infeasible"}</td>'
                    f'<td>{e(metrics)}</td></tr>')
    proposal = ""
    if params["role"] == "analyst":
        model_values = {f'x_{name}': value for name, value in result["inputs"].items()}
        proposal = f"""<form action="/world/propose" method="post" class="scenario-form">
          {_hidden(common | model_values | {"model":model["id"],"csrf":csrf,"request_id":uuid4().hex})}
          <label>Decision rationale<input name="rationale" maxlength="480" required></label>
          <label>Replace proposal ID <input name="supersedes" autocomplete="off"></label><button>Submit scenario</button></form>"""
    picked = next((item["label"] for item in result["options"] if item["id"] == result["recommendation"]), "No feasible action")
    assumptions = "".join(f'<li>{e(item)}</li>' for item in result.get("assumptions", []))
    return chooser + f"""<section class="panel"><h2>{e(model["label"])}</h2>
      <form class="scenario-form" action="/world">
      {_hidden(common | {"tab":"scenario","model":model["id"]})}{fields}
      <button>Run comparison</button></form>
      <h3>{e(picked)}</h3><p>{e(result["status"])} · Synthetic planning output</p>
      <div class="table-scroll"><table><thead><tr><th>Option</th><th>Feasibility</th><th>Metrics</th></tr></thead>
      <tbody>{"".join(rows)}</tbody></table></div><details><summary>Assumptions and units</summary><ul>{assumptions}</ul></details>
      {proposal}</section>"""


def _ledger(rows, params, csrf):
    entries = []
    for row in rows:
        review = row.get("review")
        common = {key: params.get(key) for key in ("cutoff", "role", "event", "domain", "region")}
        markup = f'<p>{e(review["verdict"].capitalize())} · {e(review["rationale"])}</p>' if review else "<p>Awaiting review.</p>"
        if row.get("active"):
            markup += '<p><strong>Active simulated decision</strong></p>'
        if params["role"] == "reviewer" and not review:
            common_fields = common | {"proposal":row["id"],"csrf":csrf,
                                      "request_id":uuid4().hex}
            markup += f"""<form action="/world/review" method="post" class="scenario-form">{_hidden(common_fields)}
            <label>Review note<input name="rationale" required maxlength="480"></label>
            <label>Disposition<select name="verdict"><option value="accepted">Authorize exercise option</option>
            <option value="comparison">Accept for comparison</option><option value="rejected">Reject</option></select></label>
            <button>Record review</button></form>"""
        if row["outcome"]:
            outcome = row["outcome"]["observed"]
            markup += f'<p>Simulated outcome {e(outcome["observed"])} {e(outcome["unit"])} · {e(row["outcome"]["rationale"])}</p>'
        elif row["active"] and params["role"] == "reviewer":
            metrics = "".join(f'<option value="{e(item["id"])}">{e(item.get("label", item["id"]))} ({e(item["unit"])})</option>'
                              for item in row["result"].get("outcome_metrics", ()) if isinstance(item, dict))
            if metrics:
                markup += f"""<form action="/world/outcome" method="post" class="scenario-form">
                {_hidden(common | {"proposal":row["id"],"csrf":csrf,"request_id":uuid4().hex})}
                <label>Outcome metric<select name="metric">{metrics}</select></label>
                <label>Exercise observation<input name="observed" type="number" min="0" required></label>
                <label>Reason<input name="rationale" maxlength="480" required></label><button>Record outcome</button></form>"""
        entries.append(f'<article><h3>{e(row["model_id"].replace("-", " "))}</h3><p>{e(row["rationale"])}</p>'
                       f'<p class="muted">Proposal {e(row["id"])} · As of {e(row["as_of"][:19])} UTC</p>{markup}</article>')
    return '<section class="panel"><h2>Decision center</h2>' + (
        "".join(entries) if entries else "<p>No decision records at this cutoff.</p>") + '</section>'


def render_world(snapshot, params, *, csrf, models, selected=None, simulation=None, answer=None,
                 ledger=(), notice=None, thread=None):
    current = params["tab"]
    base = {key: params.get(key) for key in ("cutoff", "domain", "region", "event", "role")}
    tabs = "".join(f'<a href="{href(base,tab=key)}" {"aria-current=page" if current == key else ""}>{label}</a>'
                   for key, label in TABS)
    labels = DOMAINS | {key: key.replace("-", " ").capitalize() for key in snapshot["domains"] if key not in DOMAINS}
    choices = "".join(f'<option value="{e(domain)}" {"selected" if domain == params.get("domain") else ""}>'
                      f'{e(label)}</option>' for domain, label in labels.items())
    regions = "".join(f'<option value="{key}" {"selected" if key == params.get("region") else ""}>'
                      f'{e(item[0])}</option>' for key, item in REGIONS.items())
    event_links = "".join(
        f'<li>{_chip(item)} <a href="{href(base,event=item["id"],tab="globe")}">{e(item["name"])}</a>'
        f'<span class="muted"> · {e(DOMAINS.get(item["domain"], item["domain"]))} · {e(item["available_at"][:10])}</span></li>'
        for item in snapshot["events"])
    selected = next((row for row in snapshot["events"] if row["id"] == selected), None)
    body = ""
    if current == "globe":
        body = _globe(snapshot, selected, base)
    elif current == "feed":
        body = '<section class="panel"><h2>Visible events</h2><ul class="world-item-list">' + (event_links or "<li>No events at this cutoff.</li>") + '</ul></section>'
        body += f"""<section class="panel"><h2>Register an event package</h2><form action="/world/import" method="post"
           enctype="multipart/form-data" class="scenario-form">{_hidden(base | {"csrf":csrf})}
           <label>Registry JSON<input name="inventory_file" type="file" accept="application/json,.json" required></label>
           <button>Validate and register</button></form><p>Uploaded claims stay unverified until separately reviewed.</p></section>"""
    elif current in ("entities", "graph"):
        root = params.get("entity") or (selected["id"] if selected else None)
        chosen = next((item for item in snapshot["entities"] if item["id"] == root), None)
        direction = params.get("direction", "downstream")
        filters = f'<a href="{href(base,tab="graph",entity=root,direction="upstream")}">Upstream</a> · <a href="{href(base,tab="graph",entity=root,direction="downstream")}">Downstream</a>'
        entries = []
        term = params.get("q", "").casefold()
        if current == "graph" and chosen:
            related = traverse(snapshot, root, direction)
            lookup = {item["id"]: item for item in snapshot["entities"]}
            for row in related["relationships"]:
                proof = " · ".join(f'<a href="{href(base,tab="entities",entity=identifier)}">{e(lookup[identifier]["name"])}</a>'
                                   for identifier in row["evidence_ids"])
                origin, target = (lookup[row[key]] for key in ("origin_id", "target_id"))
                entries.append(f'<li class="world-edge"><div><a class="world-node" '
                               f'href="{href(base, tab="graph", entity=origin["id"], direction=direction)}">{e(origin["name"])}</a>'
                               f'<span class="world-edge-kind">{e(row["name"])} <span aria-hidden="true">→</span></span>'
                               f'<a class="world-node" href="{href(base, tab="graph", entity=target["id"], direction=direction)}">'
                               f'{e(target["name"])}</a></div><small>Evidence · {proof}</small></li>')
        else:
            entities = [row for row in snapshot["entities"] if not term or term in " ".join(
                [row["name"], row["id"], *row.get("aliases", [])]).casefold()]
            entries = [f'<li><a href="{href(base,tab="entities",entity=row["id"])}">{e(row["name"])}</a> · {e(row["kind"])}</li>'
                       for row in entities]
        description = (f'<h2>{e(chosen["name"])}</h2>{_chip(chosen)}<p>{e(chosen.get("description", ""))}</p>'
                       f'<p>{_source(chosen)} · {filters}</p>') if chosen else ""
        body = f"""<section class="panel">{description}<h2>{"Relationship graph" if current == "graph" else "Entity explorer"}</h2>
           <form action="/world" class="scenario-form">{_hidden(base | {"tab":"entities"})}
           <label>Find an entity<input name="q" type="search" maxlength="160" value="{e(params.get('q',''))}"></label>
           <button>Find</button></form><ul class="world-item-list">{"".join(entries) or "<li>No visible relationships.</li>"}</ul></section>"""
    elif current == "investigate":
        output = ""
        if answer:
            refs = "".join(f'<li>{e(row.get("title") or row.get("name"))} · '
                           + (f'<a href="{e(row["url"])}">Source</a>' if row.get("url") else _source(row))
                           + "</li>" for row in answer.get("citations", []))
            claims = "".join(f'<li><strong>{e(claim["kind"].capitalize())}</strong> {e(claim["text"])}</li>'
                             for claim in answer["claims"][1:])
            evidence = f'<h3>Sources and records</h3><ul>{refs}</ul>' if refs else ""
            output = (f'<article class="world-answer"><h3>{e(answer["status"].capitalize())}</h3>'
                      f'<p>{e(answer.get("answer",""))}</p>'
                      + (f'<ul>{claims}</ul>' if claims else "") + evidence + '</article>')
        body = f"""<section class="panel"><h2>AI Analyst</h2><p>Ask about visible events, geography, evidence, discrepancies or scenario options.</p>
        <p class="muted">Mode: {e(snapshot["analysis_mode"])}</p>
        <form action="/world" class="scenario-form">{_hidden(base | {"tab":"investigate","thread":thread})}
          <label>{"Follow-up question" if thread else "Investigation question"}<input type="search" name="q" maxlength="420" required></label>
          <button>Investigate</button></form>{output}</section>"""
    elif current == "scenario":
        body = _scenario(snapshot, selected, params, csrf, simulation, models)
    elif current == "decisions":
        body = _ledger(ledger, params, csrf)
    action = f'<p class="flash" role="status">{e(notice)}</p>' if notice else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>ATLAS · Global Intelligence &amp; Decision Platform</title>
    <link rel="stylesheet" href="/atlas.css"><link rel="stylesheet" href="/static/geo.css">
    <link rel="stylesheet" href="/core-v2.css"><link rel="stylesheet" href="/world.css">
    <script defer src="/static/geo.js"></script></head><body class="world-page">
    <a class="skip-link" href="#main">Skip to intelligence</a><header class="world-header">
    <div class="container"><a href="/" class="brand">ATLAS</a><span>Global Intelligence &amp; Decision Platform</span>
    <a href="/sources">Source health</a><a href="/manufacturing">Manufacturing reference</a></div>
    <nav class="container workspace-nav" aria-label="Intelligence workspaces">{tabs}</nav></header>
    <main id="main" class="container"><header class="world-hero"><div>
      <h1>{e(dict(TABS)[current])}</h1><p>{len(snapshot["events"])} visible events · {len(snapshot["domains"])} domains · Offline replay</p>
      </div><form method="get" action="/world" class="world-filter">{_hidden({"tab":current})}
      <label>UTC cutoff<input name="cutoff" size="24" value="{e(params['cutoff'].replace('.000000Z', 'Z'))}"></label>
      <label>Domain<select name="domain"><option value="">All domains</option>{choices}</select></label>
      <label>Region<select name="region" aria-label="Region"><option value="">World</option>{regions}</select></label>
      <label>Demo persona<select name="role"><option value="analyst">Analyst</option><option value="reviewer" {"selected" if params["role"]=="reviewer" else ""}>Reviewer</option></select></label>
      <button>Apply</button></form></header>{action}{body}
    <footer>Public reports are source-linked. Simulations and approvals are exercises.</footer></main></body></html>"""
