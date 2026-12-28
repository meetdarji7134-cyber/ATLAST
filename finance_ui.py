"""Server-rendered scenario comparisons with local styles and native controls."""

from html import escape
from urllib.parse import urlencode
from urllib.parse import urlencode

from workspaces import page


BASE_FIELDS = {"case", "hours", "site", "role", "mode"}


def _e(value):
    return escape(str(value), quote=True)


def _usd(value):
    return f"${value:,.2f}"


def _number(name, label, value, maximum, minimum=0):
    return (f'<label>{_e(label)}<input name="{name}" type="number" required min="{minimum}" '
            f'max="{maximum}" step="1" value="{value}"></label>')


def _select(name, label, items, current):
    options = []
    for value, text in items:
        selected = " selected" if current == value else ""
        options.append(f'<option value="{_e(value)}"{selected}>{_e(text)}</option>')
    return f'<label>{_e(label)}<select name="{name}">{"".join(options)}</select></label>'


def _table(title, heads, rows):
    header = "".join(f'<th scope="col">{_e(head)}</th>' for head in heads)
    body = "".join(
        '<tr><th scope="row">' + row[0] + "</th>" + "".join(f"<td>{cell}</td>" for cell in row[1:]) + "</tr>"
        for row in rows
    )
    return (f'<div class="table-scroll" role="region" aria-label="{_e(title)}" tabindex="0">'
            f'<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>')


def _controls(result, context):
    hidden = "".join(f'<input type="hidden" name="{_e(key)}" value="{_e(value)}">'
                     for key, value in context.items() if key in BASE_FIELDS and key != "mode")
    inputs = result["inputs"]
    model = result["model"]
    models = _select("model", "Assumption record",
                     [(row["version"], row["label"]) for row in result["models"]], model["version"])
    distribution = _select("distribution", "Outage weights",
                           [(item["id"], item["label"]) for item in result["distribution_choices"]],
                           result["distribution"])
    source = _select("mode", "Stock and capacity source", (("manual", "Manual assumptions"),
                     ("inventory", "Confirmed positions where available")), context.get("mode", "manual"))
    return f"""
    <section class="panel lab-controls" aria-labelledby="controls-title">
      <div class="panel-header"><h2 id="controls-title">Scenario inputs</h2></div>
      <form method="get" action="/lab">
        {hidden}
        <div class="lab-field-grid">
          {_number("days", "Assumed disruption (days)", inputs["days"], 90)}
          {_number("stock", "Stock on hand (lots)", inputs["stock"], 100000)}
          {_number("capacity", "Backup limit (lots)", inputs["capacity"], 100000)}
          {_number("budget", "Purchase budget (USD)", result["budget"], 100000000)}
          {models}
          {distribution}
          {source}
        </div>
        <p class="muted lab-source-note">Choose Manual assumptions to override stock or supplier capacity.</p>
        <details class="lab-options">
          <summary>Minimum order and sample settings</summary>
          <div class="lab-field-grid">
            {_number("min_order", "Minimum order (lots)", result["min_order"], 100000)}
            {_number("seed", "Random seed", result["seed"], 4294967295)}
            {_number("draws", "Monte Carlo draws", result["draws"], 8192, 32)}
          </div>
        </details>
        <button type="submit">Compare strategies</button>
      </form>
    </section>
    """


def _overview(result):
    reference = result["original"]
    chosen = result["recommendation"]
    if chosen is None:
        headline = '<h2 id="overview-title">No feasible intervention</h2>'
        metrics = (f'<p class="flash error">The minimum order of {result["min_order"]:,} lots exceeds what '
                   'this combination of budget, qualified supply and release sizes can support.</p>')
    else:
        status = _e(chosen["name"])
        headline = f'<h2 id="overview-title">{status}</h2>'
        metrics = f"""
        <dl class="lab-metrics">
          <div><dt>Planned quantity</dt><dd>{chosen["order"]:,} <small>lots</small></dd></div>
          <div><dt>Expected cost</dt><dd>{_usd(chosen["objective"])}</dd></div>
          <div><dt>Purchase cash</dt><dd>{_usd(chosen["procurement_cash"])}</dd></div>
        </dl>
        <p class="lab-explanation">Best feasible option across {sum(item["eligible"] for item in result["strategies"])} eligible strategies.
          It satisfies the modeled capacity, budget, lead times and supplier qualification rules.</p>
        """
    return f"""
    <section class="panel lab-overview" aria-labelledby="overview-title">
      <div class="panel-header"><span class="lab-kicker">Recommended strategy</span>
        <span class="chip accent">Synthetic</span></div>
      {headline}
      {metrics}
      <div class="lab-benchmark">
        <div><span class="lab-kicker">Single-supplier reference</span>
          <strong>{reference["order"]:,} lots</strong></div>
        <div><span>With the plan</span><b>{_usd(reference["cost"])}</b></div>
        <div><span>No order</span><b>{_usd(reference["baseline"])}</b></div>
      </div>
    </section>
    """


