"""Navigation and supplemental server-rendered case workspaces."""
from html import escape as e
from secrets import token_urlsafe
from urllib.parse import urlencode

NAV = (("/world", "Global Intelligence"), ("/manufacturing", "Manufacturing reference"),
       ("/global", "Reference map"), ("/ontology", "Reference relationships"),
       ("/investigate", "Investigations"), ("/cases", "Intelligence cases"), ("/lab", "Simulation Lab"),
       ("/decisions", "Decisions"), ("/data", "Data & health"), ("/story", "Guided demo"))


def navigation(context, path):
    return "".join(f'<a href="{e(route + "?" + urlencode({"role": context.get("role", "analyst")} if route in ("/cases", "/world") else context))}"'
                   f'{(" aria-current=page" if route == path else "")}>{label}</a>'
                   for route, label in NAV)


def page(title, context, content, *, path, css=""):
    links = navigation(context, path)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} | ATLAS</title>
<link rel="stylesheet" href="/atlas.css"><link rel="stylesheet" href="/core-v2.css">{css}</head><body>
<a class="skip-link" href="#main">Skip to workspace</a><header class="masthead"><div class="mast-inner">
<a class="brand" href="/"><span class="brand-icon" aria-hidden="true"></span>ATLAS</a>
<nav class="mast-nav" aria-label="Workspaces">{links}</nav></div></header>
<main class="container" id="main"><div class="hero"><div><h1>{e(title)}</h1></div></div>{content}</main>
</body></html>"""


def ontology_page(view, context, selection=None, direction="downstream", *, csrf=""):
    from ontology import traverse
    graph = view["ontology"]
    objects = {row["id"]: row for row in graph["objects"]}
    root = selection or view["site"]["id"]
    hidden = "".join(f'<input type="hidden" name="{e(key)}" value="{e(str(value))}">'
                     for key, value in context.items())
    options = "".join(f'<option value="{e(row["id"])}" {"selected" if row["id"] == root else ""}>'
                      f'{e(row["label"])} · {e(row["kind"])}</option>' for row in objects.values())
    if root not in objects:
        root = next(iter(objects), None)
    result = traverse(graph, root, direction) if root else {"relationships": [], "orders": [], "has_cycle": False}
    rows = "".join(f'<li><strong>{e(objects[row["origin_id"]]["label"])}</strong> '
                   f'{e(row["kind"])} <strong>{e(objects[row["target_id"]]["label"])}</strong>'
                   f'<span class="muted"> · {e(row["verification"])}'
                   + (f' · <a href="/?{e(urlencode(context))}#evidence-{e(row["evidence_id"])}">Evidence</a>'
                      if row["evidence_id"] else "")
                   + '</span></li>'
                   for row in result["relationships"])
    body = f"""<p>{e(view['site']['name'])} · T+{view['hours']}h</p><section class="panel graph-workspace">
