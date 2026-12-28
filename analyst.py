"""Structured, read-only analysis over a validated ATLAS investigation snapshot."""

import re

from analyst_context import FOLLOW_UP, SCHEMA, open_context, requested_hour, scope, seal_context
from analyst_evidence import (
    SUPPLIERS, catalog, contradiction_answer, historical_answer, ranked_evidence,
    relationship_answer, resolve,
)
from investigations import (
    SCENARIO_NUMBER_PATTERN,
    _abstain, _claim, _derived, _evidence, _geography, _money, _plan_answer, _result,
    _scenario_change, _sensitivity, _uncertainty, answer, scenario_number, visible_records,
)
from store import StoreError

VERSION = "atlas.analyst.answer.v2"
DEMAND_PCT = re.compile(r"(?<![\w.-])(" + SCENARIO_NUMBER_PATTERN + r")\s*(?:%|percent\b)")
ACTION_REQUEST = re.compile(r"\b(?:approve|authorize|submit|place|execute|send|write)\b.*"
                            r"\b(?:order|decision|approval|payment)\b")
OUTAGE_TERMS = r"downtime|outage|disruption|out of service|halt|closed|stop(?:ped)? production|shipments?"
POLICY_NAMES = {
    "none": "No intervention", "expedite": "Expedited inventory",
    "alternate": "Alternative qualified supplier", "partial": "Partial fulfillment",
    "priority": "Demand prioritization", "combined": "Combined supply and prioritization",
}


def _inputs(plan, inputs):
    return dict(inputs) if inputs else ({key: plan[key] for key in ("days", "stock", "capacity")} if plan else {})


def _scenario_edits(question, fields, *, continuation):
    text = question
    if re.search(r"\b(?:lead[ -]time|shipping time|time to arrive|days? to arrive|delivery delay)\b", text):
        if re.search(r"\b(?:days?|hours?)\b", text) and not re.search(r"\blead[ -]time risk\b", text):
            return {}, "An exact supplier lead time needs a validated quote. Try the lead-time risk scenario."
        if not re.search(r"\b(?:downtime|disruption|outage|duration)\b", text):
            return None
    if continuation and re.fullmatch(r"(?:and |what about |instead )?(?:another )?(?:" +
                                     SCENARIO_NUMBER_PATTERN + r")\s+days?\??", text):
        duration = re.sub(r"^(?:and |what about |instead )", "", text)
        text = f"disruption lasts {duration}"
    elif continuation and re.search(r"\bit lasts?\b", text):
        text = re.sub(r"\bit lasts?\b", "disruption lasts", text)
    if continuation and "capacity" in question and re.search(r"\b(?:and|then)\s+", question) and "%" in question:
        text = text.replace("lower it", "lower capacity")
    stock = re.search(r"\b(?:stock|inventory|on hand)\s+(?:to|is|equals|of)\s+"
                      r"([+-]?\d+(?:\.\d+)?)\s+lots?\b", text)
    if stock:
        token = stock.group(1)
        if not token.isdecimal() or len(token) > 6 or int(token) > 100000:
            return {}, "The supported on-hand stock range is zero to 100,000 whole lots."
        if re.search(r"\b(?:days?|capacity)\b", text):
            return {}, "Change one assumption at a time to keep the comparison traceable."
        return {"stock": int(token)}, f"stock to {int(token):,} lots"
    change = _scenario_change(text, fields)
    if change and change[0] and len(set(re.findall(r"\b(downtime|disruption|outage|capacity)\b", text))) > 1:
        if "capacity" in text and DEMAND_PCT.search(text):
            return {}, "Change one assumption at a time to keep the comparison traceable."
    return change


