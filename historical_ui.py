"""Local public-outcome evaluation workspace."""

from html import escape

from historical import evaluate
from workspaces import page


def _e(value):
    return escape(str(value), quote=True)


def _claim_value(claim, unit, reported_days=None):
    if not claim:
        return "Unknown"
    lower, upper = claim["lower"], claim["upper"]
    if unit == "local_calendar_date":
        if reported_days and reported_days[0] != reported_days[1]:
            text = f"Within {reported_days[1]} days"
        elif lower == upper:
            text = lower
        else:
            text = f"{lower} to {upper}"
    elif unit == "JPY":
        text = f"¥{lower:,}" if lower == upper else f"¥{lower:,} to ¥{upper:,}"
    else:
        text = f"About NT${lower / 1_000_000_000:,.1f} billion" if lower == upper else f"NT${lower:,} to NT${upper:,}"
    return f'<a href="#historical-{_e(claim["source_id"])}">{_e(text)}</a>'


def _history_rows(case):
    items = []
    for measure in case["comparisons"]:
        forecast = measure["comparable_forecast"]
        outcome = measure["reported_outcome"]
        unit = measure["unit"]
        forecast_value = _claim_value(forecast, unit)
        actual_value = _claim_value(outcome, unit, measure["reported_days"])
        metrics = measure["metrics"]
        notes = []
        if metrics.get("same_rounded_disclosed_amount"):
            notes.append("The rounded amounts match.")
        for error in metrics.get("point_forecast_errors", []):
            offset = error["error_days"]
            result = f"{abs(offset)} days {'late' if offset > 0 else 'early'}" if offset else "matched the day"
            notes.append(f'<a href="#historical-{_e(error["source_id"])}">{_e(result.capitalize())}</a>')
        if outcome and not forecast and unit == "local_calendar_date":
            notes.append("The corpus has no comparable advance forecast.")
        if not outcome:
            notes.append("Outcome unavailable at this cutoff.")
        observation = "<br>".join(notes)
        items.append(f'<tr><th scope="row">{_e(measure["label"])}</th><td>{forecast_value}</td>'
                     f'<td>{actual_value}</td><td>{observation}</td></tr>')
    return "".join(items)


def _records(case):
    records = []
    for record in case["records"]:
        stamp = record["replay_available_at"]
        kind = "Observed" if record["kind"] == "observed" else "Company reported"
        records.append(f"""
        <details class="evidence-item historical-record" id="historical-{_e(record["id"])}">
          <summary><span class="event-hour">{_e(stamp[:10])}</span>
          <span class="event-heading"><strong>{_e(record["title"])}</strong>
          <span>{_e(kind)} · {_e(record["publisher"])}</span></span></summary>
          <div class="evidence-body">
            <p>{_e(record["summary"])}</p>
            <dl class="metadata">
              <div><dt>Document date</dt><dd>{_e(record["document_date"] or "Unknown")}</dd></div>
              <div><dt>Effective date</dt><dd>{_e(record["effective_on"] or "Unknown")}</dd></div>
              <div><dt>Replay availability</dt><dd><time datetime="{_e(stamp)}">{_e(stamp)}</time></dd></div>
              <div><dt>Snapshot version</dt><dd>{_e(record["document_version"])}</dd></div>
              <div class="digest"><dt>Summary integrity digest</dt><dd>{_e(record["content_digest"])}</dd></div>
            </dl>
            <p class="muted">{_e(record["availability_basis"])}</p>
            <a href="{_e(record["source_url"])}" target="_blank" rel="noopener noreferrer">Read source document
              <span class="muted">· {_e(record["source_section"])}</span></a>
          </div>
        </details>""")
    return "".join(records) or '<p class="section-intro">No dated company or agency snapshots are in scope yet.</p>'


def _case(case):
    details = "".join(f"<li>{_e(note)}</li>" for note in case["limits"])
    return f"""
    <section class="panel lab-section" aria-labelledby="case-{_e(case['id'])}">
      <div class="panel-header"><h2 id="case-{_e(case['id'])}">{_e(case["title"])}</h2>
        <span class="chip">Public records</span></div>
      <p class="section-intro">{_e(case["incident"])} · {_e(case["local_date"])} · {_e(case["region"])}</p>
      <div class="table-scroll" role="region" aria-label="{_e(case['title'])} milestone comparison" tabindex="0">
        <table><thead><tr><th scope="col">Milestone</th><th scope="col">Latest comparable forecast</th>
          <th scope="col">Reported outcome</th><th scope="col">Comparison</th></tr></thead>
          <tbody>{_history_rows(case)}</tbody>
        </table>
      </div>
      <ul class="dependencies">{details}</ul>
      <h3>Dated snapshots</h3>
      {_records(case)}
    </section>
    """


def _metrics(result):
    metrics = result["delay_metrics"]
    counts = ("true_positive", "false_positive", "true_negative", "false_negative",
              "forecast_abstained", "outcome_unknown")
    alternatives = ((result["baseline"]["name"], metrics["baseline"]),
                    ("Dated company forecasts", metrics["dated_forecasts"]))
    rows = []
    for name, values in alternatives:
        rows.append(f'<tr><th scope="row">{_e(name)}</th>'
                    + "".join(f'<td>{values[key]}</td>' for key in counts) + "</tr>")
    return f"""
    <section class="panel lab-section" aria-labelledby="delay-title">
      <h2 id="delay-title">Delay classification</h2>
      <p class="section-intro">Positive means an operating milestone took more than seven local calendar days.
        The fixed rule assumes 14 days for each milestone. The other row uses the last comparable forecast published
        before the outcome. These are three milestones across two incidents, including two correlated Naka line restarts.</p>
      <div class="table-scroll" role="region" aria-label="Delay classification counts" tabindex="0">
        <table><thead><tr><th scope="col">Method</th><th scope="col">True positives</th>
          <th scope="col">False positives</th><th scope="col">True negatives</th>
          <th scope="col">False negatives</th><th scope="col">Abstained</th>
          <th scope="col">Outcome unknown</th></tr></thead><tbody>{"".join(rows)}</tbody></table>
      </div>
    </section>
    """


def render_evaluation(context, cutoff_key="archive"):
    result = evaluate(cutoff_key)
    cutoff_input = ""
    for item in result["cutoff_options"]:
        selected = " selected" if item["key"] == result["cutoff_key"] else ""
        cutoff_input += f'<option value="{_e(item["key"])}"{selected}>{_e(item["label"])}</option>'
    hidden = "".join(
        f'<input type="hidden" name="{_e(key)}" value="{_e(value)}">'
        for key, value in context.items() if key != "cutoff"
    )
    content = f"""
    <section class="panel" aria-labelledby="cutoff-title">
      <div class="panel-header"><h2 id="cutoff-title">Public disclosure replay</h2>
        <span class="chip">Historical reconstruction</span></div>
      <p class="section-intro">Review what was publicly documented at each cutoff and score forecasts when their
        corresponding outcome is available. Publication dates have conservative next-day gates.</p>
      <form action="/evaluation" method="get" class="lab-field-grid">
        {hidden}<label>Historical cutoff<select name="cutoff">{cutoff_input}</select></label>
        <div class="lab-split"><button type="submit">Change cutoff</button></div>
      </form>
      <p class="context-note">As of <time datetime="{_e(result['as_of'])}">{_e(result["as_of"])}</time>.</p>
    </section>
    {"".join(_case(case) for case in result["cases"])}
    {_metrics(result)}
    """
    return page("Historical evaluation", context, content, path="/evaluation",
                css='<link rel="stylesheet" href="/finance.css">')
