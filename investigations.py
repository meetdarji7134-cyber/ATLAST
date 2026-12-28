"""Deterministic, cutoff-scoped evidence retrieval and typed calculator answers."""

from collections import Counter
from datetime import datetime
from math import log
import re

from store import StoreError

MODE = "deterministic_evidence_and_calculators"
CLASSIFICATIONS = {
    "observed": "Observed fact",
    "reported": "Company-reported information",
    "derived": "Derived calculation",
    "inference": "Inference",
    "synthetic": "Synthetic assumption",
    "unverified": "Unverified claim",
    "unknown": "Unknown information",
}
STOP = {
    "a", "an", "and", "are", "as", "at", "been", "by", "did", "do", "does", "for", "from",
    "had", "has", "have", "how", "i", "in", "is", "it", "of", "on", "or", "our", "s", "the",
    "their", "this", "to", "was", "were", "what", "when", "where", "which", "who", "why",
    "will", "with", "would", "you",
}
ALIASES = {
    "companies": "company", "dependencies": "dependency", "earthquakes": "earthquake",
    "facilities": "facility", "recovered": "recovery", "recover": "recovery",
    "reported": "report", "reports": "report", "suppliers": "supplier",
    "lots": "lot", "charges": "charge", "tools": "tool",
}
_SMALL_NUMBERS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                  "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
                  "seventeen", "eighteen", "nineteen")
NUMBERS = {name: value for value, name in enumerate(_SMALL_NUMBERS)}
for _value, _prefix in enumerate(("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"), 2):
    NUMBERS[_prefix] = _value * 10
    for _unit, _name in enumerate(_SMALL_NUMBERS[1:10], 1):
        NUMBERS[f"{_prefix}-{_name}"] = NUMBERS[f"{_prefix} {_name}"] = _value * 10 + _unit
_SPOKEN = "|".join(sorted(NUMBERS, key=len, reverse=True))
_HUNDREDS = "|".join(_SMALL_NUMBERS[1:10])
SCENARIO_NUMBER_PATTERN = (
    r"[+-]?\d+(?:\.\d+)?|(?:" + _HUNDREDS + r") hundred(?: (?:and )?(?:" + _SPOKEN + r"))?|" + _SPOKEN
)
NAV_ITEMS = (
    "Which facilities are exposed to this earthquake?",
    "Why does the model recommend 800 lots?",
    "What changes if downtime is six days?",
    "What happens if backup capacity falls by 50%?",
    "What evidence contradicts this recommendation?",
    "Which assumptions have the largest financial impact?",
)


def tokenize(value):
    tokens = re.findall(r"[^\W_]+", value.casefold())
    return [ALIASES.get(token, token) for token in tokens if token not in STOP]


def _stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def visible_records(view, imported=(), *, superseded=False):
    cutoff = _stamp(view["as_of"])
    records = []
    for record in (*view.get("observations", ()), *imported):
        hour = record.get("available_hour")
        if type(hour) is not int or not 0 <= hour <= view["hours"]:
            continue
        if not superseded and not record.get("active", True):
            continue
        if record.get("case_id") not in (None, view.get("case", {}).get("id")):
            continue
        if record.get("site_id") not in (None, view.get("site", {}).get("id")):
            continue
        try:
            gates = [record[key] for key in ("published_at", "available_at", "known_after")
                     if record.get(key)]
            if any(_stamp(gate) > cutoff for gate in gates):
                continue
        except (ValueError, TypeError, AttributeError):
            # A malformed or timezone-free evidence timestamp cannot establish visibility.
            continue
        records.append(record)
    return records


def _terms(record):
    title = tokenize(record["title"])
    return title * 2 + tokenize(record["detail"])


def link_entities(view, question, imported=()):
    """Resolve named mentions against visible case entities, with no inferred aliases."""
    candidates = []
    for category, key in (("facility", "sites"), ("product", "products"), ("order", "orders")):
        candidates.extend((category, row["id"], row["name"]) for row in view.get(key, ()))
    for row in visible_records(view, imported):
        if row["source_id"] in ("usgs", "tsmc"):
            candidates.append(("source", row["source_id"], row["source_id"].upper()))
        exchange = row.get("provenance", {}).get("exchange_record")
        if exchange:
            candidates.append(("company", exchange["company_id"],
                               exchange["company_name"].removesuffix(" (fictional)")))
    words = " " + " ".join(re.findall(r"[^\W_]+", question.casefold())) + " "
    matches = {}
    for kind, id_, label in candidates:
        alias = " " + " ".join(re.findall(r"[^\W_]+", label.casefold())) + " "
        if alias.strip() and alias in words:
            matches[kind, id_] = dict(kind=kind, id=id_, name=label)
    return list(matches.values())


