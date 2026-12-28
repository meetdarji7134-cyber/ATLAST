"""Evidence-scoped entity links, reproducible retrieval ranks and explicit comparisons."""

from collections import defaultdict
import re
from analyst_context import stamp
from investigations import _abstain, _claim, _evidence, _result, search, visible_records

SUPPLIERS = {
    "pacific-backup": ("Pacific Backup", "primary backup supplier", "primary supplier"),
    "harbor-alternate": ("Harbor Alternate", "alternative supplier", "alternate supplier"),
    "inland-candidate": ("Inland Candidate",),
}
COMPANY_ALIASES = {
    "tsmc": ("TSMC", "Taiwan Semiconductor Manufacturing Company"),
    "renesas": ("Renesas", "Renesas Electronics"),
}


def _phrase(text):
    # Stop-word filtering would turn the precise alias "Fab A" into the ambiguous "Fab".
    return " " + " ".join(re.findall(r"[^\W_]+", text.casefold())) + " "


def catalog(view, imported=(), geography=None):
    """Collect aliases from this snapshot, including admitted geo and imported evidence."""
    objects = {}

    def add(kind, identifier, name, aliases=(), **extra):
        candidate = objects.setdefault((kind, identifier), {"kind": kind, "id": identifier,
                                                            "name": name, "terms": set()})
        candidate["terms"].update(_phrase(term) for term in (identifier, name, *aliases) if term)
        candidate.update(extra)

    for kind, key in (("facility", "sites"), ("product", "products"), ("order", "orders")):
        for row in view.get(key, ()):
            add(kind, row["id"], row["name"], row.get("aliases") or ())
    for row in view.get("ontology", {}).get("objects", ()):
        if row["kind"] not in {"evidence", "decision", "recommendation", "scenario", "outcome"}:
            kind = "order" if row["kind"] == "customer order" else row["kind"]
            add(kind, row["id"], row["label"], row.get("aliases") or ())
    if view.get("decision_scope"):
        for identifier, names in SUPPLIERS.items():
            add("supplier", identifier, names[0], names[1:])
    scoped_locations = (geography or {}).get("locations", ()) if geography else ()
    for row in scoped_locations:
        if row.get("kind") in ("facility", "public"):
            add("facility", row["id"], row["name"], row.get("aliases") or ())
            if row.get("company") in COMPANY_ALIASES["tsmc"]:
                add("company", "tsmc", "TSMC", COMPANY_ALIASES["tsmc"])
    for row in visible_records(view, imported):
        source = row.get("source_id", "")
        if source in COMPANY_ALIASES:
            add("company", source, COMPANY_ALIASES[source][0], COMPANY_ALIASES[source])
        if source == "usgs":
            add("source", "usgs", "USGS", ("United States Geological Survey",))
    return objects


def resolve(question, candidates, previous=(), *, contextual=False):
    """Recognize longest known mentions and retain ambiguity instead of guessing."""
    q = _phrase(question)
    mentions = defaultdict(list)
    for candidate in candidates.values():
        for term in candidate["terms"]:
            if term.strip() and term in q:
                mentions[term].append(candidate)
    output = {}
    ambiguous = []
    covered = set()
    for term, items in sorted(mentions.items(), key=lambda item: (-len(item[0]), item[0])):
        keys = {(row["kind"], row["id"]) for row in items}
        if any(term in accepted and keys <= same for accepted, same in covered):
            continue
        # The graph's display-only backup supplier maps to the finance catalog's stable ID.
        if keys == {("supplier", "backup"), ("supplier", "pacific-backup")}:
            items = [row for row in items if row["id"] == "pacific-backup"]
            keys = {("supplier", "pacific-backup")}
        if len(keys) > 1:
            ambiguous.append({"mention": term.strip(), "candidates": sorted(row["name"] for row in items)})
            continue
        item = items[0]
        output[(item["kind"], item["id"])] = item
        covered.add((term, frozenset(keys)))
    if contextual:
        present = {item["kind"] for item in output.values()}
        for value in previous:
            key = (value.get("kind"), value.get("id"))
            if key in candidates and key[0] not in present:
                output[key] = candidates[key]
    return ([{key: row[key] for key in ("kind", "id", "name")} for row in output.values()][:10],
            ambiguous)


