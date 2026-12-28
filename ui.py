"""Server-rendered HTML for the offline case workspace."""

from datetime import datetime
from html import escape
from secrets import token_urlsafe
from urllib.parse import urlencode
from inventory_ui import render_inventory
from workspaces import navigation


CHECKPOINTS = (0, 24, 48, 384)
INPUTS = (
    ("days", "Assumed outage", "days", 90),
    ("stock", "Stock on hand", "lots", 100000),
    ("capacity", "Backup capacity", "lots", 100000),
)
DEFAULT_INPUTS = {"days": 14, "stock": 600, "capacity": 800}


def _e(value):
    return escape(str(value), quote=True)


def _money(amount):
    return f"${amount:,.2f}"


def _href(path, context, **changes):
    return _e(f"{path}?{urlencode(context | changes)}")


def _hidden(fields):
    return "".join(
        f'<input type="hidden" name="{_e(key)}" value="{_e(value)}">'
        for key, value in fields.items()
    )


def _mutation_fields(context, csrf, **fields):
    return _hidden(context | fields | {"csrf": csrf, "request_id": token_urlsafe(16)})


def _time(value):
    if not value:
        return "Unknown"
    return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime(
        "%b %d, %Y · %H:%M UTC"
    )


def _clock(view, context):
    hours = view["hours"]
    cutoff = _time(view["as_of"])
    badge = '<span class="chip">Replay</span>'
    blocked_sources = [source for source in view["sources"] if source["critical"] and source["state"] != "fresh"]
    if view["site"]["model_enabled"] and blocked_sources:
        label = "Stale inputs" if any(source["state"] == "stale" for source in blocked_sources) else "Inputs unavailable"
        badge = f'<span class="chip caution">{label}</span>'
    options = []
    for hour in CHECKPOINTS:
        current = ' aria-current="step"' if hours == hour else ""
        options.append(
            f'<a href="{_href("/", context, hours=hour)}"{current}>'
            f'<span class="clock-dot"></span><span>T+{hour}h</span></a>'
        )
    return f"""
    <section class="panel clock" aria-labelledby="clock-title">
      <div class="panel-header">
        <h2 id="clock-title">Evidence clock</h2>
        {badge}
      </div>
      <p class="clock-time"><time datetime="{_e(view['as_of'])}">{cutoff}</time></p>
      <nav class="clock-steps" aria-label="Exercise checkpoints">{''.join(options)}</nav>
      <p class="muted">Move the cutoff to inspect what was available. Your financial assumptions stay fixed.</p>
    </section>
    """


def _cost_comparison(plan):
    maximum = max(plan["baseline"], plan["cost"], 1)
    bars = []
    for label, key, color in (
        ("Do nothing", "baseline", "baseline"),
        ("With the plan", "cost", "projected"),
    ):
        bars.append(
            f'<div class="bar-row"><div class="bar-label">'
            f'<span id="{key}-label">{label}</span><strong>{_money(plan[key])}</strong>'
            f'</div><meter class="{color}" min="0" max="{maximum}" value="{plan[key]}" '
            f'aria-labelledby="{key}-label" aria-valuetext="{_money(plan[key])}">'
            f'{_money(plan[key])}</meter></div>'
        )
    return f'<div class="cost-chart"><h3>Expected cost <span>USD</span></h3>{"".join(bars)}</div>'