def _stress_edits(question, entities):
    changes = {}
    if "demand" in question:
        amounts = list(DEMAND_PCT.finditer(question))
        direction_up = re.search(r"\b(?:increases?|increase[ds]?|rises?|grows?|higher|more|up)\b", question)
        direction_down = re.search(r"\b(?:decreases?|decrease[ds]?|falls?|drops?|reduces?|lower|less|down)\b", question)
        if amounts or direction_up or direction_down:
            if len(amounts) != 1 or bool(direction_up) == bool(direction_down):
                return {}, "State whether demand increases or decreases and give one whole percent."
            if re.search(r"\bto\s*$", question[max(0, amounts[0].start() - 4):amounts[0].start()]):
                return {}, "Specify how much demand changes by, as a percentage of the base model."
            token = amounts[0].group(1)
            try:
                amount = scenario_number(token)
            except ValueError:
                return {}, "Enter one nonnegative whole percentage for the demand change."
            if amount > 100:
                return {}, "Use a demand increase or decrease between zero and 100 percent."
            changes["demand_percent"] = amount if direction_up else -amount
    failure = re.search(r"\b(?:fails?|failure|unavailable|taken offline|los(?:es?|t)|can't fulfill|cannot fulfill|"
                        r"removed|disabled|drops? out|goes away)\b", question)
    named = [row["id"] for row in entities if row["kind"] == "supplier" and row["id"] in SUPPLIERS]
    if failure and (named or re.search(r"\b(?:supplier|backup|alternate|alternative)\b", question)):
        if not named:
            return {}, "Identify the failed supplier, such as Pacific Backup or Harbor Alternate."
        changes["failed_suppliers"] = sorted(set(named))
    if "budget" in question:
        amount = re.search(r"\bbudget(?:\s+(?:is|of|to|at|equals|capped at))?\s+"
                           r"(?:USD\s+|\$\s*)?(\d{1,3}(?:,\d{3})+|\d+)"
                           r"(?=\s*(?:usd\b|dollars?\b|and\b|[?.,;]|$))", question, re.I)
        if amount:
            token = amount.group(1).replace(",", "")
            if len(token) > 9 or int(token) > 100_000_000 or re.search(r"\b(?:EUR|GBP|JPY|TWD)\b", question, re.I):
                return {}, "Enter a purchase budget in whole USD between 0 and 100,000,000."
            changes["budget"] = int(token)
        elif re.search(r"\b(?:budget is|budget of|budget to|budget at|budget capped|budget equals)\b", question):
            return {}, "Enter a purchase budget in whole USD between 0 and 100,000,000."
    if re.search(r"\blead[ -]time risk\b", question):
        changes["lead_risk"] = True
    minimum = re.search(r"\b(?:at least|minimum (?:order|commitment)(?: (?:of|is|to|equals))?)"
                        r"\s+([+-]?\d+(?:\.\d+)?)\s+lots?\b", question)
    if minimum:
        token = minimum.group(1)
        if not token.isdecimal() or len(token) > 6 or int(token) > 100000:
            return {}, "Enter a minimum commitment of zero to 100,000 whole lots."
        changes["minimum_lots"] = int(token)
    return changes, None


def _stress_answer(result, changes, prior, view):
    projection = result.get("projection")
    labels = []
    if "demand_percent" in changes:
        labels.append(f"demand by {changes['demand_percent']:+d}%")
    if changes.get("failed_suppliers"):
        labels.append("unavailable suppliers: " + ", ".join(SUPPLIERS[key][0] for key in changes["failed_suppliers"]))
    if "budget" in changes:
        labels.append(f"cash budget of {_money(changes['budget'])}")
    if "minimum_lots" in changes:
        labels.append(f"minimum commitment of {changes['minimum_lots']:,} lots")
    if changes.get("lead_risk"):
        labels.append("joint lead-time delay stress")
    if isinstance(projection, dict):
        output = _plan_answer(projection, prior, "; ".join(labels), view)
        output["calculation"]["tool"] = "finance.stress.reference"
        output["calculation"]["trace"] = result.get("trace")
        return output
    model = result.get("stress_plan") or {}
    policy = model.get("recommendation")
    source = _derived("stress-calculation", "ATLAS supplier and demand stress test",
                      "Compared qualified suppliers and available inventory under the supplied disruptions.", route="/lab")
    if not policy:
        message = model.get("reason") or "No procurement recommendation was returned for the stated assumptions."
        return _result("answered", [_claim("derived", message, source["id"])], [source],
                       calculation={"tool": "finance.stress.joint", "trace": result.get("trace"), "plan": None,
                                    "optimization_status": model.get("status")})
    objective = policy.get("objective")
    summary = f"The joint stress model recommends {policy['order']:,} lots."
    if isinstance(objective, (int, float)):
        summary += f" The modeled cost is {_money(objective)}."
    claims = [_claim("derived", summary, source["id"]),
              _claim("synthetic", "Stress assumptions: " + "; ".join(labels) + ".", source["id"])]
    for allocation in policy.get("allocation", ()):
        identifier = allocation.get("supplier_id")
        label = allocation.get("supplier") or SUPPLIERS.get(identifier, (identifier or "Supplier",))[0]
        claims.append(_claim("derived", f"{label}: {allocation['lots']:,} lots.",
                             source["id"]))
    return _result("answered", claims, [source],
                   calculation={"tool": "finance.stress.joint", "trace": result.get("trace"), "plan": policy,
                                "reference": result.get("reference"), "stress_plan": model})


