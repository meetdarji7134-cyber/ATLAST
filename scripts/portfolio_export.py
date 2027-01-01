"""Generate a deterministic portfolio dataset from the bundled public exercises."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from analyst import analyze
from case_catalog import case_view, catalog
from case_workspace import public_answer
from finance import DEFAULT_MODEL_VERSION, simulate_versioned
from geo import geography_data
from location_intelligence import answer_location, briefing, catalog as location_catalog
from ontology import graph_at
from store import CASE_ID, DEFAULT_SITE, Store
from world import World, simulate_event, stamp
from world_analyst import analyze_world
from world_simulations import simulation_catalog

CONTRACT = "atlas.portfolio.v1"
ROOT = Path(__file__).resolve().parents[1]
CHECKPOINTS = (0, 24, 48, 384)
WORLD_CASE = "global-intelligence"
WORLD_CHECKPOINTS = ("2025-04-03T12:00:00Z", "2025-04-20T12:00:00Z")
FILES = ("capabilities", "cases", "evidence", "scenarios", "analyst-examples",
         "relationships", "historical-results", "evaluation-summary", "model-metadata")


def serialize(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def key(case, identifier):
    return f"{case}/{identifier}"


def public_evidence(case, row):
    return {
        "id": key(case, row["id"]), "record_id": row["id"], "case_id": case,
        "title": row.get("title", row.get("name")),
        "summary": row.get("summary", row.get("detail", row.get("description"))),
        "source_url": row.get("source_url", row.get("url")),
        "source": row.get("publisher", row.get("source_name", row.get("attributes", {}).get("source_publisher"))),
        "available_at": row["available_at"], "published_at": row.get("published_at"),
        "effective_at": row.get("effective_at", row.get("valid_from")),
        "version": row.get("document_version", row.get("version")),
        "content_digest": row["content_digest"], "classification": row.get("classification", row.get("kind")),
    }


def example(case, cutoff, question, result, visible, model, *, inputs=None):
    proposed = [item.get("id") for item in result.get("citations", [])]
    refs = [key(case, identifier) for identifier in dict.fromkeys(proposed) if key(case, identifier) in visible]
    return {
        "id": sha256(serialize([case, cutoff, question])).hexdigest()[:24],
        "case_id": case, "cutoff": cutoff, "question": question, "answer": result.get("answer", ""),
        "status": result["status"], "evidence_refs": refs,
        "calculation_trace": result.get("calculation"), "assumptions": result.get("assumptions") or inputs,
        "confidence": result.get("confidence", "unknown"), "classification": "synthetic-model"
        if result.get("calculation") else "scoped-evidence",
        "model_version": model, "limitations": result.get("unknowns", []),
    }


def _evaluation():
    report = ROOT / "evaluation" / "world-analyst-lexical-v3.json"
    if not report.is_file():
        return {"format": "atlas.evaluation.summary.v2", "available": False}
    value = json.loads(report.read_text())
    allowed = {"format", "backend", "fixtures_sha256"}
    clean = lambda report: {key: item for key, item in report.items() if not key.endswith("_latency")}
    return {"available": True, "summary": clean(value["summary"]),
            "splits": {name: clean(group) for name, group in value["splits"].items()}} | {
                field: value[field] for field in allowed if field in value}


def _world_payload(store):
    world = World(store)
    case = {"id": WORLD_CASE, "title": "Global intelligence replay",
            "classification": "public and labeled synthetic exercises",
            "checkpoints": [{"id": cutoff[:10], "cutoff": stamp(cutoff)} for cutoff in WORLD_CHECKPOINTS]}
    evidence, scenarios, answers, relations = {}, [], [], []
    for checkpoint in case["checkpoints"]:
        snapshot = world.snapshot(checkpoint["cutoff"])
        cutoff = snapshot["cutoff"]
        visible = {key(WORLD_CASE, row["id"]): public_evidence(WORLD_CASE, row)
                   for row in snapshot["entities"]}
        evidence.update(visible)
        for edge in snapshot["relationships"]:
            for proof in edge["evidence_ids"]:
                relations.append({"case_id": WORLD_CASE, "cutoff": cutoff, "id": edge["id"],
                                  "left": edge["origin_id"], "right": edge["target_id"],
                                  "relationship": edge["name"], "evidence_ref": key(WORLD_CASE, proof),
                                  "classification": edge["classification"]})
        for question in ("Which regions have overlapping natural hazards?",
                         "What significant public events occurred today?",
                         "Which known public infrastructure may be near the Myanmar earthquake?"):
            response = analyze_world(snapshot, question)
            answers.append(example(WORLD_CASE, cutoff, question, response, visible, None))
        for event in snapshot["events"]:
            for model in event["attributes"].get("scenario_models", []):
                scenario = simulate_event(event, model, {})
                scenarios.append({"case_id": WORLD_CASE, "cutoff": cutoff, "event_id": event["id"],
                                  "model_version": scenario["model_version"], "classification": "synthetic-model",
                                  "assumptions": scenario["inputs"], "outputs": scenario})
    return case, evidence, scenarios, answers, relations


def _location_payload():
    cutoff = stamp(WORLD_CHECKPOINTS[-1])
    for country in location_catalog()["countries"]:
        for place in [country, *country["cities"]]:
            identity = f"location-{place['id']}"
            view = briefing(place["id"], cutoff)
            observations = {key(identity, row["id"]): public_evidence(identity, row)
                            for section in view["sections"] for row in section["records"]}
            case = {"id": identity, "title": f"{place['name']} location briefing", "classification": "public replay",
                    "checkpoints": [{"id": cutoff[:10], "cutoff": cutoff}]}
            answers = [example(identity, cutoff, question, answer_location(view, question), observations, None)
                       for question in view["analyst_questions"]]
            summary = {"case_id": identity, "cutoff": cutoff, "evidence_refs": sorted(observations),
                       "data": {"place": place["name"], "scope": place["scope"], "coverage": {
                           section["id"]: section["status"] for section in view["sections"]}}}
            yield case, observations, answers, summary


def dataset():
    """Never open a caller-selected database or installed case directory."""
    cases, evidence, scenarios, answers, relations, history = [], {}, [], [], [], []
    with tempfile.TemporaryDirectory(prefix="atlas-portfolio-") as temporary:
        store = Store(Path(temporary) / "seed.sqlite3")
        case, world_evidence, world_scenarios, world_answers, world_relations = _world_payload(store)
        cases.append(case)
        evidence.update(world_evidence)
        scenarios.extend(world_scenarios)
        answers.extend(world_answers)
        relations.extend(world_relations)
        cases.append({"id": CASE_ID, "title": "Taiwan semiconductor enterprise exercise",
                      "classification": "synthetic enterprise with public evidence",
                      "checkpoints": [{"id": str(hour), "cutoff": store.view(CASE_ID, hour)["as_of"]}
                                      for hour in CHECKPOINTS]})
        for hour in CHECKPOINTS:
            view = store.view(CASE_ID, hour, DEFAULT_SITE)
            view["ontology"] = graph_at(view)
            observations = {key(CASE_ID, row["id"]): public_evidence(CASE_ID, row) for row in view["observations"]}
            evidence.update(observations)
            for edge in view["ontology"]["relationships"]:
                proof = key(CASE_ID, edge["evidence_id"]) if edge.get("evidence_id") else None
                if proof in observations:
                    relations.append({
                        "case_id": CASE_ID, "cutoff": view["as_of"], "id": edge["id"],
                        "left": edge["origin_id"], "right": edge["target_id"], "relationship": edge["kind"],
                        "evidence_ref": proof, "classification": "synthetic" if edge["synthetic"] else "reported",
                    })
            for days, capacity in ((14, 800), (6, 800), (14, 400)):
                inputs = {"days": days, "stock": 600, "capacity": capacity}
                plan = simulate_versioned(**inputs)
                scenarios.append({
                    "case_id": CASE_ID, "cutoff": view["as_of"], "model_version": DEFAULT_MODEL_VERSION,
                    "classification": "synthetic-model", "assumptions": inputs, "outputs": plan,
                    "approval_eligible": view["approval"]["allowed"],
                })
            for question in ("Which facilities are exposed to the earthquake?",
                             "What tool recovery did TSMC report?",
                             "What verified operational downtime did Fab A experience?",
                             "What if backup capacity falls by half?"):
                plan = simulate_versioned()
                inputs = {name: plan[name] for name in ("days", "stock", "capacity")}
                result = analyze(view, question, plan=plan, inputs=inputs,
                                 compute=lambda values: simulate_versioned(**values),
                                 geography=geography_data(view, plan), model_version=DEFAULT_MODEL_VERSION)
                answers.append(example(CASE_ID, view["as_of"], question, result, observations,
                                       DEFAULT_MODEL_VERSION, inputs=inputs))
    for case, observations, examples, summary in _location_payload():
        cases.append(case)
        evidence.update(observations)
        answers.extend(examples)
        history.append(summary)
    for descriptor in catalog():
        identity = descriptor["id"]
        cases.append({"id": identity, "title": descriptor["title"],
                      "classification": descriptor["data_class"], "checkpoints": descriptor["checkpoints"]})
        for checkpoint in descriptor["checkpoints"]:
            view = case_view(identity, checkpoint["id"])
            observations = {key(identity, row["id"]): public_evidence(identity, row) for row in view["evidence"]}
            evidence.update(observations)
            for edge in view["relationships"]:
                proof = key(identity, edge["evidence_id"])
                if proof in observations:
                    relations.append({"case_id": identity, "cutoff": view["cutoff"], "id": edge["id"],
                                      "left": edge["source"], "right": edge["target"], "relationship": edge["kind"],
                                      "evidence_ref": proof, "classification": edge["confidence"]})
            history.append({"case_id": identity, "cutoff": view["cutoff"], "data": view["outcome"],
                            "evidence_refs": sorted(observations)})
            if view["scenario"]:
                scenario = view["scenario"]
                scenarios.append({"case_id": identity, "cutoff": view["cutoff"],
                                  "model_version": scenario["model_version"], "classification": "synthetic-model",
                                  "assumptions": scenario["assumptions"], "outputs": scenario})
                question = ("What is the lowest cost modeled routing intervention?" if "wait_days" in
                            scenario["assumptions"] else "What is the modeled inventory recommendation?")
                response = public_answer(view, question)
                answers.append(example(identity, view["cutoff"], question, response, observations,
                                       scenario["model_version"]))
    return {
        "capabilities": {"workflow": ["global event globe and feed", "temporal entity and relationship registry",
                                     "scoped location and transport briefings", "evidence-grounded analyst",
                                     "multidomain scenario lab",
                                     "simulated proposal, review and outcome", "source health"],
                         "primary_case": WORLD_CASE, "analyst_mode": "deterministic tools and cited retrieval",
                         "operation": "offline-ready local demonstration"},
        "cases": cases, "evidence": list(evidence.values()), "scenarios": scenarios,
        "analyst-examples": answers, "relationships": relations, "historical-results": history,
        "evaluation-summary": _evaluation(),
        "model-metadata": {"versions": [DEFAULT_MODEL_VERSION, "routing-v1"], "models": simulation_catalog(),
                           "currency": "USD for synthetic scenarios, original reporting units for disclosures",
                           "weights_included": False, "calculation_method": "validated deterministic solvers"},
    }


def validate(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["contract"] != CONTRACT or set(manifest["files"]) != {f"{name}.json" for name in FILES}:
        raise ValueError("Unknown portfolio contract or missing files.")
    values = {}
    for filename, metadata in manifest["files"].items():
        raw = (directory / filename).read_bytes()
        if metadata != {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}:
            raise ValueError(f"Portfolio file integrity failed: {filename}")
        values[filename[:-5]] = json.loads(raw)
    case_ids = {item["id"] for item in values["cases"]}
    evidence = {item["id"]: item for item in values["evidence"]}
    if len(evidence) != len(values["evidence"]):
        raise ValueError("Duplicate portfolio evidence identity.")
    for dataset_name in ("analyst-examples", "historical-results", "relationships"):
        for row in values[dataset_name]:
            refs = [row["evidence_ref"]] if "evidence_ref" in row else row["evidence_refs"]
            cutoff = datetime.fromisoformat(row["cutoff"].replace("Z", "+00:00")).astimezone(timezone.utc)
            if row["case_id"] not in case_ids or any(
                ref not in evidence or evidence[ref]["case_id"] != row["case_id"] or
                datetime.fromisoformat(evidence[ref]["available_at"].replace("Z", "+00:00")) > cutoff
                for ref in refs
            ):
                raise ValueError("Portfolio data has a cross-case or future evidence reference.")
    return manifest


def export(destination):
    destination = destination.resolve()
    if destination.is_relative_to(ROOT / "portfolio") or destination.exists():
        raise ValueError("Choose a new directory outside the protected portfolio source.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".atlas-portfolio-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "data"
        stage.mkdir()
        files = {}
        for name, content in dataset().items():
            filename = f"{name}.json"
            raw = serialize(content)
            (stage / filename).write_bytes(raw)
            files[filename] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
        (stage / "manifest.json").write_bytes(serialize({"contract": CONTRACT, "files": files,
                                                         "scope": "bundled scenarios and public source references only"}))
        manifest = validate(stage)
        stage.rename(destination)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    try:
        result = export(args.output) if args.output else validate(args.verify)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    print(f"Verified {result['contract']} ({len(result['files'])} payloads).")


if __name__ == "__main__":
    main()
