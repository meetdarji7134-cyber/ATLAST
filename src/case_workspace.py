"""Public-case workspace and bounded evidence-grounded queries."""

from html import escape as e
import re
from secrets import token_urlsafe
from urllib.parse import urlencode

from case_catalog import calculate, case_view
from investigations import search
from workspaces import page

SCENARIO_FIELDS = {
    "days", "stock", "capacity", "wait_days", "reroute_days", "grace_days",
    "wait_cents_per_day", "late_cents_per_day", "reroute_cents", "budget_cents",
}
SCENARIO_LABELS = {
    "days": "Disruption days", "stock": "On-hand lots", "capacity": "Qualified lots",
    "wait_days": "Wait days", "reroute_days": "Reroute days", "grace_days": "Grace days",
    "wait_cents_per_day": "Wait cost (cents/day)", "late_cents_per_day": "Late cost (cents/day)",
    "reroute_cents": "Reroute cash (cents)", "budget_cents": "Cash budget (cents)",
}


def public_answer(case, query, *, ranker=None):
    """Browse visible public evidence and explain synthetic options as separate claims."""
    q = query.strip()
    if not 1 <= len(q) <= 420:
        raise ValueError("Enter a public-case question of 1 to 420 characters.")
    cutoff = case["cutoff"]
    documents = [{
        "id": item["id"], "title": item["title"], "detail": item["summary"],
        "url": item["source_url"], "published_at": item.get("published_at"),
        "available_at": item["available_at"], "available_hour": 0, "active": True,
        "source_id": item.get("publisher", "local"),
        "kind": "unverified" if item["kind"] == "unverified" else "reported",
        "content_digest": item["content_digest"],
    } for item in case["evidence"]]
    scenario = case.get("scenario")
    basis = {"scope": {"case_id": case["case"]["id"], "cutoff": cutoff},
             "assumptions": None, "calculation": None, "citations": [], "confidence": "insufficient",
             "unknowns": ["Individual company losses or contract terms outside the cited case"],
             "next_investigation": "Check the dated source register or select another case."}
    by_id = {document["id"]: document for document in documents}

    def grounded(message, refs, *, confidence="scoped source report", calculation=None):
        return basis | {"status": "answered", "answer": message, "confidence": confidence,
                        "citations": [by_id[ref] for ref in dict.fromkeys(refs) if ref in by_id],
                        "calculation": calculation}

    outcome = case["outcome"]
    unsupported = re.search(
        r"named (?:customer|shipper|carrier)|individual (?:customer|shipment)|insurance payout|"
        r"suppliers?.{0,20}exact losses|every (?:day|january date)|actually (?:used|crossed) on|"
        r"verified (?:relationship|supplier agreement)|customer contract",
        q, re.I,
    )
    if unsupported:
        return basis | {"status": "abstained", "answer": "The sources do not verify that specific claim at this cutoff."}
    evaluation = outcome.get("evaluation")
    if isinstance(evaluation, list):
        node = next((node for target, expression in (
            ("naka-200", r"\b200\s*mm\b"), ("naka-300", r"\b300\s*mm\b"),
            ("naka-shipments", r"pre.quake.*shipments?|shipment capacity"),
            ("renesas-disaster-loss-jpy", r"disaster loss|special loss")) if re.search(expression, q, re.I)
            for node in evaluation if node["id"] == target), None)
        if node:
            observed = node.get("reported_outcome")
            forecast = node.get("comparable_forecast")
            if observed and forecast and re.search(r"\b(compare|accurate|change|versus|forecast error)\b", q, re.I):
                return grounded(f'{node["label"]}: the selected forecast was {forecast["lower"]}; '
                                f'the reported outcome was {observed["lower"]}.',
                                [forecast["source_id"], observed["source_id"]], calculation=node.get("metrics"))
            if re.search(r"forecast|project|expect|target|planned", q, re.I) and forecast:
                return grounded(f'Forecast for {node["label"]}: {forecast["lower"]}. {forecast["description"]}',
                                [forecast["source_id"]], confidence="company-reported forecast")
            if observed:
                return grounded(f'Reported outcome for {node["label"]}: {observed["lower"]}. '
                                f'{observed["description"]}', [observed["source_id"]])
            return basis | {"status": "abstained", "answer": "A reported outcome is unavailable at this cutoff.",
                            "citations": [by_id[forecast["source_id"]]] if forecast and forecast["source_id"] in by_id else []}
    elif isinstance(evaluation, dict):
        if evaluation["kind"] == "synthetic-counterfactual" and re.search(
                r"retrospective|planning cutoff|remaining days|hindsight|sunk", q, re.I):
            counter = evaluation["counterfactual"]
            picked = next((item for item in counter["options"] if item["id"] == counter["recommendation"]), None)
            amount = f'${picked["total_cents"] / 100:,.2f}' if picked else "infeasible"
            return grounded(f'From the planning cutoff, {evaluation["elapsed_from_planning_days"]} whole days '
                            f'remained. The retrospective scenario gives {picked["label"] if picked else "no feasible action"} '
                            f'at {amount}.', evaluation["evidence_ids"],
                            confidence="retrospective synthetic result", calculation=counter)
        if evaluation["kind"] == "announced-vs-reported" and re.search(
                r"compare|differ|revision|versus|error", q, re.I) and re.search(r"slot|capacity|transit|plan", q, re.I):
            return grounded(f'The initial schedule called for {evaluation["planned"]}; the reported schedule was '
                            f'{evaluation["reported"]}, a difference of {evaluation["difference"]} transits per day.',
                            evaluation["evidence_ids"], calculation=evaluation)
    if re.search(r"actual|reported|confirm|reach|percent|capacity|restor|elapsed", q, re.I) and not re.search(
            r"forecast|estimate|what if|budget", q, re.I):
        relevant = [row for row in outcome["reported"] if any(re.search(pattern, q, re.I) and row["unit"] == unit
                    for pattern, unit in ((r"capacity|percent|restor", "percent-capacity"),
                                          (r"slot|capacity|transit", "transits-per-day"),
                                          (r"elapsed|how (?:many|long)|refloat", "calendar-days")))]
        if relevant:
            selection = relevant[-1]
            if len(relevant) > 1 and re.search(r"compare|chang|partial|88|between", q, re.I):
                return grounded(f'{relevant[0]["value"]} before {selection["value"]}, {selection["unit"]}.',
                                [relevant[0]["evidence_id"], selection["evidence_id"]], calculation=relevant)
            return grounded(f'{selection["label"]}: {selection["value"]} {selection["unit"]}.',
                            [selection["evidence_id"]], calculation=selection)
        if re.search(r"precise recovery|how much capacity|measured capacity|recovery level|actual throughput", q, re.I):
            return basis | {"status": "abstained", "answer": "The requested measured outcome is unavailable at this cutoff."}
    if scenario and re.search(r"\b(wait(?:ing)?|rerout\w*|order|optimized|savings|budget|buy|inventory|intervention)\b", q, re.I):
        if re.search(r"\b(real|actual|reported|insured|historical)\b", q, re.I) and (
                re.search(r"\b(cost|loss|save|spend|premium)\w*\b", q, re.I)):
            return basis | {"status": "abstained", "answer": "The scenario models a fictional intervention. "
                            "The available evidence does not establish these actual financial outcomes."}
        options = dict(scenario["assumptions"])
        budget = re.search(r"(?:budget|cash limit)\s*(?:is|of|to|=|at)?\s*\$\s*([0-9][0-9,]{0,10})",
                           q, re.I)
        if budget and "budget_cents" in options:
            options["budget_cents"] = int(budget[1].replace(",", "")) * 100
        delay = re.search(r"(?:wait|waiting)\s+(?:for\s+)?([0-9]{1,3})\s+days?", q, re.I)
        if delay and "wait_days" in options:
            options["wait_days"] = int(delay[1])
        if options != scenario["assumptions"]:
            scenario = calculate(case["case"]["decision_kind"], options)
        requested = None
        if re.search(r"\b(how much|cost)\b", q, re.I) and not re.search(r"compare|cheapest|lowest|recommend", q, re.I):
            if bool(re.search(r"rerout", q, re.I)) != bool(re.search(r"\bwait(?:ing)?\b", q, re.I)):
                requested = "reroute" if re.search(r"rerout", q, re.I) else "wait"
        picked = next((item for item in scenario["options"]
                       if item["id"] == (requested or scenario["recommendation"])), None)
        cost_label = "modeled total" if requested else "lowest feasible modeled cost"
        action = (f'{picked["label"]}: {cost_label} ${picked["total_cents"] / 100:,.2f}.'
                  + (" Outside the cash budget." if not picked["feasible"] else "") if picked else
                  "No modeled option satisfies the declared cash budget.")
        if re.search(r"compare|versus|side.by.side|both|alternatives", q, re.I):
            comparison = "; ".join(f'{item["label"]} ${item["total_cents"] / 100:,.2f}'
                                   + (" (outside budget)" if not item["feasible"] else "")
                                   for item in scenario["options"])
            action = f"{comparison}. {action}"
        return basis | {
            "status": "answered", "answer": action, "confidence": "derived from synthetic assumptions",
            "assumptions": scenario["assumptions"], "calculation": scenario,
            "next_investigation": "Change the scenario inputs and compare the alternatives against the same cutoff.",
        }
    view = {"observations": documents, "hours": 0, "as_of": cutoff}
    if ranker is not None and documents:
        from analyst_evidence import ranked_evidence
        ranked = ranked_evidence(view, q, ranker=ranker, mode="hybrid")
        # Similarity alone cannot upgrade source relevance to an operational finding.
        lexical = {hit["record"]["id"] for hit in search(view, q, limit=5)}
        results = [hit for hit in ranked["candidates"] if hit["record"]["id"] in lexical]
    else:
        results = search(view, q, limit=5) if documents else []
    rows = [item.get("record", item) for item in results]
    rows = [item for item in rows if isinstance(item, dict) and "detail" in item]
    if not rows:
        return basis | {"status": "abstained", "answer": "No source on this question is available at this cutoff."}
    # The answer is a source paraphrase, with the actual record and time attached.
    document = rows[0]
    return grounded(document["detail"], [document["id"]],
                    confidence="unverified uploaded record" if document["kind"] == "unverified" else "scoped source report")