<form method="get" action="/ontology" class="scenario-form">{hidden}
<label>Entity<select name="entity">{options}</select></label><label>Direction<select name="direction">
<option value="downstream">Downstream</option><option value="upstream" {"selected" if direction == "upstream" else ""}>Upstream</option>
</select></label><button>Trace dependencies</button></form></section>
<section class="panel"><h2>Linked relationships</h2><p>{len(result["orders"])} distinct customer {"order" if len(result["orders"]) == 1 else "orders"} in this trace.</p>
<ul class="dependencies">{rows or '<li>No visible relationships for this selection.</li>'}</ul>
{'<p>A loop was detected. Each reachable order is counted once.</p>' if result['has_cycle'] else ''}</section>"""
    reviews = []
    for item in view.get("correlations", []):
        sources = "".join(f'<li><a href="{e(row["url"])}" rel="noreferrer">{e(row["title"])}</a> · '
                          f'{e(row["available_at"] or "Unknown time")}</li>' for row in item["evidence"] if row.get("url"))
        audit = "".join(f'<li>{e(row["status"].replace("_", " "))} · T+{row["available_hour"]}h · '
                        f'{e(row["reason"])}</li>' for row in item["reviews"])
        review_form = ""
        if context.get("role") == "reviewer":
            review_form = f"""<form method="post" action="/correlations/review" class="scenario-form">{hidden}
            <input type="hidden" name="csrf" value="{e(csrf)}">
            <input type="hidden" name="request_id" value="{token_urlsafe(18)}">
            <input type="hidden" name="candidate" value="{e(item["id"])}">
            <label>Relevance decision<select name="verdict"><option value="confirmed_relevance">Confirm relevance</option>
              <option value="rejected_relevance">Reject relevance</option></select></label>
            <label>Reason<input name="reason" required maxlength="500"></label><button>Record review</button></form>"""
        reviews.append(f'<article><h3>{e(item["confidence"].capitalize())}</h3><p>{e(item["explanation"])}</p>'
                       f'<p class="muted">{e(item["unknown"])}</p><ul>{sources}</ul>'
                       f'<ul>{audit}</ul>{review_form}</article>')
    body += '<section class="panel"><h2>Evidence associations</h2>' + (
        "".join(reviews) if reviews else '<p>No cross-source associations at this cutoff.</p>') + '</section>'
    return page("Business ontology", context, body, path="/ontology")


def render_stress(context, options, result):
    hidden = "".join(f'<input type="hidden" name="{e(key)}" value="{e(str(value))}">'
                     for key, value in context.items())
    defaults = {"demand_percent": 0, "duration_delta": 0, "recovery_percent": 0, "recovery_day": 7,
                "budget": 500000, "minimum_lots": 0}
    labels = {"demand_percent": "Demand change (%)", "duration_delta": "Disruption change (days)",
              "recovery_percent": "Demand restored by recovery (%)", "recovery_day": "Recovery day",
              "budget": "Budget (USD)", "minimum_lots": "Minimum delivered order lots"}
    controls = "".join(f'<label>{label}<input type="number" step="1" name="{key}" value="{options.get(key, defaults[key])}">'
                       '</label>' for key, label in labels.items())
    failed = ",".join(options.get("failed_suppliers", ()))
    network = result["stress_plan"]
    recommendation = network.get("recommendation") or {}
    projection = result.get("projection")
    projected = ""
    if projection:
        projected = (f'<p>Single-supplier comparison: <strong>{projection["order"]:,} lots</strong> · '
                     f'${projection["savings"]:,.2f} expected modeled savings.</p>')
    chosen = recommendation.get("order", 0)
    amount = recommendation.get("objective_usd")
    value = f'${amount:,.2f}' if amount is not None else "Unavailable"
    status = e(str(network["status"]).replace("_", " ").replace("-", " "))
    suppliers = e(failed)
    body = f"""<section class="panel"><h2>Change operational assumptions</h2>
<form method="get" action="/stress" class="scenario-form">{hidden}{controls}
<label>Unavailable supplier IDs<input name="failed_suppliers" value="{suppliers}" placeholder="harbor, pacific"></label>
<label>Lead-time risk<select name="lead_risk"><option value="0">Fixed</option><option value="1" {"selected" if options.get("lead_risk") else ""}>Distributed</option></select></label>
<button>Run stress scenario</button></form></section>
<section class="panel"><h2>Joint supplier result</h2><p>{status}</p>
<p><strong>{chosen:,} lots</strong> · {value} modeled economic cost</p>{projected}
<p>Demand, shipments, shared constraints and recovery assumptions are synthetic. Open the JSON for the scenario, cash and reversal trace.</p>
<p><a href="/api/stress?{e(urlencode(context | {"failed_suppliers":failed,"lead_risk":int(options.get("lead_risk", False))} | {key: value for key,value in options.items() if key not in ("failed_suppliers","lead_risk")}))}">Download scenario data</a></p></section>"""
    return page("Operational stress testing", context, body, path="/lab")


def render_source_monitor(context, providers):
    rows = []
    for provider in providers:
        name = str(provider.get("label", provider.get("provider", provider.get("id", "Source"))))
        state = str(provider.get("state", provider.get("status", "missing")))
        last_seen = provider.get("verified_at") or "No verified refresh"
        check = provider.get("checked_at") or "No check"
        detail = provider.get("reason") or provider.get("detail") or "Offline monitoring state"
        rows.append(f'<tr><th scope="row">{e(name)}</th><td>{e(state)}</td><td>{e(str(last_seen))}</td>'
                    f'<td>{e(str(check))}</td><td>{e(str(detail))}</td></tr>')
    body = """<section class="panel"><h2>Independent public source status</h2>
<p>Opening this page reads the local cache. Network refreshes require the explicit source-cache command.</p>
<div class="table-scroll"><table><thead><tr><th>Adapter</th><th>State</th><th>Last verification</th><th>Last attempt</th><th>Detail</th>
</tr></thead><tbody>""" + "".join(rows) + "</tbody></table></div></section>"
    return page("Source monitor", context, body, path="/data")