def _decision_panel(view, plan, context):
    if plan is None:
        return f"""
        <section class="panel decision-panel" aria-labelledby="decision-title">
          <div class="panel-header"><h2 id="decision-title">Inventory decision</h2>
            <span class="chip">Context site</span></div>
          <p class="decision-context">The inventory model applies to Fab A. Inspect this site’s dependencies and evidence below.</p>
          <a class="button secondary" href="{_href('/', context, site='fab-a')}">Open Fab A scenario</a>
        </section>
        """
    order = plan["order"]
    action = "Expedite inventory" if order else "Hold the order"
    fields = []
    for field, label, unit, maximum in INPUTS:
        fields.append(
            f'<label for="input-{field}">{label}<span class="input-wrap">'
            f'<input id="input-{field}" type="number" name="{field}" min="0" max="{maximum}" '
            f'value="{context[field]}" aria-describedby="unit-{field}" required>'
            f'<span id="unit-{field}" aria-hidden="true">{unit}</span></span></label>'
        )
    retained = _hidden({key: context[key] for key in ("case", "hours", "site", "role")})
    models = "".join(f'<option value="{_e(item["id"])}" {"selected" if item["id"] == context["model"] else ""}>'
                     f'{_e(item["label"])}</option>' for item in view.get("model_options", []))
    mode = context["mode"]
    binding = view.get("inventory_binding", {})
    source_note = "Using reconciled positions where available." if mode == "inventory" else (
        "Manual input overrides confirmed positions." if any(
            field["source"] == "manual_override" for field in binding.get("fields", {}).values()) else
        "Using manual scenario assumptions.")
    return f"""
    <section class="panel decision-panel" aria-labelledby="decision-title">
      <div class="panel-header">
        <h2 id="decision-title">Inventory decision</h2>
        <span class="chip accent">Model output</span>
      </div>
      <div class="decision-grid">
        <div class="recommendation">
          <p class="decision-action">{action}</p>
          <p class="lots"><strong>{order:,} lots</strong></p>
          <p class="savings"><strong>{_money(plan['savings'])}</strong> modeled savings</p>
        </div>
        {_cost_comparison(plan)}
      </div>
      <form class="scenario-form" method="get" action="/">
        {retained}
        {''.join(fields)}
        <button type="submit">Run scenario</button>
        <details class="model-controls"><summary>Input source and model version</summary>
          <label>Inventory source<select name="mode">
            <option value="manual" {"selected" if mode == "manual" else ""}>Manual assumptions</option>
            <option value="inventory" {"selected" if mode == "inventory" else ""}>Confirmed inventory</option>
          </select></label>
          <label>Financial model<select name="model">{models}</select></label>
          <p>{_e(source_note)}</p>
        </details>
      </form>
    </section>
    """


def _source_health(view):
    rows = []
    for source in view["sources"]:
        state = source["state"]
        good_hour = source["last_good_hour"]
        last = f"Last good T+{good_hour}h" if good_hour is not None else "No good reading yet"
        critical = ' · Approval input' if source["critical"] else ''
        rows.append(f"""
        <div class="source-row">
          <div class="source-name"><strong>{_e(source['name'])}</strong>
            <span>{last}{critical}</span></div>
          <span class="source-state {_e(state)}">{_e(state.capitalize())}</span>
          <p>{_e(source['detail'] or 'No receipt available at this cutoff.')}</p>
        </div>
        """)
    approval = view["approval"]
    tone = "okay" if approval["allowed"] else "caution"
    label = "Fresh approval inputs" if approval["allowed"] else "Approval blocked"
    reason = f"<p>{_e(approval['reason'])}</p>" if approval["reason"] else ""
    return f"""
    <section class="panel source-panel" aria-labelledby="source-title">
      <div class="panel-header"><h2 id="source-title">Source health</h2></div>
      <div class="source-status {tone}"><strong>{label}</strong>{reason}</div>
      {''.join(rows) or '<p class="muted">No visible sources.</p>'}
    </section>
    """


def _history_location(observations, evidence_id):
    if any(record["id"] == evidence_id for record in observations):
        return f'<a href="#evidence-{_e(evidence_id)}">{_e(evidence_id)}</a>'
    return _e(evidence_id)


