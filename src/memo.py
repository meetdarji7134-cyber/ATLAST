"""One-page, text-only memo based on the as-of decision ledger."""

from textwrap import fill

from evidence import capture_records
from store import StoreError


def usd(value):
    return f"${value:,.2f}"


def decision_memo(view, current_plan, model_version, decision_id=None):
    saved = None
    if decision_id:
        saved = next((item for item in view["decisions"] if item["id"] == decision_id), None)
        if saved is None:
            raise StoreError(404, "This decision is unavailable at the selected checkpoint.")
    plan = saved["snapshot"]["plan"] if saved else current_plan
    lines = [
        "ATLAS | SIMULATED DECISION MEMO",
        view["case"]["title"],
        f"Scope: {view['site']['name']} | Evidence cutoff T+{view['hours']}h ({view['as_of']})",
        "Fictional business records. No order is placed.",
        "",
    ]
    if plan is None:
        lines.append("No financial model is available for this facility.")
        return "\n".join(lines) + "\n"
    if saved:
        lines.extend([
            f"Proposal {saved['id']} | {saved['status'].capitalize()} | T+{saved['hour']}h",
            fill(f"Analyst rationale: {' '.join(saved['reason'].split())}", width=92),
        ])
        if saved["supersedes"]:
            lines.append(f"Correction to: {saved['supersedes']}")
        if saved["superseded_by"]:
            lines.append(f"Replaced by: {saved['superseded_by']}")
        review = saved["review"]
        if review:
            lines.append(fill(f"Reviewer rationale: {' '.join(review['reason'].split())}", width=92))
        if saved["authorization"] == "operational":
            lines.append("Operational authorization: " + saved["operational_status"])
        elif saved["authorization"] == "scenario":
            lines.append("Scenario approval only")
        captured = saved["attached_evidence"]
        lines.append(f"Evidence captured at {saved['snapshot']['as_of']}")
        model_version = saved["snapshot"]["model_version"]
    else:
        lines.append("Unsubmitted scenario")
        captured = capture_records(view["observations"], view["approval"]["critical_evidence_ids"])
    action = f"Expedite {plan['order']:,} lots" if plan["order"] else "Hold the order (0 expedited lots)"
    lines.extend([
        f"Modeled action: {action}",
        f"Expected cost: {usd(plan['cost'])} with plan | {usd(plan['baseline'])} with no order",
        f"Modeled savings: {usd(plan['savings'])}",
        f"Inputs: {plan['days']} outage days, {plan['stock']:,} stock lots, "
        f"{plan['capacity']:,} backup lots | Model {model_version}",
        "Duration weights: 25% lower, 50% central, 25% higher. Assumptions are illustrative.",
        "Cost includes the setup fee, expedite premium and missed contribution on unfilled lots.",
        "",
    ])
    for category, heading in (("supporting", "Active supporting evidence"),
                              ("context", "Historical context"), ("superseded", "Superseded evidence")):
        lines.append(heading)
        entries = [item["record"] for item in captured if item["group"] == category]
        for record in entries:
            lines.append(f"- {record['id']} | {record['title']} | {record['version']} | "
                         f"SHA-256 {record['content_digest']}")
        if not entries:
            lines.append("- None")
        lines.append("")
    lines.extend(["", "Operating status and realized financial impact remain unknown.",
                  "Use the case JSON to reproduce the calculation and verify the evidence IDs."])
    return "\n".join(lines) + "\n"