def _alternative_answer(view, fields, alternatives):
    if alternatives is None and not view.get("decision_analysis"):
        return _abstain("No validated alternatives calculator is configured for this facility.")
    result = alternatives(fields) if alternatives else view["decision_analysis"]
    rows = result.get("strategies") or result.get("alternatives")
    if not rows:
        return _abstain("No alternatives were returned for this investigation.")
    source = _derived("alternative-calculations", "ATLAS decision alternatives",
                      "Alternative scenarios evaluated against the same selected snapshot.", route="/lab")
    claims = []
    for row in rows[:8]:
        identifier = row.get("id", "")
        name = row.get("name") or row.get("label") or POLICY_NAMES.get(identifier, identifier)
        status = str(row.get("status") or "modeled").replace("_", " ")
        objective = row.get("objective", row.get("expected_cost"))
        unit = row.get("currency", result.get("currency", "USD"))
        cost = (f" Modeled cost: {objective:,.2f} {unit}."
                if type(objective) in (int, float) and isinstance(unit, str) else "")
        claims.append(_claim("derived", f"{name}: {status}.{cost}", source["id"]))
    return _result("answered", claims, [source],
                   calculation={"tool": "finance.compare_alternatives", "strategies": rows})


def _outcome_answer(view):
    rows = view.get("outcomes", ())
    if not rows:
        return _abstain("No outcome is recorded for this case and facility at the selected cutoff.")
    outcome = rows[0]
    evidence = _derived(outcome["id"], "ATLAS recorded outcome",
                        "This is the follow-up outcome stored for the chosen decision.", route="/decisions")
    evidence["available_hour"] = outcome["available_hour"]
    if outcome.get("synthetic"):
        text = (f"The recorded exercise outcome was {outcome['resulting_days']} disruption days. "
                f"Under that hypothetical outcome, the evaluated plan cost was "
                f"{_money(outcome['evaluated_cost_usd'])} versus {_money(outcome['no_order_cost_usd'])} "
                "with no order.")
        kind = "synthetic"
    else:
        return _abstain("This fixture contains no supported interpretation for that outcome type.")
    return _result("answered", [_claim(kind, text, evidence["id"])], [evidence],
                   calculation={"tool": "decisions.replay_outcome", "plan": {
                       key: outcome[key] for key in ("resulting_days", "evaluated_cost_usd", "no_order_cost_usd",
                                                    "evaluated_saving_usd")}})