def _evidence(view):
    entries = []
    for record in reversed(view["observations"]):
        evidence_id = _e(record["id"])
        kind = {"synthetic": "Exercise", "observed": "Public observation", "reported": "Company report"}.get(
            record["kind"], str(record["kind"]).replace("_", " ").capitalize()
        )
        version_state = " · Superseded" if not record["active"] else ""
        publication = (
            _time(record["published_at"]) if record["published_at"]
            else record.get("publication_date") or "Unknown"
        )
        effective = (
            _time(record["effective_at"]) if record["effective_at"]
            else record.get("effective_date") or "Unknown"
        )
        url = record["url"]
        source_link = (
            f'<p><a href="{_e(url)}" target="_blank" rel="noopener noreferrer">'
            'Open public source <span aria-hidden="true">↗</span></a> '
            '<span class="muted">Requires a network connection.</span></p>'
            if url else ""
        )
        supersession = ""
        if record["supersedes"]:
            previous = _history_location(view["observations"], record["supersedes"])
            supersession = f"<div><dt>Corrects</dt><dd>{previous}</dd></div>"
        entries.append(f"""
        <details class="evidence-item" id="evidence-{evidence_id}">
          <summary>
            <span class="event-hour">T+{record['available_hour']}h</span>
            <span class="event-heading"><strong>{_e(record['title'])}</strong>
              <span>{_e(kind)} · {evidence_id}{version_state}</span></span>
          </summary>
          <div class="evidence-body">
            <p>{_e(record['detail'])}</p>
            <dl class="metadata">
              <div><dt>Source</dt><dd>{_e(record['source_name'])}</dd></div>
              <div><dt>Effective</dt><dd>{_e(effective)}</dd></div>
              <div><dt>Published</dt><dd>{_e(publication)}</dd></div>
              <div><dt>Ingested</dt><dd>{_time(record['ingested_at'])}</dd></div>
              <div><dt>Exercise availability</dt><dd>{_time(record['available_at'])}</dd></div>
              <div><dt>Record version</dt><dd>{_e(record['version'])}</dd></div>
              {supersession}
              <div class="digest"><dt>Record digest (SHA-256)</dt><dd>{_e(record['content_digest'])}</dd></div>
            </dl>
            {source_link}
          </div>
        </details>
        """)
    return f"""
    <section class="panel evidence-panel" id="evidence" aria-labelledby="evidence-title">
      <div class="panel-header"><h2 id="evidence-title">Evidence timeline</h2>
        <span class="count">{len(entries)} visible</span></div>
      <p class="section-intro">Open a record to see its claim, provenance and timing.</p>
      {''.join(entries) or '<p class="muted">No evidence available at this cutoff.</p>'}
    </section>
    """


def _network(view, context):
    markers = []
    for index, site in enumerate(view["sites"]):
        current = ' aria-current="true"' if site["id"] == view["site"]["id"] else ""
        markers.append(
            f'<a class="site-marker marker-{index}" href="{_href("/", context, site=site["id"])}#sites"{current}>'
            f'<span class="site-dot"></span><strong>{_e(site["name"])}</strong></a>'
        )
    links = []
    for edge in view["relationships"]:
        evidence = _history_location(view["observations"], edge["evidence_id"])
        relation = _e(edge["kind"].replace("_", " ").capitalize())
        links.append(
            f'<li><strong>{_e(edge["source_name"])} <span aria-hidden="true">→</span>'
            f' <span class="sr-only">to</span> {_e(edge["target_name"])}</strong>'
            f'<span>{relation} · Evidence {evidence}</span></li>'
        )
    entities = []
    for plural, singular in (("products", "Product"), ("orders", "Order")):
        for record in view[plural]:
            entities.append(
                f'<div><dt>{singular} · {_e(record["name"])}</dt>'
                f'<dd>{_e(record["description"])}</dd></div>'
            )
    return f"""
    <section class="panel network" id="sites" aria-labelledby="network-title">
      <div class="panel-header">
        <h2 id="network-title">Site dependencies</h2>
        <span class="chip">Fictional</span>
      </div>
      <div class="schematic" role="group" aria-label="Fictional facility schematic">
        <div class="grid-horizon"></div><div class="schematic-path"></div>
        {''.join(markers)}
        <span class="schematic-caption">Schematic · positions illustrative</span>
      </div>
      <div class="site-data">
        <h3>{_e(view['site']['name'])}</h3>
        <p>{_e(view['site']['description'])}</p>
        <ul class="dependencies">{''.join(links) or '<li>No visible relationships at this cutoff.</li>'}</ul>
        <dl class="entity-list">{''.join(entities)}</dl>
      </div>
    </section>
    """