def ranked_evidence(view, question, *, imported=(), ranker=None, mode="hybrid", limit=10):
    """Return scoped ranked candidates. Scores never certify evidence as an answer."""
    if mode not in {"lexical", "semantic", "hybrid"} or type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("Choose lexical, semantic or hybrid retrieval and a limit of one to ten.")
    lexical = search(view, question, limit=10, imported=imported)
    documents = {record["id"]: record for record in visible_records(view, imported)}
    lex_ids = [item["record"]["id"] for item in lexical]
    semantic = {}
    if mode != "lexical" and ranker is not None and documents:
        try:
            for score, identifier in ranker.rank(ranker.prepare(tuple(documents.values())), question, limit=10):
                if identifier in documents and identifier not in semantic and -1 <= score <= 1:
                    semantic[identifier] = float(score)
        except Exception:
            # Optional inference runtimes expose backend-specific exception classes.
            return {"mode": "lexical_fallback", "candidates": lexical[:limit]}
    if mode == "lexical" or not semantic:
        return {"mode": "lexical" if mode == "lexical" or ranker is None else "lexical_fallback",
                "candidates": lexical[:limit]}
    lex_positions = {identifier: rank for rank, identifier in enumerate(lex_ids, 1)}
    semantic_positions = {identifier: rank for rank, identifier in enumerate(semantic, 1)}
    ids = set(semantic) if mode == "semantic" else set(lex_ids) | set(semantic)
    rows = []
    for identifier in ids:
        left = lex_positions.get(identifier)
        right = semantic_positions.get(identifier)
        score = semantic[identifier] if mode == "semantic" else (
            (0.55 / (30 + left) if left else 0.0) + (0.45 / (30 + right) if right else 0.0)
        )
        rows.append({"record": documents[identifier], "score": round(score, 8),
                     "lexical_rank": left, "semantic_rank": right, "similarity": semantic.get(identifier)})
    rows.sort(key=lambda row: (-row["score"], row["record"]["id"]))
    return {"mode": mode, "candidates": rows[:limit]}


def relationship_answer(view, entities, records, question):
    """Traverse only admissible evidence edges and distinguish hypothetical links."""
    graph = view.get("ontology") or {}
    nodes = {row["id"]: row for row in graph.get("objects", ())}
    edges = []
    for original in graph.get("relationships", ()):
        source, target, proof = original["origin_id"], original["target_id"], original.get("evidence_id")
        if proof in records and source in nodes and target in nodes:
            edges.append(original | {"left": nodes[source]["label"], "right": nodes[target]["label"]})
    for row in view.get("relationships", ()):
        if row.get("evidence_id") in records and not any(
            old["origin_id"] == row["source_id"] and old["target_id"] == row["target_id"] and
            old["kind"] == row["kind"] for old in edges
        ):
            edges.append({"origin_id": row["source_id"], "target_id": row["target_id"],
                          "evidence_id": row["evidence_id"], "kind": row["kind"],
                          "left": row["source_name"], "right": row["target_name"], "synthetic": row["synthetic"]})
    documented = any(term in question for term in ("documented", "public", "verified", "disclosure", "actual", "real"))
    explicit_companies = {row["id"] for row in entities if row["kind"] == "company"}
    if documented:
        edges = [row for row in edges if not row.get("synthetic") and
                 records[row["evidence_id"]]["kind"] in {"observed", "reported"} and
                 # Evidence about an event does not document an enterprise supply link.
                 row["kind"] not in {"occurred in", "reports tool recovery after"}]
    if explicit_companies:
        # A mentioned issuer must appear in the connection, not just elsewhere in the case.
        edges = [row for row in edges if {row["origin_id"], row["target_id"]} & explicit_companies]
    else:
        selected = {row["id"] for row in entities if row["kind"] in {"facility", "supplier", "product", "order"}}
        if "upstream" in question or "downstream" in question:
            start, end = ("target_id", "origin_id") if "upstream" in question else ("origin_id", "target_id")
            frontier = selected or {view["site"]["id"]}
            visited = set(frontier)
            reached = []
            while frontier:
                connected = [row for row in edges if row[start] in frontier]
                reached.extend(connected)
                frontier = {row[end] for row in connected} - visited
                visited.update(frontier)
            edges = reached
        elif selected:
            edges = [row for row in edges if {row["origin_id"], row["target_id"]} & selected]
    if not edges:
        return _abstain("No admissible evidence documents that relationship at this cutoff.")
    claims, citations = [], []
    for edge in edges[:10]:
        proof = records[edge["evidence_id"]]
        classification = "synthetic" if edge.get("synthetic") else proof["kind"]
        claims.append(_claim(classification, f"{edge['left']} → {edge['right']} ({edge['kind']}).", proof["id"]))
        citations.append(_evidence(proof))
    return _result("answered", claims, citations)