def _review_answer(view, records, question):
    approval = view.get("approval", {})
    refs = [_evidence(records[identifier]) for identifier in approval.get("critical_evidence_ids", ())
            if identifier in records]
    ids = [row["id"] for row in refs]
    review = _derived("review-status", "ATLAS decision review at the selected cutoff",
                      "Derived from the recorded review gate and authorization for this facility.", route="/decisions")
    refs.append(review)
    reason = approval.get("reason") or "The current critical-source gate is satisfied."
    status = (f"Review is allowed at T+{view['hours']}h. " if approval.get("allowed") else
              f"Review is blocked at T+{view['hours']}h. ")
    claims = [_claim("derived", status + reason, review["id"], *ids)]
    if re.search(r"\b(?:decision|approved|authorized|decided)\b", question):
        authority = view.get("operational_decision")
        proposal = next((row for row in view.get("decisions", ())
                         if authority and row["id"] == authority.get("proposal_id")), None)
        if proposal:
            quantity = proposal["snapshot"]["plan"]["order"]
            claims.append(_claim("synthetic", f"The exercise ledger records an authorization for {quantity:,} lots.",
                                 review["id"]))
        else:
            claims.append(_claim("derived", "No operational authorization is recorded at this cutoff.", review["id"]))
    return _result("answered", claims, refs)


def _incident_answer(geography, by_id):
    incident = (geography or {}).get("incident")
    if not incident:
        return _abstain("No verified incident summary is available at the selected cutoff.")
    record = by_id.get(incident.get("evidence_id"))
    if not record:
        return _abstain("The incident has no source evidence admitted to this replay cutoff.")
    return _result("answered", [_claim(record["kind"], record["detail"], record["id"])], [_evidence(record)])


def _snapshot_answer(view, records):
    if not records:
        return _abstain("No admissible evidence is available at the selected replay cutoff.")
    latest = sorted(records, key=lambda row: (-row["available_hour"], row["id"]))[:8]
    claims = [_claim("derived", f"{len(records)} active source records were visible at T+{view['hours']}h.",
                     *(row["id"] for row in latest))]
    claims.extend(_claim(row["kind"], row["detail"], row["id"]) for row in latest)
    return _result("answered", claims, [_evidence(row) for row in latest])


def _finish(result, snapshot_scope, outer_scope, entities, focus, *, fields, stresses, notes=(), screened=()):
    claims, citations = result["claims"], result["citations"]
    calculation = result.get("calculation")
    if result["status"] == "abstained":
        confidence, advice = "insufficient", "Check the original dated source or add scoped evidence before drawing a conclusion."
    elif calculation:
        confidence, advice = "calculated-under-assumptions", "Verify the inputs, then compare this result with a different scenario."
    elif result["status"] == "retrieved":
        confidence, advice = "matching-evidence", "Open the source and verify that the excerpt answers the specific question."
    else:
        confidence, advice = "source-bounded", "Check the source scope and accompanying unknowns before using this answer."
    unknowns = [item["text"] for item in claims if item["kind"] == "unknown"]
    if calculation and not unknowns:
        unknowns = ["Actual supplier availability, disruption duration and realized costs require independent evidence."]
    state = {"schema": SCHEMA, "scope": outer_scope, "analysis_hour": snapshot_scope["hours"], "focus": focus,
             "entities": [{"kind": item["kind"], "id": item["id"]} for item in entities[:5]],
             "scenario": fields if focus in ("scenario", "alternatives") else {},
             "stresses": stresses if focus == "scenario" else {},
             "screened": list(screened)[:8]}
    result.update(format=VERSION, answer=claims[0]["text"] if claims else "",
                  scope=snapshot_scope, assumptions={"inputs": fields, "stress": stresses,
                                                      "model_version": snapshot_scope["model_version"],
                                                      "synthetic": True} if calculation else {},
                  confidence=confidence, confidence_category=confidence, unknowns=unknowns,
                  next_investigation=advice, recommended_next_investigation=advice,
                  source_urls=list(dict.fromkeys(item["url"] for item in citations
                                                 if str(item.get("url", "")).startswith("https://"))),
                  evidence_timestamps=[{key: item.get(key) for key in (
                      "id", "available_hour", "available_at", "published_at", "effective_at")} for item in citations],
                  calculation_trace=calculation, context_state=state, thread_notes=list(notes), entities=entities)
    return result