def _comparison(result):
    rows = []
    best = result["recommendation"]
    for strategy in result["strategies"]:
        title = _e(strategy["name"])
        if best is not None and strategy["id"] == best["id"]:
            title += ' <span class="chip accent">Chosen</span>'
        if strategy["status"] == "infeasible":
            rows.append((title, "Infeasible", "n/a", "n/a", "n/a"))
        else:
            savings = strategy["savings_against_none"]
            savings_class = ' class="lab-positive"' if savings > 0 else ""
            rows.append((title, f'{strategy["order"]:,} lots', _usd(strategy["objective"]),
                         _usd(strategy["procurement_cash"]), f'<span{savings_class}>{_usd(savings)}</span>'))
    return f"""
    <section class="panel lab-section" aria-labelledby="comparison-title">
      <div class="panel-header"><h2 id="comparison-title">Intervention comparison</h2>
        <span class="chip">{_e(result["distribution_label"])}</span></div>
      <p class="section-intro">Expected incremental cost includes lost contribution, purchase premium, freight, setup
        and post-recovery carrying cost. Purchase cash includes the full invoice and is shown separately.</p>
      {_table("Intervention comparison", ("Strategy", "Release", "Incremental cost", "Purchase cash", "Savings vs. no action"), rows)}
    </section>
    """


def _selected_details(result):
    chosen = result["recommendation"]
    if chosen is None:
        return ""
    allocations = [
        f'<li><strong>{_e(item["supplier"])}</strong> <span>{item["lots"]:,} lots, arrival on day {item["lead_days"]}</span></li>'
        for item in chosen["allocation"]
    ]
    allocation_list = "".join(allocations) or "<li>No procurement release in this strategy.</li>"
    cash = [
        f'<li><strong>Day {item["day"]}</strong><span>{_usd(item["cash"])}</span></li>'
        for item in chosen["cash_schedule"]
    ]
    cash_list = "".join(cash) or "<li>No new purchase cash.</li>"
    scenarios = []
    for item in chosen["scenarios"]:
        day = f'{item["days"]} days'
        if item["central"]:
            day += ' <span class="muted">central</span>'
        scenarios.append((day, f'{item["weight_bps"] / 100:g}%', f'{item["missed_lots"]:,}',
                          _usd(item["revenue_exposure"]), _usd(item["contribution_exposure"]),
                          _usd(item["objective"])))
    return f"""
    <section class="panel lab-section" aria-labelledby="exposure-title">
      <h2 id="exposure-title">Exposure and cash timing</h2>
      <p class="section-intro">Stock covers {result["nominal_inventory_coverage_days"]:g} days at the selected demand
        rate before any new delivery. Revenue exposure and lost contribution are separate measures of the same shortfall.</p>
      <dl class="lab-exposure">
        <div><dt>Expected revenue exposure</dt><dd>{_usd(chosen["revenue_exposure"])}</dd></div>
        <div><dt>Expected lost contribution</dt><dd>{_usd(chosen["contribution_exposure"])}</dd></div>
        <div><dt>Expected carrying cost</dt><dd>{_usd(chosen["carrying_cost"])}</dd></div>
        <div><dt>Setup, freight and premium</dt><dd>{_usd(chosen["setup_cost"] + chosen["freight_cost"] + chosen["supplier_premium"])}</dd></div>
      </dl>
      <div class="lab-split">
        <div><h3>Supply allocation</h3><ul class="lab-lines">{allocation_list}</ul></div>
        <div><h3>Purchase cash schedule</h3><ul class="lab-lines">{cash_list}</ul></div>
      </div>
      {_table("Expected cost by outage length", ("Disruption", "Weight", "Missed lots", "Revenue exposed", "Contribution lost", "Modeled cost"), scenarios)}
    </section>
    """