def _scenarios(plan):
    if plan is None:
        return ""
    rows = "".join(
        f'<tr><th scope="row">{scenario["days"]} days</th><td>{scenario["weight"]:.0%}</td>'
        f'<td>{scenario["shortage"]:,}</td><td>{_money(scenario["baseline"])}</td>'
        f'<td>{_money(scenario["cost"])}</td></tr>'
        for scenario in plan["scenarios"]
    )
    assumptions = plan["assumptions"]
    return f"""
    <section class="panel scenario-details" id="comparison" aria-labelledby="comparison-title">
      <div class="panel-header"><h2 id="comparison-title">Cost by outage outcome</h2></div>
      <p class="section-intro">The same order size applies to every outcome. Weights are illustrative.</p>
      <div class="table-scroll" tabindex="0" role="region" aria-label="Scenario cost comparison table">
        <table>
          <thead><tr><th scope="col">Duration</th><th scope="col">Weight</th><th scope="col">Shortfall (lots)</th>
            <th scope="col">Do nothing</th><th scope="col">With the plan</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
      <details class="assumptions">
        <summary>Model assumptions</summary>
        <dl class="metadata">
          <div><dt>Daily demand</dt><dd>{assumptions['demand']:,} lots</dd></div>
          <div><dt>Forgone contribution</dt><dd>{_money(assumptions['margin'])}/lot</dd></div>
          <div><dt>Expedite premium</dt><dd>{_money(assumptions['premium'])}/lot</dd></div>
          <div><dt>Order setup fee</dt><dd>{_money(assumptions['fixed'])}</dd></div>
        </dl>
        <p>Backup lots arrive immediately. Unfilled demand is lost. Unused lots retain their ordinary inventory value.</p>
      </details>
    </section>
    """


def _review_forms(record, view, context, csrf):
    if context["role"] != "reviewer" or not record["actionable"]:
        return ""
    inputs = _mutation_fields(context, csrf, decision_id=record["id"])
    can_accept = record.get("can_accept", view["approval"]["allowed"])
    acceptance = "" if record.get("can_authorize", can_accept) else f' disabled aria-describedby="approval-{_e(record["id"])}"'
    scenario_disabled = "" if can_accept else " disabled"
    reason = (
        f'<p id="approval-{_e(record["id"])}" class="muted">'
        f'{_e(record.get("acceptance_reason") or view["approval"]["reason"] or "Another operational decision is active. Approve this scenario only or review a correction.")}</p>'
        if acceptance else ""
    )
    return f"""
    <form class="review-form" action="/review" method="post">
      {inputs}
      <label>Review reason
        <textarea name="reason" required maxlength="500" rows="2"></textarea>
      </label>
      {reason}
      <div class="button-group">
        <button type="submit" name="outcome" value="accepted"{acceptance}>Accept proposal</button>
        <button class="secondary" type="submit" name="outcome" value="scenario"{scenario_disabled}>Approve scenario only</button>
        <button class="secondary" type="submit" name="outcome" value="rejected">Reject proposal</button>
      </div>
    </form>
    """