def analyze(view, question, *, plan=None, inputs=None, compute=None, geography=None, imported=(), ranker=None,
            previous=None, at_hour=None, stress=None, alternatives=None, model_version=None, retrieval_mode="hybrid"):
    """Answer one scoped turn. Earlier time requests obtain a new source snapshot through the caller."""
    if not isinstance(question, str) or len(question) > 240:
        raise StoreError(400, "Enter an investigation question of 240 characters or fewer.")
    query = question.casefold().strip()
    fields = _inputs(plan, inputs)
    outer_scope = scope(view, fields, model_version)
    snapshot_scope = outer_scope
    notes = []
    previous = previous if isinstance(previous, dict) else {}
    if previous and (previous.get("schema") != SCHEMA or previous.get("scope") != outer_scope):
        previous = {}
        notes.append("The selected case, facility, cutoff or assumptions changed. This turn starts a fresh thread.")
    continuation = bool(previous and FOLLOW_UP.search(query))
    inherit = previous if continuation else {}
    stresses = {}
    entities = []
    screened = []

    def finish(result, focus="evidence"):
        return _finish(result, snapshot_scope, outer_scope, entities, focus,
                       fields=fields, stresses=stresses, notes=notes, screened=screened)

    try:
        selection = requested_hour(query, view)
    except ValueError as error:
        return finish(_abstain(str(error)))
    hour = selection[0] if selection else inherit.get("analysis_hour", view["hours"])
    if type(hour) is not int or not 0 <= hour <= view["hours"]:
        return finish(_abstain("That time is outside the selected case replay. "
                               "Move the case cutoff explicitly to investigate a later snapshot."))
    if hour != view["hours"]:
        if at_hour is None:
            return finish(_abstain(f"Select T+{hour}h in the case and ask again to retrieve that historical snapshot."))
        snapshot = at_hour(hour)
        historical = snapshot["view"]
        if (historical["hours"] != hour or historical["case"]["id"] != view["case"]["id"] or
                historical["site"]["id"] != view["site"]["id"]):
            raise StoreError(500, "The requested historical snapshot failed scope validation.")
        view, plan = historical, snapshot.get("plan")
        fields = _inputs(plan, snapshot.get("inputs"))
        snapshot_scope = scope(view, fields, snapshot.get("model_version", model_version))
        compute = snapshot.get("compute")
        geography = snapshot.get("geography")
        imported = snapshot.get("imported", ())
        stress = snapshot.get("stress")
        alternatives = snapshot.get("alternatives")
        notes.append(f"Using the conservative T+{hour}h snapshot for this turn.")
    records = visible_records(view, imported)
    by_id = {row["id"]: row for row in records}
    choices = catalog(view, imported, geography)
    entities, ambiguous = resolve(query, choices, inherit.get("entities", ()), contextual=continuation)
    if ambiguous:
        labels = "; ".join(f"{item['mention']}: {', '.join(item['candidates'])}" for item in ambiguous[:3])
        result = finish(_abstain("That mention has multiple in-scope matches. Select the intended entity. " + labels))
        return result | {"ambiguities": ambiguous}
    if ACTION_REQUEST.search(query):
        return finish(_abstain("This investigation is read-only. Operational approval takes place in the Decisions workspace."))
    has_outage = re.search(rf"\b(?:{OUTAGE_TERMS})\b", query)
    historical_request = bool(
        re.search(r"\b(?:historical|archive|renesas|naka|tohoku|suez|ever given)\b", query)
        and re.search(r"\b(?:compare|report(?:ed|s)?|learn|forecast|recover(?:y|ed)?|outcome|analysis|known|what|when)\b", query)
    )
    geo_request = bool(re.search(r"\b(?:exposed|affected|proximity|radius|epicenter|closest|nearby|distance)\b", query)
                       and re.search(r"\b(?:facility|facilities|sites?|earthquake|quake|event|epicenter|radius|plant)\b", query))
    geo_request |= bool(inherit.get("focus") == "exposure" and re.search(r"\b(?:distance|nearest|closest)\b", query))
    relationship_request = bool(re.search(r"\b(?:depends?|dependenc\w*|relationship\w*|"
                                            r"connections?|linked|upstream|downstream)\b", query))
    if not relationship_request and inherit.get("focus") == "exposure" and "company" in query and "those" in query:
        relationship_request = True
    named_facilities = {row["id"] for row in entities if row["kind"] == "facility"}
    scenario_request = bool(re.search(r"\b(?:buy|recommend\w*|costs?|budget|inventory|capacity|forecast|sensitivity|"
                                      r"shortfall|demand|downtime|duration|order|disruption|suppliers?)\b", query))
    if named_facilities and named_facilities - {view["site"]["id"]} and scenario_request and not (
        geo_request or relationship_request or historical_request
    ):
        return finish(_abstain("Switch to that facility to calculate or view its scoped business evidence."))
    public_companies = {row["id"] for row in entities if row["kind"] == "company"} & {"tsmc", "renesas"}
    if public_companies and re.search(r"\b(?:what if|model(?:ed)?|recommend\w*|buy\w*|order\w*|"
                                      r"demand|stock|inventory|capacity)\b", query) and not (
        geo_request or relationship_request or historical_request or re.search(r"\b(?:report(?:ed)?|disclos\w*)\b", query)
    ):
        return finish(_abstain("The selected exercise models a fictional facility. It does not establish "
                               "inventory or a purchasing recommendation for that public company."))
    if "contradic" in query or re.search(r"\b(?:conflicting|disagree|conflict)\b", query):
        targets = [row["id"] for row in entities if row["kind"] in {"facility", "company", "supplier"}]
        return finish(contradiction_answer(view, records, query, targets=targets), "contradiction")
    if re.search(r"\b(?:what .*?\bknown|what did we know|evidence .*available|available evidence)\b", query) and not re.search(
            r"\b(?:renesas|naka|tsmc|suez|canal|outage|downtime|recovery)\b", query):
        return finish(_snapshot_answer(view, records), "timeline")
    if re.search(r"\b(?:remains? unknown|remains? uncertain|remains? unverified|still unknown|"
                 r"still uncertain|uncertainty remains|what (?:is|are) uncertain)\b", query):
        return finish(_uncertainty(by_id, view), "uncertainty")
    if historical_request:
        return finish(historical_answer(view, query), "history")
    if re.search(r"\b(?:outcome|follow.up|what did we learn afterward)\b", query):
        return finish(_outcome_answer(view), "outcome")
    if re.search(r"\b(?:approval blocked|review blocked|stale evidence|"
                 r"why .* (?:approval|review) .*block\w*|(?:was|were|is) .* (?:authorized|approved|decided))\b", query):
        return finish(_review_answer(view, by_id, query), "decision")
    if relationship_request:
        if inherit.get("focus") == "exposure" and inherit.get("screened"):
            company = {row["id"] for row in entities if row["kind"] == "company"}
            if not company and "company" in query:
                return finish(_abstain("Name the company whose connection to the screened facilities you want to check."),
                              "exposure")
            # Restrict follow-ups to the previous screen if explicitly referenced.
            if re.search(r"\b(?:those|these|them)\b", query):
                admissible = set(inherit["screened"])
                graph = view.get("ontology", {})
                edges = [edge for edge in graph.get("relationships", ())
                         if admissible & {edge["origin_id"], edge["target_id"]}]
                localized = dict(view) | {"ontology": graph | {"relationships": edges}, "relationships": []}
                return finish(relationship_answer(localized, entities, by_id, query), "relationship")
        return finish(relationship_answer(view, entities, by_id, query), "relationship")
    if geo_request:
        if geography and named_facilities:
            geography = geography | {"locations": [row for row in geography.get("locations", ())
                                                    if row["id"] in named_facilities]}
        screened = [row["id"] for row in (geography or {}).get("locations", ())
                    if row.get("within_screening_radius")]
        return finish(_geography(geography, by_id), "exposure")
    if re.search(r"\b(?:what happened|describe the incident|summari[sz]e the event)\b", query):
        return finish(_incident_answer(geography, by_id), "incident")
    if has_outage and re.search(r"\b(?:actual(?:ly)?|verified|real(?:ly)?|confirmed)\b", query) and not query.startswith("what if"):
        return finish(_abstain("The available evidence does not establish actual facility downtime or shipments."))
    if re.search(r"\b(?:alternatives|options|alternative scenarios)\b", query) and not re.search(r"\bif\b", query):
        return finish(_alternative_answer(view, fields, alternatives), "alternatives")

    if inherit.get("focus") == "scenario" and set(inherit.get("scenario", {})) == {"days", "stock", "capacity"} and compute:
        if hour == inherit.get("analysis_hour"):
            fields = dict(inherit["scenario"])
            plan = compute(fields)
            stresses = dict(inherit.get("stresses", {}))
    edit = _scenario_edits(query, fields, continuation=continuation)
    if edit is not None and not edit[0]:
        return finish(_abstain(edit[1]), "scenario")
    changes, validation = _stress_edits(query, entities)
    if validation:
        return finish(_abstain(validation), "scenario")
    if edit or changes:
        if plan is None or compute is None:
            return finish(_abstain("A validated inventory calculator is unavailable for this case and facility."), "scenario")
        if changes and stress is None:
            return finish(_abstain("A validated supplier and demand stress calculator is not configured for this case."),
                          "scenario")
        changed, description = edit or ({}, "")
        prior = plan
        fields = fields | changed
        if changes.get("failed_suppliers") and stresses.get("failed_suppliers"):
            changes["failed_suppliers"] = sorted(set(stresses["failed_suppliers"]) | set(changes["failed_suppliers"]))
        stresses.update(changes)
        if stresses and stress is not None:
            try:
                result = _stress_answer(stress({"inputs": fields, **stresses}), stresses, prior, view)
            except ValueError as error:
                return finish(_abstain(str(error)), "scenario")
        else:
            result = _plan_answer(compute(fields), prior, description, view)
            result["calculation"]["tool"] = "finance.versioned_inventory"
        return finish(result, "scenario")
    if re.search(r"\b(?:most sensitive|largest financial impact|sensitivity|reverse the recommendation)\b", query):
        return finish(_sensitivity(plan, fields, compute), "scenario")
    if plan and re.search(r"\b(?:how much|how many)\b.*\b(?:inventory|lots?|stock)\b.*"
                           r"\b(?:buy\w*|order\w*|purchas\w*|expedit\w*)\b", query):
        return finish(_plan_answer(plan, None, None, view), "scenario")
    if continuation and inherit.get("focus") == "scenario" and re.fullmatch(r"why\??|why did it change\??", query) and plan:
        if stresses and stress is not None:
            return finish(_stress_answer(stress({"inputs": fields, **stresses}), stresses, plan, view), "scenario")
        return finish(_plan_answer(plan, None, None, view), "scenario")

    result = answer(view, question, plan=plan, inputs=fields, compute=compute, geography=geography,
                    imported=imported)
    if result.get("calculation"):
        return finish(result, "scenario")
    if ranker is not None and result["status"] in {"retrieved", "abstained"} and query:
        ranked = ranked_evidence(view, question, imported=imported, ranker=ranker, mode=retrieval_mode, limit=5)
        if result["status"] == "retrieved" and ranked["mode"] in {"semantic", "hybrid"}:
            positions = {item["record"]["id"]: index for index, item in enumerate(ranked["candidates"])}
            result["citations"].sort(key=lambda item: positions.get(item["id"], 99))
            result["claims"].sort(key=lambda item: min((positions.get(identifier, 99)
                                                        for identifier in item["citation_ids"]), default=99))
        admitted = {item["id"] for item in result["citations"]}
        suggestions = [_evidence(item["record"]) | {"query_similarity": round(item["similarity"], 3)}
                       for item in ranked["candidates"] if item["record"]["id"] not in admitted
                       and item.get("similarity") is not None and item["similarity"] >= 0.35]
        result["semantic_suggestions"] = suggestions[:3]
        result["retrieval_mode"] = ranked["mode"]
    return finish(result)
