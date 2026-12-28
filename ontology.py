"""Cutoff-gated typed dependency graph for the semiconductor exercise."""
from collections import defaultdict, deque
from datetime import datetime, timedelta

OBJECTS = (
    ("taiwan", "region", "Taiwan", None),
    ("hualien", "natural disaster", "Hualien earthquake", None),
    ("atlas-semi", "company", "Atlas Semiconductor", "fab-a"),
    ("fabricator", "supplier", "Formosa Foundry", "fab-a"),
    ("backup", "supplier", "Pacific Backup", "fab-a"),
    ("fab-a", "facility", "Fab A", "fab-a"),
    ("fab-b", "facility", "Fab B", "fab-b"),
    ("substrate", "component", "Substrate X", "fab-a"),
    ("chip-x", "product", "Chip X", "fab-a"),
    ("chip-y", "product", "Chip Y", "fab-b"),
    ("stock-x", "inventory position", "Chip X on-hand inventory", "fab-a"),
    ("air-cargo", "transportation dependency", "Air cargo alternative", "fab-a"),
    ("order-17", "customer order", "Order 17", "fab-a"),
    ("order-42", "customer order", "Order 42", "fab-b"),
    ("nova", "customer", "Nova Electronics", "fab-a"),
    ("tsmc-disclosure", "financial disclosure", "TSMC April earnings call", None),
)
EDGES = (
    ("hualien", "taiwan", "occurred in", "usgs-report"),
    ("taiwan", "fab-a", "contains illustrative facility", "enterprise-relationships"),
    ("atlas-semi", "fab-a", "depends on", "enterprise-relationships"),
    ("fabricator", "fab-a", "operates fictional facility", "enterprise-relationships"),
    ("substrate", "chip-x", "required by", "enterprise-relationships"),
    ("backup", "substrate", "alternative supply", "enterprise-relationships"),
    ("backup", "air-cargo", "ships via", "enterprise-relationships"),
    ("air-cargo", "stock-x", "replenishes", "enterprise-relationships"),
    ("chip-x", "stock-x", "tracked by", "enterprise-relationships"),
    ("stock-x", "order-17", "satisfies", "enterprise-relationships"),
    ("order-17", "nova", "committed to", "enterprise-relationships"),
    ("tsmc-disclosure", "hualien", "reports tool recovery after", "tsmc-call"),
)
PUBLIC_OBJECTS = {"taiwan", "hualien", "tsmc-disclosure"}