def search(view, question, *, limit=5, imported=()):
    """Rank eligible evidence with a small BM25 term-frequency baseline."""
    if type(limit) is not int or not 1 <= limit <= 10:
        raise StoreError(400, "Choose one to ten evidence matches.")
    query = set(tokenize(question))
    docs = visible_records(view, imported)
    if not docs or not query:
        return []
    tokens = [_terms(record) for record in docs]
    average_len = max(1, sum(map(len, tokens)) / len(tokens))
    document_frequency = Counter(token for words in tokens for token in set(words) & query)
    matches = []
    for record, words in zip(docs, tokens):
        frequencies = Counter(words)
        covered = query & frequencies.keys()
        if not covered:
            continue
        length_penalty = 1.2 * (0.25 + 0.75 * len(words) / average_len)
        score = sum(
            log(1 + (len(docs) - document_frequency[word] + 0.5) / (document_frequency[word] + 0.5))
            * frequencies[word] * 2.2 / (frequencies[word] + length_penalty) for word in covered
        )
        matches.append((score, record, covered))
    matches.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [{"score": round(score, 6), "record": record, "matched_terms": sorted(covered)}
            for score, record, covered in matches[:limit]]


def _evidence(record):
    classification = record["kind"] if record["kind"] in CLASSIFICATIONS else "unverified"
    return dict(id=record["id"], title=record["title"], excerpt=record["detail"],
                kind=classification, url=record.get("url"), available_hour=record["available_hour"],
                effective_at=record.get("effective_at") or record.get("effective_date"),
                published_at=record.get("published_at") or record.get("publication_date"),
                available_at=record.get("available_at") or record.get("known_after"),
                version=record.get("version") or record.get("document_version"),
                digest=record.get("content_digest") or record.get("source_digest"),
                source=record.get("source_name", record.get("source_id", "Scoped evidence")),
                active=record.get("active", True))


def _derived(id_, title, excerpt, *, route=None):
    return dict(id=id_, title=title, excerpt=excerpt, kind="derived", url=route, active=True)


def _result(status, claims, citations=(), *, calculation=None):
    unique = {row["id"]: row for row in citations}
    return dict(mode=MODE, status=status, claims=claims, citations=list(unique.values()),
                calculation=calculation)


def _claim(kind, text, *ids):
    return dict(kind=kind, text=text, citation_ids=list(dict.fromkeys(ids)))


def _abstain(reason, citations=()):
    return _result("abstained", [_claim("unknown", reason, *(row["id"] for row in citations))], citations)


def _money(value):
    return f"${value:,.2f}"


def _plan_answer(plan, baseline, changed, view):
    scenario_id = "scenario-calculation"
    scenarios = ", ".join(
        f"{row['days']} days at {row['weight']:.0%} with {row['shortage']:,} lots short before intervention"
        for row in plan["scenarios"]
    )
    source = _derived(scenario_id, "ATLAS deterministic scenario output",
                      f"{scenarios}. Scenario weighted with supplied assumptions.", route="/lab")
    outcome = f"{plan['order']:,} lots" if plan["order"] else "hold the order (0 lots)"
    claims = [_claim("derived", f"Modeled recommendation: {outcome}. Expected cost is "
                                f"{_money(plan['cost'])} versus {_money(plan['baseline'])} with no intervention.",
                     scenario_id)]
    citations = [source]
    if baseline is not None:
        uses = f"Changed {changed}. Prior recommendation: {baseline['order']:,} lots. "
        uses += f"Modeled savings changed from {_money(baseline['savings'])} to {_money(plan['savings'])}."
        claims.append(_claim("derived", uses, scenario_id))
    args = plan["assumptions"]
    claims.append(_claim("synthetic", f"Inputs: {plan['days']} disruption days, {plan['stock']:,} stock lots, "
                                     f"{plan['capacity']:,} backup lots and {args['demand']:,} daily demand lots. "
                                     f"The model compares a {_money(args['premium'])} per-lot expedite "
                                     f"premium plus a {_money(args['fixed'])} setup cost against "
                                     f"{_money(args['margin'])} of lost contribution per unmet lot.", scenario_id))
    explanatory = ", ".join(f"the {row['days']}-day case" for row in plan["scenarios"])
    claims.append(_claim("derived", f"One order quantity applies across {explanatory}. "
                                    "The engine evaluates the exact shortage and capacity breakpoints.", scenario_id))
    binding = view.get("inventory_binding")
    if binding and baseline is None:
        fields = binding["fields"]
        descriptions = []
        for key in ("stock", "capacity"):
            field = fields[key]
            descriptions.append(f"{key}: {field['source'].replace('_', ' ')}")
            records = field["records"]
            if records:
                descriptions[-1] += f" ({', '.join(row['record_id'] for row in records)})"
        claims.append(_claim("derived", f"Input trace: {' | '.join(descriptions)}.", scenario_id))
    return _result("answered", claims, citations, calculation={"plan": plan, "baseline": baseline, "change": changed})


