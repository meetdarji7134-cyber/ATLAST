"""Rendered inventory upload, review and model-input provenance for the case."""

from html import escape
from secrets import token_urlsafe
from urllib.parse import urlencode

from inventory import POSITION_FIELDS, POSITION_VERSION

DISPLAY_ROWS = 30


def _e(value):
    return escape(str(value), quote=True)


def _href(path, context, **changes):
    return _e(f"{path}?{urlencode(context | changes)}")


def _hidden(context, csrf, **fields):
    values = context | {"csrf": csrf, "request_id": token_urlsafe(18)} | fields
    return "".join(f'<input type="hidden" name="{_e(key)}" value="{_e(value)}">'
                   for key, value in values.items())


def _model_binding(view, context):
    binding = view.get("inventory_binding")
    if not binding:
        return ""
    labels = {"stock": "On-hand stock", "capacity": "Qualified backup capacity"}
    titles = {
        "confirmed_inventory": "Confirmed inventory",
        "manual_assumption": "Manual assumption",
        "manual_override": "Manual override",
    }
    rows = []
    for field, item in binding["fields"].items():
        reference = item["confirmed_quantity"]
        detail = ""
        if reference is not None:
            detail = f' · Confirmed {_e(reference)} lots'
        records = "".join(
            f'<li>{_e(row["record_id"])} · {_e(row["supplier"])} · '
            f'{_e(row["quantity"])} lots · Effective {_e(row["effective_at"])} · '
            f'Known T+{_e(row["available_hour"])}h · Batch '
            f'<code>{_e(row["batch_digest"][:12])}</code></li>' for row in item["records"]
        )
        if records:
            detail += f'<ul>{records}</ul>'
        rows.append(
            f'<li><strong>{labels[field]}</strong> · {_e(item["value"])} lots · '
            f'{titles[item["source"]]}{detail}</li>'
        )
    return f"""
    <div class="preview">
      <h3>Model input reconciliation</h3>
      <p>Positions are compared by effective time within this case and replay cutoff.
         On-hand lots and qualified backup limits are separate inputs.</p>
      <ul>{"".join(rows)}</ul>
      <p><a href="{_href("/", context, mode="inventory")}#inventory">Apply confirmed positions</a>
         · <a href="{_href("/", context, mode="manual")}#inventory">Use manual inputs</a></p>
    </div>"""


def _truncated(rows):
    if len(rows) <= DISPLAY_ROWS:
        return ""
    return f'<p>Showing the first {DISPLAY_ROWS} of {len(rows)} rows.</p>'


def _review(context, csrf, preview):
    accepted, quarantined = preview["accepted"], preview["quarantined"]
    typed = preview.get("version") == POSITION_VERSION
    flavor = "Typed positions can drive the financial model once confirmed." if typed else (
        "This legacy fixture is retained as evidence. It has no explicit position type for the model."
    )
    kind_header = '<th scope="col">Position</th><th scope="col">Effective UTC</th>' if typed else ""
    accepted_rows = []
    for row in accepted[:DISPLAY_ROWS]:
        metadata = ""
        if typed:
            metadata = f'<td>{_e(row["position_kind"].replace("_", " "))}</td><td>{_e(row["effective_at"])}</td>'
        accepted_rows.append(
            f'<tr><td>{_e(row["record_id"])}</td><td>{_e(row["supplier"])}</td>'
            f'<td>{_e(row["part"])}</td><td>{_e(row["quantity"])} {_e(row["unit"])}</td>{metadata}</tr>'
        )
    quarantined_rows = "".join(
        f'<li><strong>Line {_e(row["line"])}</strong> · {_e(", ".join(row["errors"]))}'
        f'<code class="quarantine-values">{_e(" | ".join(cell or "(blank)" for cell in row["values"]))}'
        f'</code></li>' for row in quarantined[:DISPLAY_ROWS]
    )
    submission = {"digest": preview["digest"]}
    if typed:
        if preview.get("staging_token"):
            submission["staging_token"] = preview["staging_token"]
    elif preview.get("preview_token"):
        submission["preview_token"] = preview["preview_token"]
    confirm = ""
    if accepted and len(submission) > 1:
        confirm = f"""
        <form action="/inventory/confirm#inventory" method="post">
          {_hidden(context, csrf, **submission)}
          <button type="submit">Confirm {len(accepted)} accepted rows</button>
        </form>"""
    return f"""
    <div class="preview">
      <p><strong>{_e(preview["filename"])}</strong> · {preview["total"]} rows</p>
      <p>{flavor}</p>
      <h3>Accepted ({len(accepted)})</h3>
      {_truncated(accepted)}
      <div class="table-scroll" tabindex="0" role="region" aria-label="Accepted inventory rows">
        <table><thead><tr><th scope="col">Record</th><th scope="col">Source</th>
          <th scope="col">Product</th><th scope="col">Quantity</th>{kind_header}</tr></thead>
          <tbody>{"".join(accepted_rows)}</tbody></table>
      </div>
      <h3>Quarantined ({len(quarantined)})</h3>
      {_truncated(quarantined)}
      <ul>{quarantined_rows}</ul>
      {confirm}
    </div>"""


def render_inventory(view, context, csrf, preview=None):
    batches = view.get("inventory", [])
    entries = "".join(
        f'<li><strong>T+{_e(batch["available_hour"])}h · {_e(batch["filename"])}</strong> · '
        f'{_e(batch["accepted_count"])} accepted · {_e(batch["quarantined_count"])} quarantined · '
        f'<code>{_e(batch["digest"][:12])}</code></li>' for batch in batches
    )
    export = (
        f'<a href="{_href("/inventory.csv", context)}">Export accepted inventory CSV</a>'
        if batches else '<p class="empty">No import batches at this cutoff.</p>'
    )
    controls = ""
    if context["role"] == "analyst":
        fixture = ""
        if context["site"] == "fab-a":
            fixture = f"""
            <form action="/inventory/preview#inventory" method="post">
              {_hidden(context, csrf)}
              <button class="secondary" type="submit">Preview fixture</button>
            </form>"""
        fields = ", ".join(POSITION_FIELDS)
        controls = f"""
        <form action="/inventory/upload#inventory" method="post" enctype="multipart/form-data">
          {_hidden(context, csrf)}
          <label for="inventory-file">Select inventory CSV</label>
          <input id="inventory-file" name="inventory_file" type="file" accept=".csv,text/csv"
                 aria-describedby="inventory-format" required>
          <button type="submit">Preview upload</button>
        </form>
        <p id="inventory-format">UTF-8, up to 256 KiB. Exact columns:
          <code class="quarantine-values">{fields}</code></p>
        {fixture}
        <p><a href="/inventory/sample.csv">Download a sample typed CSV</a></p>"""
    staged = _review(context, csrf, preview) if preview else ""
    return f"""
    <section class="panel inventory" id="inventory" aria-labelledby="inventory-title">
      <div class="panel-header"><h2 id="inventory-title">Inventory intake</h2>
        <span class="chip">Data Studio</span></div>
      <p class="section-intro">Select a local file, validate typed quantities, then confirm the accepted rows.</p>
      {controls}
      {staged}
      {_model_binding(view, context)}
      <ul class="inventory-batches">{entries}</ul>
      {export}
    </section>"""