def graph_at(view):
    site = view["site"]["id"]
    case = view["case"]
    seeded = case["id"] == "taiwan-2024" or case.get("template_id") == "taiwan-2024"
    evidence = {row["id"]: row for row in view["observations"]}
    gates = {"hualien": "usgs-report", "tsmc-disclosure": "tsmc-call"}
    objects = []
    if seeded and case["synthetic"]:
        objects = [{"id": identifier, "kind": kind, "label": label,
                    "synthetic": identifier not in PUBLIC_OBJECTS}
                   for identifier, kind, label, scope in OBJECTS
                   if scope in (None, site) and (identifier not in gates or gates[identifier] in evidence)]
    entities = {row["id"]: row for row in objects}
    for kind, records in (("facility", [view["site"]]), ("product", view.get("products", ())),
                          ("customer order", view.get("orders", ()))):
        for row in records:
            entities[row["id"]] = {"id": row["id"], "kind": kind, "label": row["name"],
                                   "synthetic": row["synthetic"]}
    objects = list(entities.values())
    for row in view.get("decisions", ()):
        objects.extend((
            {"id": row["scenario_id"], "kind": "scenario",
             "label": f"{row['snapshot']['plan']['days']} day scenario", "synthetic": True},
            {"id": row["id"], "kind": "decision", "label": f"{row['status'].capitalize()} proposal", "synthetic": True},
            {"id": "recommendation-" + row["id"], "kind": "recommendation",
             "label": f"{row['snapshot']['plan']['order']:,} modeled lots", "synthetic": True},
        ))
    objects.extend({"id": row["id"], "kind": "evidence", "label": row["title"],
                    "synthetic": row["synthetic"]} for row in evidence.values())
    objects.extend({"id": row["id"], "kind": "outcome", "label": "Recorded exercise outcome",
                    "synthetic": True} for row in view.get("outcomes", ()))
    visible = {row["id"] for row in objects}
    edges = []
    for origin, target, kind, proof in EDGES if seeded else ():
        if origin not in visible or target not in visible or proof not in evidence:
            continue
        record = evidence[proof]
        edges.append({"id": f"{origin}-{target}", "origin_id": origin, "target_id": target,
                      "kind": kind, "evidence_id": proof, "source_id": record["source_id"],
                      "valid_from": record["effective_at"], "valid_to": None,
                      "observed_at": record["ingested_at"], "available_at": record["available_at"],
                      "confidence": "exercise" if record["synthetic"] else "source-reported",
                      "verification": "declared" if record["synthetic"] else record["kind"],
                      "evidence_superseded": not record["active"], "synthetic": record["synthetic"]})
    for link in view.get("relationships", ()):
        origin, target = link["source_id"], link["target_id"]
        proof = evidence.get(link["evidence_id"])
        if origin in visible and target in visible and proof is not None:
            edges.append({
                "id": link["id"], "origin_id": origin, "target_id": target, "kind": link["kind"],
                "evidence_id": proof["id"], "source_id": proof["source_id"],
                "valid_from": link["effective_at"], "valid_to": link["effective_until"],
                "observed_at": proof["ingested_at"], "available_at": proof["available_at"],
                "confidence": "exercise" if link["synthetic"] else "source-reported",
                "verification": link["status"], "evidence_superseded": not proof["active"],
                "synthetic": link["synthetic"],
            })
    decisions = {row["id"]: row for row in view.get("decisions", ())}

    def connect(origin, target, kind, decision, *, available_at=None, recorded_at=None):
        if origin not in visible or target not in visible:
            return
        snapshot = decision["snapshot"]
        effective = available_at or snapshot["as_of"]
        attached = snapshot["approval"]["critical_evidence_ids"] or snapshot["evidence_ids"]
        proof = evidence.get(attached[0]) if attached else None
        edges.append({
            "id": f"{origin}-{target}", "origin_id": origin, "target_id": target, "kind": kind,
            "evidence_id": proof["id"] if proof else None, "source_id": proof["source_id"] if proof else None,
            "valid_from": effective, "valid_to": None, "observed_at": recorded_at or decision["recorded_at"],
            "available_at": effective, "confidence": "captured",
            "verification": "derived", "evidence_superseded": bool(proof and not proof["active"]),
            "synthetic": True,
        })

    for decision in decisions.values():
        scenario = decision["scenario_id"]
        recommendation = "recommendation-" + decision["id"]
        scope = decision["snapshot"].get("decision_scope") or view.get("decision_scope") or {}
        connect(scope.get("product_id"), scenario, "modeled in", decision)
        connect(scenario, recommendation, "calculates", decision)
        connect(recommendation, decision["id"], "tracked by", decision)
    for outcome in view.get("outcomes", ()):
        decision = decisions.get(outcome["proposal_id"])
        if decision:
            origin = datetime.fromisoformat(view["case"]["origin_utc"].replace("Z", "+00:00"))
            known = (origin + timedelta(hours=outcome["available_hour"])).isoformat().replace("+00:00", "Z")
            connect(outcome["proposal_id"], outcome["id"], "evaluated by", decision,
                    available_at=known, recorded_at=outcome["recorded_at"])
    return {"objects": objects, "relationships": edges}


def traverse(graph, root, direction="downstream"):
    """Follow visible directed edges, retaining each entity once."""
    nodes = {row["id"]: row for row in graph["objects"]}
    if root not in nodes or direction not in ("upstream", "downstream"):
        raise ValueError("Choose a visible entity and direction.")
    start, end = ("origin_id", "target_id") if direction == "downstream" else ("target_id", "origin_id")
    adjacency = defaultdict(list)
    for edge in graph["relationships"]:
        adjacency[edge[start]].append(edge)
    seen = {root}
    waiting = deque([root])
    relationships = []
    while waiting:
        for edge in adjacency[waiting.popleft()]:
            relationships.append(edge)
            if edge[end] not in seen:
                seen.add(edge[end])
                waiting.append(edge[end])
    degrees = dict.fromkeys(seen, 0)
    for edge in relationships:
        degrees[edge[end]] += 1
    ready = deque(key for key, degree in degrees.items() if degree == 0)
    removed = 0
    while ready:
        removed += 1
        for edge in adjacency[ready.popleft()]:
            degrees[edge[end]] -= 1
            if degrees[edge[end]] == 0:
                ready.append(edge[end])
    return {"objects": [nodes[key] for key in sorted(seen)], "relationships": relationships,
            "orders": [key for key in sorted(seen) if nodes[key]["kind"] == "customer order"],
            "has_cycle": removed != len(seen)}