_DURATION = re.compile(r"(?<![\w.-])(" + SCENARIO_NUMBER_PATTERN + r")\s*(?:-\s*)?"
                       r"(?:(fewer|less|more|extra|additional)\s+)?days?\b")
_PERCENT = re.compile(r"(?<![\w.-])(" + SCENARIO_NUMBER_PATTERN + r")\s*(?:%|percent\b)")


def scenario_number(token):
    """Read a bounded magnitude without dropping punctuation or a sign."""
    if token in NUMBERS:
        return NUMBERS[token]
    if " hundred" in token:
        high, _, low = token.partition(" hundred")
        return NUMBERS[high] * 100 + NUMBERS.get(low.strip().removeprefix("and "), 0)
    if not token.lstrip("+").isdecimal() or len(token) > 9:
        raise ValueError("Enter a nonnegative whole number.")
    return int(token)


def _scenario_change(question, base_inputs):
    """Interpret one validated scenario edit or return an explicit clarification."""
    durations = list(_DURATION.finditer(question))
    if durations and re.search(r"downtime|disruption|outage|duration", question):
        if len(durations) != 1 or "days" not in base_inputs:
            return {}, "Specify one whole-number disruption duration or change."
        match = durations[0]
        token = match.group(1)
        prefix = question[max(0, match.start() - 42):match.start()]
        try:
            value = scenario_number(token)
        except ValueError:
            return {}, "The disruption duration must be a nonnegative whole number."
        if re.search(r"\b(?:negative|minus)\s*$", prefix):
            return {}, "The disruption duration must be a nonnegative whole number."
        suffix = question[match.end():match.end() + 15]
        relative_up = re.search(r"\b(another|additional)\s*$|\b(?:extend(?:s|ed)?|increase(?:s|d)?|"
                                r"rise[sd]?|grow[s]?|(?:goes|go) up)\s+by\s*$", prefix)
        relative_down = re.search(r"\b(?:reduce(?:s|d)?|shorten(?:s|ed)?|decrease(?:s|d)?|"
                                  r"falls?|drops?|(?:goes|go) down)\s+by\s*$", prefix)
        if (match.group(2) in ("more", "additional", "extra") or
                re.search(r"\b(?:more|additional|extra)\s+$", prefix) or re.match(r"\s+(?:more|longer)\b", suffix)):
            relative_up = True
        if (match.group(2) in ("fewer", "less") or re.search(r"\b(?:fewer|less)\s+$", prefix) or
                re.match(r"\s+(?:fewer|less|shorter)\b", suffix)):
            relative_down = True
        if relative_up and relative_down:
            return {}, "Clarify whether the disruption duration goes up or down."
        days = base_inputs["days"] + value if relative_up else base_inputs["days"] - value if relative_down else value
        if not 0 <= days <= 90:
            return {}, "The validated disruption range is zero to 90 days."
        return {"days": days}, f"disruption duration to {days} days"
    if "capacity" in question and "capacity" in base_inputs:
        percents = list(_PERCENT.finditer(question))
        if percents or re.search(r"\b(?:half|halve)\b", question):
            if len(percents) > 1:
                return {}, "Specify one capacity change at a time."
            amount_token = percents[0].group(1) if percents else "50"
            try:
                amount = scenario_number(amount_token)
            except ValueError:
                return {}, "Enter one nonnegative whole percentage to change backup capacity."
            down = re.search(r"fall|drop|reduc|decreas|down|lower|less|half|halv", question)
            up = re.search(r"ris(e|es|ing)|increas|grow|higher|more|doubl", question)
            if not 0 <= amount <= 100 or bool(down) == bool(up):
                return {}, "Specify a capacity reduction or increase of zero to 100 percent."
            capacity = base_inputs["capacity"] * (100 - amount if down else 100 + amount) // 100
            if capacity > 100000:
                return {}, "The adjusted capacity exceeds the supported 100,000-lot range."
            return {"capacity": capacity}, f"backup capacity {'down' if down else 'up'} {amount}% to {capacity:,} lots"
        if re.search(r"\b(?:outage|disruption|downtime)\b", question) and durations:
            return None
        amount = re.search(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s+lots?(?:\s+of)?\s+"
                           r"(?:backup\s+)?capacity\b|\bcapacity\s+(?:to|is|equals)\s+"
                           r"([+-]?\d+(?:\.\d+)?)\s+lots?\b", question)
        if amount:
            token = amount.group(1) or amount.group(2)
            if not token.isdecimal() or len(token) > 6 or int(token) > 100000:
                return {}, "The supported backup capacity is zero to 100,000 whole lots."
            return {"capacity": int(token)}, f"backup capacity to {int(token):,} lots"
    return None


