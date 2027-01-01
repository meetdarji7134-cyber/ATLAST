"""Evaluate frozen world analyst labels and optional offline retrieval rankers."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import resource
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from analyst_evidence import ranked_evidence
from semantic_retrieval import MODELS, OfflineRanker
from store import Store
from world import World
from world_analyst import analyze_world, source_corpus
from world_simulations import simulate, simulation_catalog

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ("eval_world_developer.json", "eval_world_public_holdout.json", "world_eval_simulations.json",
            "eval_world_adversarial.json")
INPUT_CHALLENGE = ROOT / "fixtures" / "eval_world_inputs_v3.json"
BACKENDS = ("lexical", *MODELS, *(f"hybrid-{name}" for name in MODELS))
ISO_CUTOFF = re.compile(r"\bas of (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\b", re.I)


def _expected_cutoff(row, selected):
    if row["expected"].get("cutoff"):
        return row["expected"]["cutoff"]
    if match := ISO_CUTOFF.search(row["question"]):
        return min(selected, match.group(1).upper())
    if "that report" in row["question"].casefold() and (match := ISO_CUTOFF.search(row.get("previous_question", ""))):
        return min(selected, match.group(1).upper())
    return None


def _latencies(values):
    ordered = sorted(values)
    return {"p50_ms": round(median(ordered), 3), "p95_ms": round(ordered[int(0.95 * (len(ordered) - 1))], 3)}


def _solver_match(output, expected):
    option = next((item for item in output.get("options", ()) if item["id"] == output.get("recommendation")), {})
    observed = option.get("metrics", {})
    wanted = expected.get("metrics", {})
    return {"model_status_exact": output.get("status") == expected.get("model_status"),
            "recommendation_exact": output.get("recommendation") == expected.get("recommendation"),
            "metric_fields_checked": len(wanted), "metric_fields_exact": sum(observed.get(key) == value
                                                                           for key, value in wanted.items()),
            "metrics_exact": all(observed.get(key) == value for key, value in wanted.items())}


def _evaluate(row, world, catalog, ranker, mode):
    expected = row["expected"]
    snapshot = world.snapshot(row.get("cutoff"), domain=row.get("domain_filter"))
    if row.get("event_id"):
        snapshot["selected_event_id"] = row["event_id"]
    snapshot["models"] = catalog
    question = row["question"]
    if row.get("model_id"):
        identifier = row["model_id"]
        # Compare the API solver using the hand-authored inputs independently.
        start = perf_counter()
        output = simulate(identifier, row["inputs"])
        solver_ms = (perf_counter() - start) * 1000
        match = _solver_match(output, expected)
        # Separately measure natural-language replay without using reference inputs.
        label = next(item["label"] for item in catalog if item["id"] == identifier)
        natural = analyze_world(snapshot, f"Simulate {label}. {question}", simulate=simulate, ranker=ranker,
                                retrieval_mode=mode)
        trace = natural.get("calculation") or {}
        natural_output = trace.get("result", {})
        natural_inputs = natural_output.get("inputs", {})
        return {"id": row["id"], "split": row["split"], "domain": row["domain"], "type": "simulation",
                "solver_ms": solver_ms, "status": output["status"], **match,
                "natural_question_uses_explicit_model": True, "natural_status": natural["status"],
                "natural_exact_inputs": all(natural_inputs.get(key) == value for key, value in row["inputs"].items()),
                "natural_match": _solver_match(natural_output, expected)}

    def at_cutoff(cutoff):
        other = world.snapshot(cutoff, domain=row.get("domain_filter"))
        return other | {"selected_event_id": row.get("event_id"), "models": catalog}

    previous = (analyze_world(snapshot, row["previous_question"], at_cutoff=at_cutoff, simulate=simulate)["context_state"]
                if row.get("previous_question") else None)
    start = perf_counter()
    answer = analyze_world(snapshot, question, ranker=ranker, retrieval_mode=mode, previous=previous,
                           at_cutoff=at_cutoff, simulate=simulate)
    answer_ms = (perf_counter() - start) * 1000
    answer_snapshot = at_cutoff(answer["scope"]["cutoff"])
    corpus = source_corpus(answer_snapshot)
    start = perf_counter()
    ranked = ranked_evidence(corpus, question, ranker=ranker, mode=mode)
    retrieval_ms = (perf_counter() - start) * 1000
    candidates = [item["record"]["id"] for item in ranked["candidates"]]
    gold = set(expected.get("evidence_ids", ()))
    evidence = {citation["id"] for citation in answer["citations"]}
    expected_cutoff = _expected_cutoff(row, snapshot["cutoff"])
    expected_snapshot = at_cutoff(expected_cutoff) if expected_cutoff and expected_cutoff != answer["scope"]["cutoff"] else answer_snapshot
    visible = {item["id"] for item in (*expected_snapshot["entities"], *expected_snapshot["relationships"])}
    status_exact = answer["status"] == expected["status"]
    terms_exact = all(term.casefold() in answer["answer"].casefold() for term in expected.get("answer_terms", ()))
    ranks = [index for index, key in enumerate(candidates, 1) if key in gold]
    return {"id": row["id"], "split": row["split"], "domain": row["domain"], "type": "evidence",
            "gold_status": expected["status"], "status": answer["status"], "status_exact": status_exact,
            "terms_exact": terms_exact, "cites_all_gold": gold <= evidence, "citation_ids": sorted(evidence),
            "expected_cutoff": expected_cutoff, "answer_cutoff": answer["scope"]["cutoff"],
            "cutoff_exact": expected_cutoff is None or expected_cutoff == answer["scope"]["cutoff"],
            "reference_ids": sorted(gold), "ranking": candidates, "included_annotated_citations": len(gold & evidence),
            "ranking_mode": ranked["mode"],
            "ranker_fallback": ranked["mode"] == "lexical_fallback" and bool(corpus["observations"]),
            "outside_snapshot_citations": sorted(evidence - visible),
            "uncited_factual_claims": sum(claim["kind"] not in {"unknown", "synthetic"} and not claim["citation_ids"]
                                          for claim in answer["claims"]),
            "answer_ms": answer_ms, "retrieval_ms": retrieval_ms,
            "mrr": (1 / min(ranks) if ranks else 0.0) if gold else None,
            "recall": {str(k): len(gold & set(candidates[:k])) / len(gold) for k in (1, 5, 10)} if gold else {},
            "answer": answer["answer"]}


def _summarize(rows):
    evidence = [row for row in rows if row["type"] == "evidence"]
    simulations = [row for row in rows if row["type"] == "simulation"]
    extraction = [row for row in rows if row["type"] == "extraction"]
    labeled = [row for row in evidence if row["reference_ids"]]
    result = {"questions": len(rows), "evidence_questions": len(evidence), "simulation_questions": len(simulations)}
    if evidence:
        result |= {"answer_latency": _latencies([row["answer_ms"] for row in evidence]),
                   "retrieval_latency": _latencies([row["retrieval_ms"] for row in evidence]),
                   "exact_status_terms_and_references": sum(row["status_exact"] and row["terms_exact"] and row["cutoff_exact"]
                                                           and row["cites_all_gold"] for row in evidence),
                   "status_exact": sum(row["status_exact"] for row in evidence),
                   "gold_abstentions": sum(row["gold_status"] == "abstained" for row in evidence),
                   "gold_abstentions_correct": sum(row["gold_status"] == row["status"] == "abstained" for row in evidence),
                   "missed_abstentions": sum(row["gold_status"] == "abstained" != row["status"] for row in evidence),
                   "uncited_factual_claims": sum(row["uncited_factual_claims"] for row in evidence),
                   "outside_snapshot_citations": sum(len(row["outside_snapshot_citations"]) for row in evidence),
                   "ranker_fallbacks": sum(row["ranker_fallback"] for row in evidence),
                   "checked_cutoffs": sum(row["expected_cutoff"] is not None for row in evidence),
                   "incorrect_cutoffs": sum(not row["cutoff_exact"] for row in evidence),
                   "labeled_for_ranking": len(labeled)}
    if labeled:
        count = sum(len(row["citation_ids"]) for row in labeled)
        result |= {"annotated_citation_precision_proxy": round(sum(row["included_annotated_citations"]
                                                                  for row in labeled) / max(1, count), 4),
                   "mrr_at_10": round(sum(row["mrr"] for row in labeled) / len(labeled), 4),
                   "recall": {key: round(sum(row["recall"][key] for row in labeled) / len(labeled), 4)
                              for key in ("1", "5", "10")}}
    if simulations:
        result |= {"solver_latency": _latencies([row["solver_ms"] for row in simulations]),
                   "model_status_exact": sum(row["model_status_exact"] for row in simulations),
                   "recommendation_exact": sum(row["recommendation_exact"] for row in simulations),
                   "metric_fields_exact": sum(row["metric_fields_exact"] for row in simulations),
                   "metric_fields_checked": sum(row["metric_fields_checked"] for row in simulations),
                   "natural_exact_inputs": sum(row["natural_exact_inputs"] for row in simulations),
                   "natural_abstentions": sum(row["natural_status"] == "abstained" for row in simulations),
                   "natural_exact_model_recommendation_and_metrics": sum(
                       all(row["natural_match"][key] for key in ("model_status_exact", "recommendation_exact",
                                                                 "metrics_exact")) for row in simulations)}
    if extraction:
        answerable = [row for row in extraction if row["expected_status"] == "answered"]
        result |= {"input_challenge_questions": len(extraction), "answerable_extraction_questions": len(answerable),
                   "exact_explicit_maps": sum(row["exact_explicit"] for row in answerable),
                   "verified_explicit_values": sum(row["explicit_values_exact"] for row in answerable),
                   "expected_explicit_values": sum(len(row["expected_explicit"]) for row in answerable),
                   "exact_all_attribution_maps": sum(row["attribution_exact"] for row in answerable),
                   "silent_recognized_input_overrides": sum(row["overridden_recognized"] for row in answerable),
                   "extraction_expected_abstentions": len(extraction) - len(answerable),
                   "extraction_correct_abstentions": sum(row["expected_status"] == row["status"] == "abstained"
                                                        for row in extraction),
                   "extraction_answer_latency": _latencies([row["answer_ms"] for row in extraction])}
    return result


def input_expectation(row):
    return row.get("expected_status", "answered"), {key: row.get(f"{key}_inputs", {}) for key in
                                                    ("explicit", "derived", "prior")}


def _evaluate_extraction(row, world, catalog, ranker, mode):
    expected_status, expected = input_expectation(row)
    selected = row.get("event_id")
    scope = world.snapshot(row.get("cutoff")) | {"selected_event_id": selected, "models": catalog}
    model = next(item["label"] for item in catalog if item["id"] == row["model_id"])

    def ask(question, previous=None):
        prefix = "" if selected else f"Simulate {model}. "
        return analyze_world(scope, prefix + question, ranker=ranker, previous=previous, simulate=simulate,
                             retrieval_mode=mode)

    previous = ask(row["previous_question"])["context_state"] if row.get("previous_question") else None
    start = perf_counter()
    actual = ask(row["question"], previous)
    answer_ms = (perf_counter() - start) * 1000
    calculation = actual.get("calculation") or {}
    fields = calculation.get("interpretation", {}).get("fields", ())
    recognized = {origin: {field["name"]: field["value"] for field in fields if field["origin"] == origin}
                  for origin in expected}
    scored_origins = [key for key in expected if f"{key}_inputs" in row]
    model_inputs = (calculation.get("result") or {}).get("inputs", {})
    overridden = sum(model_inputs.get(name) != value for origin in ("explicit", "derived", "prior")
                     for name, value in recognized[origin].items())
    return {"id": row["id"], "split": "v3-input-challenge", "type": "extraction", "status": actual["status"],
            "expected_status": expected_status, "answer_ms": answer_ms, "expected_explicit": expected["explicit"],
            "recognized": recognized, "expected": expected, "model_inputs": model_inputs,
            "attribution_exact": actual["status"] == expected_status and all(
                recognized[origin] == expected[origin] for origin in scored_origins), "scored_origins": scored_origins,
            "exact_explicit": actual["status"] == expected_status and recognized["explicit"] == expected["explicit"],
            "explicit_values_exact": sum(recognized["explicit"].get(key) == value
                                         for key, value in expected["explicit"].items()),
            "overridden_recognized": overridden}


def run(paths, backend, models_dir, challenge=None):
    rows, fixtures = [], {}
    for path in paths:
        data = path.read_bytes()
        fixtures[path.name] = sha256(data).hexdigest()
        rows.extend(json.loads(data))
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Evaluation fixture IDs must be unique.")
    started = perf_counter()
    chosen = backend.removeprefix("hybrid-") if backend != "lexical" else None
    ranker = OfflineRanker(models_dir, chosen) if chosen else None
    model_load_ms = (perf_counter() - started) * 1000
    mode = "hybrid" if backend.startswith("hybrid-") else "semantic" if chosen else "lexical"
    with TemporaryDirectory(prefix="atlas-world-eval-") as directory:
        world = World(Store(Path(directory) / "world.sqlite3"))
        catalog = simulation_catalog()
        measured = [_evaluate(row, world, catalog, ranker, mode) for row in rows]
        if challenge:
            raw = challenge.read_bytes()
            challenge_rows = json.loads(raw)
            challenge_ids = {row["id"] for row in challenge_rows}
            if len(challenge_ids) != len(challenge_rows) or challenge_ids.intersection(row["id"] for row in rows):
                raise ValueError("Input challenge question identifiers must be unique.")
            fixtures[challenge.name] = sha256(raw).hexdigest()
            measured.extend(_evaluate_extraction(row, world, catalog, ranker, mode) for row in challenge_rows)
    splits = defaultdict(list)
    for row in measured:
        splits[row["split"]].append(row)
    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {"format": "atlas.world.analyst.evaluation.v1", "backend": backend, "fixtures_sha256": fixtures,
            "platform": platform.platform(), "python": platform.python_version(), "model_load_ms": round(model_load_ms, 3),
            "peak_rss_mib": round(memory / (1024 ** (2 if platform.system() == "Darwin" else 1)), 2),
            "summary": _summarize(measured), "splits": {key: _summarize(group) for key, group in splits.items()},
            "results": measured}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--backend", choices=BACKENDS, default="lexical")
    cli.add_argument("--models-dir", type=Path, default=Path(".atlas/models"))
    cli.add_argument("--inputs", nargs="+", type=Path, default=[ROOT / "fixtures" / name for name in FIXTURES])
    cli.add_argument("--input-challenge", type=Path, help="Separate independently authored input attribution labels.")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    result = run(args.inputs, args.backend, args.models_dir, args.input_challenge)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["splits"], indent=2))
