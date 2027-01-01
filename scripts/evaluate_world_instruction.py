"""Isolated MLX structured extraction experiment. Never used by the app server."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import re
import resource
from statistics import median
from time import perf_counter

from scripts.evaluate_world_analyst import INPUT_CHALLENGE, ROOT, _solver_match, input_expectation
from world_simulations import simulate, simulation_catalog

MODEL = "mlx-community/Qwen3-0.6B-4bit"
REVISION = "73e3e38d981303bc594367cd910ea6eb48349da8"
WEIGHT_SHA256 = "392e8d466d56100ada00eb82031fb854297fc9e389b7d303eba3af114e87bce2"
INSTRUCTIONS = (
    "You extract input assumptions for a deterministic scenario preview. Output one JSON object, no markdown, "
    'with exactly keys "status" and "inputs". Use status "answered" for exact inputs, or "abstained" with '
    'an empty inputs object when any supplied value is ambiguous, inconsistent, out of range or has unknown units. '
    "Use the exact input field ID names. Include only values supplied in the current request or changes computed "
    "from an explicit baseline. Do not include default values. Zero and spelled numbers are valid. "
    "Follow the indicated units, require integer results, and never add quantities from outside the request. "
    "Numbers next to a percent sign are percentages, not absolute changes. A budget limits allowed spending."
)


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Repeated JSON key")
        result[key] = value
    return result


def validate(response, fields):
    """Constrain shape and numerical ranges before an experimental calculator preview."""
    try:
        decoded = json.loads(response, object_pairs_hook=unique_object)
        if (not isinstance(decoded, dict) or set(decoded) != {"status", "inputs"} or
                decoded["status"] not in ("answered", "abstained") or not isinstance(decoded["inputs"], dict)):
            raise ValueError("Unexpected response shape")
        inputs = decoded["inputs"]
        if decoded["status"] == "abstained" and inputs:
            raise ValueError("An abstention must contain no inputs")
        if any(name not in fields or type(value) is not int or not fields[name]["min"] <= value <= fields[name]["max"]
               for name, value in inputs.items()):
            raise ValueError("Value outside of the input schema")
        return decoded["status"], inputs
    except (ValueError, TypeError, KeyError, RecursionError):
        return "invalid", {}


def response_json(response):
    """Permit a single complete JSON code fence, without scraping prose."""
    match = re.fullmatch(r"\s*```(?:json)?\s*\n([^`]+?)\n```\s*", response, re.I)
    return match[1] if match else response


def payload(fields, row):
    supplied = {name: {key: field[key] for key in ("label", "unit", "default", "min", "max")}
                for name, field in fields.items()}
    return json.dumps({"fields_and_baselines": supplied, "request": row["question"],
                       "previous_request": row.get("previous_question")}, ensure_ascii=False)


def report_generation(stream_generate, model, tokenizer, sampler, row, fields):
    prompt = tokenizer.apply_chat_template(
        [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": payload(fields, row)}],
        add_generation_prompt=True, enable_thinking=False, tokenize=True)
    start = perf_counter()
    response, first, last = [], None, None
    for last in stream_generate(model, tokenizer, prompt, max_tokens=150, sampler=sampler):
        response.append(last.text)
        if first is None and last.text:
            first = (perf_counter() - start) * 1000
    millisecond = (perf_counter() - start) * 1000
    raw = "".join(response)
    strict_status, _ = validate(raw, fields)
    status, inputs = validate(response_json(raw), fields)
    return {"id": row["id"], "strict_json_valid": strict_status != "invalid", "schema_valid": status != "invalid",
            "status": status, "inputs": inputs,
            "first_text_ms": first, "total_ms": millisecond, "token_count": last.generation_tokens if last else 0,
            "tokens_per_second": last.generation_tps if last else 0, "response": raw}


def run(model_directory, independent):
    from mlx_lm import load, stream_generate
    from mlx_lm.sample_utils import make_sampler
    import mlx.core as mx

    model_file = model_directory / "model.safetensors"
    with model_file.open("rb") as weight:
        if file_digest(weight, "sha256").hexdigest() != WEIGHT_SHA256:
            raise ValueError("Model weight digest does not match the recorded revision")
    start = perf_counter()
    model, tokenizer = load(str(model_directory), tokenizer_config={"trust_remote_code": False})
    load_ms = (perf_counter() - start) * 1000
    sampler = make_sampler(temp=0.0)
    registry = {model["id"]: {field["name"]: field for field in model["inputs"]}
                for model in simulation_catalog()}
    frozen_path = ROOT / "fixtures" / "world_eval_simulations.json"
    frozen_raw = frozen_path.read_bytes()
    files = {frozen_path.name: sha256(frozen_raw).hexdigest()}
    rows = json.loads(frozen_raw)
    if independent:
        raw = independent.read_bytes()
        files[independent.name] = sha256(raw).hexdigest()
        rows.extend(row | {"independent": True} for row in json.loads(raw) if not row.get("event_id"))

    records = []
    for row in rows:
        fields = registry[row["model_id"]]
        outcome = report_generation(stream_generate, model, tokenizer, sampler, row, fields)
        if row.get("independent"):
            expected_status, expected = input_expectation(row)
            target = expected["explicit"] | expected["derived"]
            outcome["independent"] = True
            outcome["expected_status"] = expected_status
            outcome["exact_new_input_map"] = outcome["status"] == expected_status and outcome["inputs"] == target
        else:
            predicted = simulate(row["model_id"], outcome["inputs"]) if outcome["status"] == "answered" else {}
            matched = _solver_match(predicted, row["expected"])
            outcome["scenario_match"] = all(matched[key] for key in
                                            ("model_status_exact", "recommendation_exact", "metrics_exact"))
            outcome["exact_input_map"] = (outcome["status"] == "answered" and
                                          predicted["inputs"] == row["inputs"])
        records.append(outcome)
    frozen = [row for row in records if "scenario_match" in row]
    heldout = [row for row in records if row.get("independent")]
    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    sample_times = sorted(row["total_ms"] for row in records)
    return {
        "model": MODEL, "revision": REVISION, "weight_bytes": model_file.stat().st_size, "weight_sha256": WEIGHT_SHA256,
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "mlx": version("mlx"), "mlx_lm": version("mlx-lm")},
        "fixture_sha256": files, "tokens_limit": 150, "load_ms": round(load_ms, 2), "temperature": 0,
        "median_first_text_ms": round(median(row["first_text_ms"] for row in records if row["first_text_ms"] is not None), 2),
        "median_total_ms": round(median(sample_times), 2),
        "p95_total_ms": round(sample_times[int(0.95 * (len(sample_times) - 1))], 2),
        "median_tokens_per_second": round(median(row["tokens_per_second"] for row in records), 2),
        "process_peak_rss_mib": round(memory / (1024 ** (2 if platform.system() == "Darwin" else 1)), 2),
        "mlx_peak_allocated_mib": round(mx.get_peak_memory() / 1024 ** 2, 2),
        "strict_json_valid": sum(row["strict_json_valid"] for row in records),
        "schema_valid": sum(row["schema_valid"] for row in records), "questions": len(records),
        "frozen_scenario_questions": len(frozen),
        "frozen_exact_outcomes": sum(row["scenario_match"] for row in frozen),
        "frozen_exact_inputs": sum(row["exact_input_map"] for row in frozen),
        "independent_questions": len(heldout), "independent_exact_new_inputs": sum(
            row["exact_new_input_map"] for row in heldout),
        "results": records,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--input-challenge", type=Path, help=f"Optional independent labels such as {INPUT_CHALLENGE.name}")
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    result = run(arguments.model_dir, arguments.input_challenge)
    arguments.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "results"}, indent=2))