def _comparison(question, plan, base_inputs, compute, view):
    edit = _scenario_change(question, base_inputs)
    if edit is None:
        return None
    changed, description = edit
    if not changed:
        return _abstain(description)
    if plan is None or compute is None:
        return _abstain("A financial calculator is unavailable for this site.")
    return _plan_answer(compute(base_inputs | changed), plan, description, view)


def _sensitivity(plan, base_inputs, compute):
    if plan is None or compute is None:
        return _abstain("A sensitivity calculator is unavailable for this site.")
    cases = (
        ("Three fewer disruption days", {"days": max(0, base_inputs["days"] - 3)}),
        ("Up to 100 more stock lots", {"stock": min(100000, base_inputs["stock"] + 100)}),
        ("Half the backup limit", {"capacity": base_inputs["capacity"] // 2}),
    )
    results = [(title, compute(base_inputs | changed)) for title, changed in cases]
    results.sort(key=lambda item: -abs(item[1]["savings"] - plan["savings"]))
    citation = _derived("calculator-sensitivity", "ATLAS sensitivity runs",
                        "Each run changed one scenario input while holding the remaining inputs fixed.",
                        route="/lab")
    claims = [_claim("derived", "Largest absolute changes in modeled savings among these three tested shifts:",
                     citation["id"])]
    claims.extend(_claim("derived", f"{name}: {_money(output['savings'])} modeled savings and "
                                   f"{output['order']:,} lots recommended.", citation["id"]) for name, output in results)
    return _result("answered", claims, [citation], calculation={"plan": plan, "comparisons": results})


def _geography(data, records):
    if not data or not data.get("incident"):
        return _abstain("Verified incident coordinates are unavailable at this replay cutoff.")
    incident = data["incident"]
    cited = records.get(incident["evidence_id"])
    if cited is None:
        return _abstain("No dated source supports this incident at the selected replay cutoff.")
    sources = [_evidence(cited)]
    geo = _derived("epicenter-distance", "ATLAS geographic screening",
                   data["dependence_note"], route="/global")
    sources.append(geo)
    exposed = [row for row in data["locations"] if row.get("within_screening_radius")]
    claims = [_claim("derived", f"{len(exposed)} listed {'facility is' if len(exposed)==1 else 'facilities are'} within the "
                                f"{data['radius_km']:,} km screening radius.", cited["id"], geo["id"])]
    for site in exposed:
        labels = [cited["id"], geo["id"]]
        if site.get("source_url"):
            citation = dict(id=f"facility-{site['id']}", kind="reported", title=site["name"],
                            excerpt=site.get("description", "Public facility listing."),
                            url=site["source_url"], active=True)
            sources.append(citation)
            labels.append(citation["id"])
        claims.append(_claim("derived", f"{site['name']} is {site['distance_km']:,.1f} km "
                                        "from the attributed incident origin.", *labels))
    claims.append(_claim("unknown", "Geographic proximity does not establish facility downtime.",
                         *(row["id"] for row in sources)))
    return _result("answered", claims, sources)


def _relationships(view, records, *, disclosure_only):
    claims, citations = [], []
    for edge in view.get("relationships", []):
        row = records.get(edge["evidence_id"])
        if row is None or (disclosure_only and (edge["synthetic"] or row["kind"] not in {"reported", "observed"})):
            continue
        evidence = _evidence(row)
        classification = "synthetic" if edge["synthetic"] else evidence["kind"]
        claims.append(_claim(classification, f"{edge['source_name']} → {edge['target_name']}"
                             f" ({edge['kind']}).", row["id"]))
        citations.append(evidence)
    if not claims:
        reason = ("No public disclosure at this cutoff documents a business dependency for this facility."
                  if disclosure_only else "No documented business dependency is available at this cutoff.")
        return _abstain(reason)
    return _result("answered", claims, citations)


def _uncertainty(records, view):
    evidence = [row for row in records.values() if row["source_id"] in ("usgs", "tsmc", "operations-a", "operations-b")]
    citations = [_evidence(row) for row in evidence]
    if not evidence:
        return _abstain("The evidence available at this cutoff does not establish factory uptime or shipments.")
    claims = [_claim("unknown", "Actual supplier uptime, shipments and outage duration remain unverified.",
                     *(row["id"] for row in evidence))]
    claims += [_claim(row["kind"], row["detail"], row["id"]) for row in evidence]
    if not view["approval"]["allowed"]:
        claims.append(_claim("inference", view["approval"]["reason"] or "Review is blocked until evidence is fresh.",
                             *(row["id"] for row in evidence)))
    return _result("answered", claims, citations)


def _answer(view, question, *, plan, inputs, compute, geography, imported):
    if not isinstance(question, str) or len(question) > 240:
        raise StoreError(400, "Enter an investigation question of 240 characters or fewer.")
    normalized = question.casefold().strip()
    if not normalized:
        return _abstain("Enter a question about this case, its evidence or its financial model.")
    observed_outage = re.search(r"\b(actual|verified|real|confirmed)\b.*\b(downtime|uptime|outage)\b", normalized)
    if observed_outage:
        return _abstain("The available evidence does not establish the facility's actual downtime.")
    records = {row["id"]: row for row in visible_records(view, imported)}
    base_inputs = inputs or ({key: plan[key] for key in ("days", "stock", "capacity")} if plan else {})
    comparison = _comparison(normalized, plan, base_inputs, compute, view)
    if comparison is not None:
        return comparison
    if any(word in normalized for word in ("largest financial impact", "sensitivity", "most sensitive")):
        return _sensitivity(plan, base_inputs, compute)
    if (any(word in normalized for word in ("recommend", "modeled savings", "model work", "expected cost"))
            or re.search(r"\bwhy\b.*\b(lots?|order)\b", normalized)):
        if any(word in normalized for word in ("contradict", "reliable", "verify", "evidence")):
            return _uncertainty(records, view)
        if plan is not None:
            return _plan_answer(plan, None, None, view)
    if any(word in normalized for word in ("exposed", "epicenter", "radius", "closest")):
        if any(word in normalized for word in ("facility", "facilities", "earthquake", "epicenter", "radius")):
            return _geography(geography, records)
    if re.search(r"\b(dependency|dependencies|relationship|relationships)\b", normalized):
        return _relationships(view, records, disclosure_only="disclosure" in normalized)
    if any(word in normalized for word in ("remains unknown", "remain unknown", "unverified", "confirmed disruption")):
        return _uncertainty(records, view)

    query = set(tokenize(normalized))
    named = query & {"usgs", "tsmc", "cedar"}
    results = search(view, question, imported=imported)
    subject = set().union(*(set(tokenize(entity["name"])) for entity in link_entities(view, question, imported)
                            if entity["kind"] in ("source", "company")))
    specific = query - subject
    minimum = min(2, len(specific)) if subject else (1 if len(query) <= 2 else 2)
    evidence = [
        item["record"] for item in results
        if len(set(item["matched_terms"]) & specific) >= minimum
        and (not named or named <= set(_terms(item["record"])))
    ][:3]
    if not evidence:
        return _abstain("Insufficient case evidence at this cutoff to answer the question.")
    citations = [_evidence(row) for row in evidence]
    claims = [_claim(row["kind"], row["detail"], row["id"]) for row in evidence]
    return _result("retrieved", claims, citations)


def answer(view, question, *, plan=None, inputs=None, compute=None, geography=None, imported=(), ranker=None):
    """Answer from retrieved text or validated calculations without changing the ledger."""
    result = _answer(view, question, plan=plan, inputs=inputs, compute=compute, geography=geography,
                     imported=imported)
    result["entities"] = link_entities(view, question, imported)
    if ranker is not None and question.strip() and result["status"] in ("retrieved", "abstained"):
        records = visible_records(view, imported)
        ranked = ranker.rank(ranker.prepare(records), question, limit=3)
        by_id = {row["id"]: row for row in records}
        result["semantic_suggestions"] = [
            _evidence(by_id[id_]) | {"query_similarity": round(score, 3)}
            for score, id_ in ranked if id_ in by_id and score >= 0.35
        ]
    return result