def contradiction_answer(view, rows, question, *, targets=()):
    """Compare explicit comparable ranges only. Forecast variance is a separate question."""
    pairs = defaultdict(list)
    filters = {identifier.casefold() for identifier in targets}
    for row in rows:
        assertions = row.get("assertions")
        if not isinstance(assertions, list):
            continue
        for claim in assertions:
            if not isinstance(claim, dict) or claim.get("measurement") != "actual":
                continue
            key = tuple(claim.get(field) for field in ("subject_id", "metric", "unit", "period"))
            if not all(isinstance(value, str) and value.strip() for value in key) or (filters and key[0].casefold() not in filters):
                continue
            low, high = claim.get("lower"), claim.get("upper")
            if type(low) is not int or type(high) is not int or not -10**15 <= low <= high <= 10**15:
                continue
            pairs[(*key, row["kind"] == "synthetic")].append((low, high, row))
    conflicts = []
    for (subject, metric, unit, period, hypothetical), by_key in pairs.items():
        for offset, (low, high, row) in enumerate(by_key):
            for other_low, other_high, other in by_key[offset + 1:]:
                if row["id"] != other["id"] and (high < other_low or other_high < low):
                    conflicts.append((subject, metric, unit, period, hypothetical,
                                      low, high, row, other_low, other_high, other))
    if conflicts:
        claims, citations = [], []
        for subject, metric, unit, period, hypothetical, low, high, first, second_low, second_high, second in conflicts[:5]:
            descriptions = f"{low:,}–{high:,} and {second_low:,}–{second_high:,} {unit}"
            claims.append(_claim("synthetic" if hypothetical else "inference",
                                 f"Potential conflict for {subject}, {metric}, {period}: "
                                 f"the admissible sources claim {descriptions}. This warrants review.",
                                 first["id"], second["id"]))
            citations.extend((_evidence(first), _evidence(second)))
        return _result("answered", claims, citations)
    operational = [row for row in rows if row.get("source_id") in ("usgs", "tsmc", "operations-a", "operations-b")]
    refs = [_evidence(row) for row in operational[:8]]
    claims = [_claim("unknown", "No comparable conflicting claims were found in the scoped evidence. "
                                "That does not establish that the recommendation is correct.",
                     *(row["id"] for row in refs))]
    if operational:
        claims.extend(_claim(row["kind"], row["detail"], row["id"]) for row in operational[:8])
    return _result("abstained", claims, refs)


def historical_answer(view, question):
    """Read dated public archives without importing another case's business relationships."""
    from historical import read_corpus

    cutoff = stamp(view["as_of"])
    chosen = []
    names = []
    if any(term in question for term in ("renesas", "naka", "tohoku", "2011")):
        names.append("naka-2011")
    if any(term in question for term in ("tsmc", "hualien", "taiwan", "2024")):
        names.append("hualien-2024")
    if any(term in question for term in ("suez", "ever given", "canal")):
        names.append("suez-2021")
    if not names:
        template = view["case"].get("template_id") or view["case"]["id"]
        names = [{"taiwan-2024": "hualien-2024"}.get(template, template)]
    for case in read_corpus()["cases"]:
        if case["id"] not in names:
            continue
        eligible = [record for record in case["records"]
                    if record.get("replay_available_at")
                    and stamp(record["replay_available_at"]) <= cutoff]
        if eligible:
            chosen.append((case, eligible))
    if not chosen:
        return _abstain("No dated public archive result is available for that case at this cutoff.")
    claims, refs = [], []
    wants_outcome = any(term in question for term in (
        "outcome", "afterward", "after the event", "eventually", "actually", "restor", "recover",
        "resume", "what happened"))
    wants_forecast = any(term in question for term in ("forecast", "expect", "predict", "plan", "compare", "contrast"))
    for case, eligible in chosen:
        targets = {row["id"]: row for row in case.get("targets", ())}
        latest = {}
        for record in eligible:
            for item in record.get("claims", ()):
                latest[item["target"], item["category"]] = (record, item)
        wanted = {"forecast", "outcome"} if wants_forecast else {"outcome"} if wants_outcome else {"forecast", "outcome"}
        candidates = [(target, category, record, item) for (target, category), (record, item) in latest.items()
                      if category in wanted]
        if not candidates and wants_outcome:
            note = eligible[-1]
            refs.append(_archive_citation(note))
            claims.append(_claim("unknown", f"No published outcome for {case['title']} was available at this cutoff.",
                                 "archive:" + note["id"]))
            continue
        if not candidates:
            note = eligible[-1]
            refs.append(_archive_citation(note))
            claims.append(_claim(_archive_kind(note), f"{case['title']}: {note['summary']}", "archive:" + note["id"]))
            continue
        for target, category, record, item in candidates[:5]:
            label = targets.get(target, {}).get("label", target)
            refs.append(_archive_citation(record))
            claims.append(_claim(_archive_kind(record), f"{case['title']} · {label} ({category}): "
                                 f"{item['description']}", "archive:" + record["id"]))
    return _result("answered" if any(claim["kind"] != "unknown" for claim in claims) else "abstained", claims, refs)


def _archive_kind(record):
    return "observed" if record["kind"] == "observed" else "reported"


def _archive_citation(record):
    return {"id": "archive:" + record["id"], "title": record["title"], "excerpt": record["summary"],
            "kind": _archive_kind(record), "url": record["source_url"], "active": True,
            "published_at": record.get("published_at") or record.get("document_date"),
            "available_at": record["replay_available_at"], "effective_at": record.get("effective_on"),
            "version": record.get("document_version"), "digest": record.get("content_digest")}