def _history(view, plan, context, csrf):
    role = context["role"]
    role_links = "".join(
        f'<a href="{_href("/", context, role=key)}#review"'
        f'{" aria-current=true" if key == role else ""}>{label}</a>'
        for key, label in (("analyst", "Analyst"), ("reviewer", "Reviewer"))
    )
    history = []
    corrections = []
    active = view.get("operational_decision")
    authority = (
        f'<p class="source-status okay"><strong>Active simulated operational decision</strong> '
        f'<a href="#decision-{_e(active["proposal_id"])}">{_e(active["scope_id"])}</a> · T+{active["available_hour"]}h</p>'
        if active else '<p class="muted">No simulated operational decision is active at this cutoff.</p>'
    )
    for record in view["decisions"]:
        status = record["status"]
        snapshot = record["snapshot"]
        result = snapshot["plan"]
        evidence = ", ".join(
            _history_location(view["observations"], key) for key in snapshot["evidence_ids"]
        ) or "None"
        if record.get("correctable", status in ("accepted", "rejected", "proposed")):
            corrections.append(
                f'<option value="{_e(record["id"])}">'
                f'{_e(record["id"])} · T+{record["hour"]}h · {_e(status)}</option>'
            )
        correction_id = record.get("correction_id")
        replacement_id = record.get("superseded_by")
        decision_links = (
            (record["supersedes"], "Correction to"),
            (correction_id if correction_id != replacement_id else None, "Correction filed"),
            (replacement_id, "Replaced by"),
        )
        corrections_html = "".join(
            f'<p>{label} <a href="#decision-{_e(linked)}">{_e(linked)}</a></p>'
            for linked, label in decision_links if linked
        )
        review = record["review"]
        review_text = (
            f'<p class="review-record"><strong>{_e(review["actor"])} · {_e(review["status"].capitalize())}'
            f' · T+{review["hour"]}h</strong>'
            f'<br>{_e(review["reason"])}</p>' if review else ""
        )
        authorization = ('<p class="muted">Scenario approval only</p>' if record.get("authorization") == "scenario" else
                         '<p class="muted">Operational authorization recorded</p>' if record.get("authorization") == "operational" else "")
        history.append(f"""
        <div class="history-item" id="decision-{_e(record['id'])}">
          <div class="panel-header"><h3>{result['order']:,} lots · {_money(result['cost'])}</h3>
            <span class="chip {_e(status)}">{_e(status.capitalize())}</span></div>
          <p><strong>{_e(record['actor'])}</strong> · T+{record['hour']}h · {_e(record['id'])}</p>
          <p>{_e(record['reason'])}</p>
          {corrections_html}
          <p class="muted">{result['days']} outage days · {result['stock']:,} stock lots ·
            {result['capacity']:,} backup lots · {_money(result['baseline'])} cost without an order</p>
          <p class="muted">Model {_e(snapshot['model_version'])} · Evidence {evidence}</p>
          {review_text}
          {authorization}
          <p><a href="{_href('/memo', context, decision_id=record['id'])}">Download recorded memo</a></p>
          {_review_forms(record, view, context, csrf)}
        </div>
        """)
    if role == "analyst" and plan is not None:
        correction = (
            f'<label>Supersede a decision <select name="supersedes">'
            f'<option value="">New proposal</option>{"".join(corrections)}</select></label>'
            if corrections else ""
        )
        action = f"""
        <form class="proposal-form" action="/propose" method="post">
          {_mutation_fields(context, csrf)}
          <label>Proposal reason <textarea name="reason" required maxlength="500" rows="2"
              placeholder="Record what drove this recommendation."></textarea></label>
          {correction}
          <button type="submit">Save proposal</button>
        </form>
        """
    elif role == "reviewer":
        action = '<p class="section-intro">Choose an open proposal and record your review.</p>'
    else:
        action = ""
    return f"""
    <section class="panel history" id="review" aria-labelledby="review-title">
      <div class="panel-header"><h2 id="review-title">Decision record</h2>
        <nav class="segmented" aria-label="Demo persona">{role_links}</nav></div>
      <p class="section-intro">Accept proposal authorizes a simulated operational action. Scenario approval supports comparison.</p>
      {authority}
      {action}
      {''.join(history) or '<p class="empty">No decisions at this site and cutoff.</p>'}
    </section>
    """


def _case_switch(view, context, cases, csrf):
    if not cases:
        return ""
    case_id = context["case"]
    options = "".join(f'<option value="{_e(row["id"])}" {"selected" if row["id"] == case_id else ""}>'
                      f'{_e(row["title"])}</option>' for row in cases)
    creation = ""
    if context["role"] == "analyst":
        creation = f"""
        <details class="case-create"><summary>Open investigation case</summary>
        <form method="post" action="/case/create" class="scenario-form">
        {_mutation_fields(context, csrf)}
        <label>Case title<input name="title" required maxlength="90"></label>
        <label>Case ID<input name="new_case" required minlength="3" maxlength="48" pattern="[a-z0-9][a-z0-9-]{{2,47}}"></label>
        <button>Create from Taiwan exercise</button></form></details>"""
    switch = f"""
      <form method="get" action="/" class="case-select">
      <input type="hidden" name="role" value="{_e(context['role'])}">
      <label>Case<select name="case">{options}</select></label><button class="secondary">Open case</button></form>""" if len(cases) > 1 else ""
    return f'<section class="case-toolbar">{switch}{creation}</section>' if switch or creation else ""


def _outcome_panel(view, context, csrf):
    active = view.get("operational_decision")
    outcomes = view.get("outcomes", [])
    rows = "".join(
        f'<li><strong>T+{item["available_hour"]}h · {item["resulting_days"]} days</strong><p>{_e(item["reason"])}</p>'
        f'<p>{_money(item["evaluated_cost_usd"])} evaluated with plan · '
        f'{_money(item["no_order_cost_usd"])} without order</p></li>'
        for item in outcomes
    )
    form = ""
    if (active and context["role"] == "reviewer" and
            all(item["proposal_id"] != active["proposal_id"] for item in outcomes)):
        form = f"""
        <form method="post" action="/outcome" class="proposal-form">
          {_mutation_fields(context, csrf, decision_id=active["proposal_id"])}
          <label>Exercise follow-up duration (days)<input type="number" name="resulting_days" min="0" max="90" required></label>
          <label>Outcome reason<textarea name="reason" maxlength="500" required rows="2"></textarea></label>
          <button>Record simulated outcome</button>
        </form>"""
    history = f'<a href="{_href("/evaluation", context)}">Open public historical evaluation</a>'
    return f"""<section class="panel" id="outcomes"><h2>Outcome evaluation</h2>
    <p>Replay the authorized quantity against a later exercise duration.</p>{form}
    <ul class="dependencies">{rows or '<li>No visible follow-up records.</li>'}</ul><p>{history}</p></section>"""