def _sensitivity(result):
    risk = result["monte_carlo"]
    simulation = ""
    if risk:
        simulation = f"""
        <div class="lab-exposure lab-risk">
          <div><dt>Sample p50 cost</dt><dd>{_usd(risk["p50"])}</dd></div>
          <div><dt>Sample p95 cost</dt><dd>{_usd(risk["p95"])}</dd></div>
          <div><dt>Beats no action in sample</dt><dd>{risk["probability_beating_no_intervention"]:.1%}</dd></div>
        </div>
        <p class="muted">{risk["draws"]:,} draws from the selected three-point distribution, seed {risk["seed"]:,}.
          The allocation uses exact weighted enumeration.</p>"""
    details = result["sensitivity"]
    breakpoint = details["deterministic_break_even_lots"]
    threshold = details["first_positive_duration"]
    rows = [
        (_e(item["label"]), f'{item["lots"]:,}', _usd(item["savings"]),
         'Yes' if item["reverses"] else 'No') for item in details["rows"]
    ]
    duration_label = f"{threshold} days" if threshold is not None else "None through 90 days"
    quantity_label = f"{breakpoint:,} lots" if breakpoint is not None else "The unit spread cannot cover the setup fee"
    return f"""
    <section class="panel lab-section" aria-labelledby="sensitivity-title">
      <h2 id="sensitivity-title">Uncertainty and decision reversals</h2>
      {simulation}
      <details class="lab-options" open>
        <summary>Original model sensitivity</summary>
        <p class="section-intro">First central duration with a positive order: <strong>{duration_label}</strong>.
          Deterministic fee coverage at full utilization: <strong>{quantity_label}</strong>.</p>
        {_table("Single-supplier sensitivity", ("Changed assumption", "Order lots", "Modeled savings", "Reverses action"), rows)}
      </details>
    </section>
    """


def _inputs_provenance(result):
    model = result["model"]
    suppliers = [
        (_e(item["name"]), "Qualified" if item["qualified"] else "Unqualified", f'{item["capacity"]:,} lots',
         f'{item["lead_days"]} days', f'{item["release_lots"]} lots', _usd(item["unit_purchase_cash"]),
         _usd(item["incremental_premium"]), _usd(item["freight"])) for item in result["supplier_terms"]
    ]
    return f"""
    <details class="panel lab-section" aria-labelledby="inputs-title">
      <summary id="inputs-title">Model provenance and supplier terms</summary>
      <p class="section-intro">Model <code>{_e(model["version"])}</code> · available
        <time datetime="{_e(model["available_at"])}">{_e(model["available_at"])}</time> ·
        {_e(model["provenance"]["reference"])}. {_e(model["provenance"]["description"])}</p>
      <p class="section-intro">Supplier capacity comes from {_e(result["supplier_capacity_source"])}.
        The objective uses {_usd(result["carry_rate_per_lot_day"])} per remaining emergency lot per day for
        {result["carry_days"]} days of carrying. Unqualified supply is excluded from the search.</p>
      {_table("Supply option terms", ("Supplier", "Qualification", "Capacity", "Lead", "Release increment",
                                     "Cash per lot", "Premium per lot", "Freight per lot"), suppliers)}
    </details>
    """


def render_lab(result, context):
    """Render one server-calculated lab response and retain common navigation context."""
    case_fields = {key: value for key, value in context.items() if key in BASE_FIELDS}
    case_fields.update(result["inputs"])
    case_fields["model"] = result["model"]["version"]
    content = f"""<div class="lab-main">
    <p class="lab-subtitle">Compare disruption responses for the fictional Chip X supply chain.</p>
    <p><a class="button secondary" href="/stress?{_e(urlencode(case_fields))}">Open operational stress testing</a></p>
    <div class="top-grid lab-top">{_overview(result)}{_controls(result, context)}</div>
    {_comparison(result)}
    {_selected_details(result)}
    {_sensitivity(result)}
    {_inputs_provenance(result)}
  </div>"""
    return page("Simulation Lab", case_fields, content, path="/lab",
                css='<link rel="stylesheet" href="/finance.css">')