def _format_cutoff(value):
    return e(str(value).replace("T", " ").replace("Z", " UTC"))


def render_public_case(result, catalog, context, *, csrf, q="", answer=None, error=None):
    active = result["case"]
    scenario = result["scenario"]
    route_context = {key: value for key, value in context.items() if key in ("case", "site", "hours", "role", "mode", "model")}
    options = "".join(f'<option value="{e(item["id"])}" {"selected" if active["id"] == item["id"] else ""}>'
                      f'{e(item["title"])}</option>' for item in catalog)
    checkpoint = next((item["id"] for item in active["checkpoints"] if item["cutoff"] == result["cutoff"]),
                      result["cutoff"])
    checkpoints = "".join(f'<a class="button secondary" href="/cases?{e(urlencode(route_context | {"intel_case":active["id"],"cutoff":item["id"]}))}"'
                          f' {"aria-current=step" if item["id"] == checkpoint else ""}>{e(item["label"])}</a>'
                          for item in active["checkpoints"])
    decision = ""
    if scenario:
        inputs = "".join(f'<label>{e(SCENARIO_LABELS[key])}<input type="number" required min="0" step="1" '
                         f'name="{key}" value="{value}"></label>' for key, value in scenario["assumptions"].items()
                         if key in SCENARIO_FIELDS)
        rows = "".join(
            f'<tr><th scope="row">{e(row["label"])}</th><td>${row["total_cents"]/100:,.2f}</td>'
            f'<td>{"Feasible" if row["feasible"] else "Outside cash budget"}</td></tr>'
            for row in scenario["options"])
        recommendation = next((row["label"] for row in scenario["options"] if row["id"] == scenario["recommendation"]),
                              "No feasible option")
        decision = f"""<section class="panel"><h2>Synthetic decision model</h2>
<p class="subtitle">{e(recommendation)}</p>
<form method="get" action="/cases" class="scenario-form">
<input type="hidden" name="intel_case" value="{e(active['id'])}">
<input type="hidden" name="cutoff" value="{e(checkpoint)}">{inputs}<button>Compare options</button></form>
<div class="table-scroll"><table><thead><tr><th>Option</th><th>Modeled total</th><th>Feasibility</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>"""
    evidence = "".join(f'<article id="record-{e(row["id"])}"><h3>{e(row["title"])}</h3>'
                        f'<p>{e(row["summary"])}</p><p class="muted">{e(row.get("publisher",""))} · '
                        f'{_format_cutoff(row["available_at"])} · '
                        f'<a href="{e(row["source_url"])}" rel="noreferrer">Source</a></p></article>'
                        for row in result["evidence"])
    claims = "".join(f'<li>{e(row.get("label") or row.get("metric") or row.get("title") or "Reported milestone")} '
                      f'{e(str(row.get("value", row.get("reported_outcome", ""))))} {e(row.get("unit") or "")}</li>'
                      for row in result["outcome"]["reported"])
    evidence_panel = f"""<section class="panel evidence-register"><h2>Source register</h2>{evidence or '<p>No evidence at this cutoff.</p>'}
    <h3>Reported outcomes at this cutoff</h3><ul>{claims or '<li>No outcome is visible.</li>'}</ul></section>"""
    if context["role"] == "analyst":
        provider = f"""<details class="panel"><summary>Import a local case package</summary><form action="/cases/import"
        method="post" enctype="multipart/form-data" class="scenario-form">
        <input type="hidden" name="csrf" value="{e(csrf)}"><input type="hidden" name="role" value="analyst">
        <input type="hidden" name="request_id" value="{token_urlsafe(18)}">
        <label>Case JSON<input type="file" name="inventory_file" accept=".json,application/json" required></label>
        <button>Validate and install</button></form><p>Uploaded evidence is unverified. Importing a case does not authorize a decision.</p></details>"""
    else:
        provider = ""
    reply = ""
    if answer:
        links = "".join(f'<li><a href="{e(row["url"])}">{e(row["title"])}</a> · {_format_cutoff(row["available_at"])}</li>'
                        for row in answer["citations"] if row.get("url"))
        reply = f'<p><strong>{e(answer["answer"])}</strong></p><p class="muted">{e(answer["confidence"])}</p><ul>{links}</ul>'
    retained = "".join(f'<input type="hidden" name="{e(name)}" value="{e(str(value))}">'
                       for name, value in (scenario["assumptions"] if scenario else {}).items() if name in SCENARIO_FIELDS)
    question = f"""<section class="panel"><h2>Investigate this case</h2><form method="get" action="/cases" class="scenario-form">
    <input type="hidden" name="intel_case" value="{e(active['id'])}"><input type="hidden" name="cutoff" value="{e(checkpoint)}">
    {retained}
    <label>Question<input name="q" type="search" value="{e(q)}" maxlength="420" required></label>
    <button>Investigate</button></form>{reply}</section>"""
    content = f"""
<p class="muted">Public reports and modeled business alternatives have separate provenance.</p>
{f'<p class="flash error" role="alert">{e(error)}</p>' if error else ''}
<form method="get" action="/cases" class="scenario-form"><label>Research case<select name="intel_case">{options}</select></label>
<button>Open case</button></form>
<section class="panel"><h2>{e(active["title"])}</h2><p>{e(active["event"])}</p>
<p class="muted">Evidence visible by {_format_cutoff(result["cutoff"])}</p><nav class="button-group" aria-label="Public research cutoff">{checkpoints}</nav></section>
{decision}{question}{evidence_panel}{provider}
"""
    return page("Intelligence cases", context, content, path="/cases")