def render_workspace(view, plan, *, csrf, role, notice="", error="", import_preview=None, inputs=None,
                     controls=None, route="/", cases=()):
    """Render an already-scoped case view without database access."""
    if inputs is None:
        inputs = {name: plan[name] for name, _, _, _ in INPUTS} if plan is not None else DEFAULT_INPUTS
    context = controls or {
        "case": view["case"]["id"],
        "hours": view["hours"],
        "site": view["site"]["id"],
        "role": role,
        "mode": "manual",
        "model": "atlas-inventory-1",
        **inputs,
    }
    title = _e(view["case"]["title"])
    fresh = view["approval"]["allowed"]
    approval_text = "Planning inputs fresh" if fresh else "Approval blocked"
    tone = "accent" if fresh else "warning"
    review_link = '<a href="#review">Decisions</a>'
    inventory_link = '<a href="#inventory">Inventory</a>' if context["site"] == "fab-a" else ""
    scenario_memo = (
        f'<a class="button secondary" href="{_href("/memo", context)}">Scenario memo</a>'
        if plan is not None else ""
    )
    alert = f'<div class="flash" role="status">{_e(notice)}</div>' if notice else ""
    if error:
        alert += f'<div class="flash error" role="alert">{_e(error)}</div>'
    report = render_inventory(view, context, csrf, import_preview)
    ledger = _history(view, plan, context, csrf) + _outcome_panel(view, context, csrf)
    dashboard = f"""
    <div class="top-grid">{_decision_panel(view, plan, context)}{_clock(view, context)}</div>
    <div class="context-note"><strong>Supplier operating status is unverified.</strong>
      <span>Regional shaking triggers a review. The cost model uses your outage assumption.</span></div>
    <div class="evidence-grid">{_evidence(view)}{_source_health(view)}</div>
    <div class="detail-grid">{_network(view, context)}{_scenarios(plan)}</div>"""
    body = {"/": dashboard + ledger + report,
            "/data": f'<p><a class="button secondary" href="{_href("/sources", context)}">Open source monitor</a></p>'
                     + '<div class="evidence-grid">' + report + _source_health(view) + '</div>',
            "/decisions": _clock(view, context) + ledger}[route]
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="dark">
  <title>{title} | ATLAS</title>
  <link rel="stylesheet" href="/atlas.css"><link rel="stylesheet" href="/core-v2.css">
</head>
<body>
  <a class="skip-link" href="#main">Skip to case</a>
  <header class="masthead">
    <div class="mast-inner">
      <a class="brand" href="{_href('/', context)}"><span class="brand-icon" aria-hidden="true"></span>ATLAS</a>
      <nav class="mast-nav" aria-label="Case sections">
        <a href="#evidence">Evidence</a><a href="#sites">Sites</a>{review_link}{inventory_link}
      </nav>
      <span class="mode"><span aria-hidden="true"></span>Offline exercise</span>
    </div>
    <nav class="workspace-nav container" aria-label="Workspaces">{navigation(context, route)}</nav>
  </header>
  <main id="main" class="container">
    <div class="hero">
      <div><h1>{title}</h1>
        <p>Should a fictional semiconductor manufacturer expedite inventory?</p>
        <p class="hero-health"><span class="chip {_e(tone)}">{_e(approval_text)}</span>
          <span>T+{view["hours"]}h · {_e(view["site"]["name"])}</span></p></div>
      <div class="exports" aria-label="Case exports">
        {scenario_memo}
        <a class="button secondary" href="{_href('/export.json', context)}">Export JSON</a>
      </div>
    </div>
    {alert}
    {_case_switch(view, context, cases, csrf)}
    {body}
  </main>
  <footer class="footer container">ATLAS · Synthetic business data · USD and lots</footer>
</body>
</html>"""
