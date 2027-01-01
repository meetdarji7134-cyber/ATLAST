"""Versioned, cutoff-aware public case packages and a distinct routing exercise."""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import historical
from finance import INPUT_LIMITS, simulate_versioned
from sources import record_digest

FORMAT = "atlas.case-package.v1"
VIEW_FORMAT = "atlas.case-inspection.v1"
TEMPLATES = Path(__file__).resolve().parents[1].joinpath("fixtures") / "public_cases"
DEFAULT_DIRECTORY = Path(".atlas/case-data/cases")
MAX_CASE_BYTES = 128 * 1024
MAX_ITEMS = 64
SLUG = re.compile(r"[a-z][a-z0-9-]{1,63}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
UTC = timezone.utc
ENTITY_KINDS = {
    "event", "company", "facility", "supplier", "product", "component", "customer",
    "inventory", "order", "transportation", "disclosure", "evidence", "scenario", "decision", "outcome",
}
EVIDENCE_KINDS = {"observed", "company-reported", "authority-reported", "synthetic", "unverified"}
ROUTE_INPUTS = {
    "wait_days": (0, 365),
    "reroute_days": (0, 365),
    "grace_days": (0, 365),
    "wait_cents_per_day": (0, 100_000_000),
    "late_cents_per_day": (0, 100_000_000),
    "reroute_cents": (0, 10_000_000_000),
    "budget_cents": (0, 100_000_000_000),
}
INVENTORY_INPUTS = {key: (0, upper) for key, upper in INPUT_LIMITS.items()}
MODEL_FIELDS = {"routing-v1": ROUTE_INPUTS, "inventory-v1": INVENTORY_INPUTS, "observation-only": {}}


def _keys(mapping, required, optional=()):
    if not isinstance(mapping, dict) or not set(required) <= set(mapping) or set(mapping) - set(required) - set(optional):
        raise ValueError("Case package fields do not match the supported schema.")


def _text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 and char not in "\n\t" for char in value)):
        raise ValueError("Case text is missing or out of bounds.")
    return value.strip()


def _slug(value):
    if not isinstance(value, str) or not SLUG.fullmatch(value):
        raise ValueError("A stable case identifier must use lower-case ASCII letters, digits or hyphens.")
    return value


def _instant(value):
    if not isinstance(value, str) or "T" not in value or len(value) > 40:
        raise ValueError("Case timestamps must include a UTC offset and a clock time.")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or not 1900 <= result.year <= 2100:
        raise ValueError("Case timestamps must be timezone-aware and between 1900 and 2100.")
    try:
        return result.astimezone(UTC)
    except OverflowError as error:
        raise ValueError("Case timestamp falls outside the supported interval.") from error


def _utc(instant):
    return instant.isoformat().replace("+00:00", "Z")


def _date(value):
    if not isinstance(value, str) or not DATE.fullmatch(value):
        raise ValueError("A document date must use YYYY-MM-DD.")
    result = date.fromisoformat(value)
    if not 1900 <= result.year <= 2100:
        raise ValueError("Document date is outside the supported interval.")
    return result


def _url(value):
    location = urlsplit(_text(value, 650))
    try:
        port = location.port
    except ValueError as error:
        raise ValueError("Source reference contains an invalid port.") from error
    if (location.scheme != "https" or not location.hostname or location.username is not None
            or location.password is not None or port not in (None, 443)
            or not re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}", location.hostname)
            or any(char in value for char in (" ", "\\", "\n", "\r", "\t"))):
        raise ValueError("Source references must be HTTPS URLs without embedded credentials.")
    return value


def _items(value, *, minimum=0):
    if not isinstance(value, list) or not minimum <= len(value) <= MAX_ITEMS:
        raise ValueError(f"Case lists must contain {minimum} to {MAX_ITEMS} entries.")
    return value


def _model_inputs(kind, fields, *, partial=False):
    if not isinstance(kind, str) or kind not in MODEL_FIELDS or not isinstance(fields, dict):
        raise ValueError("Unsupported decision model or inputs.")
    limits = MODEL_FIELDS[kind]
    if set(fields) - set(limits) or (not partial and set(fields) != set(limits)):
        raise ValueError("Unexpected or missing scenario inputs.")
    for key, value in fields.items():
        low, high = limits[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer from {low} to {high}.")
    return dict(fields)


def _evidence(row):
    _keys(row, ("id", "title", "summary", "kind", "publisher", "source_url", "available_at",
                "published_at", "publication_date"),
          ("effective_at", "document_version", "measurement", "content_digest"))
    key = _slug(row["id"])
    source = _url(row["source_url"])
    publisher = _text(row["publisher"], 120)
    kind = row["kind"]
    if not isinstance(kind, str) or kind not in EVIDENCE_KINDS:
        raise ValueError("Unsupported evidence classification.")
    available = _instant(row["available_at"])
    pub = _instant(row["published_at"]) if row["published_at"] is not None else None
    pub_date = _date(row["publication_date"]) if row["publication_date"] is not None else None
    if pub is None and pub_date is None:
        raise ValueError("Each case record needs a dated source.")
    if pub is None:
        # UTC+12 after the stated date covers calendar day boundaries even in UTC-12.
        pub_gate = datetime.combine(pub_date + timedelta(days=1), time(12), tzinfo=UTC)
    else:
        pub_gate = pub
    if available < pub_gate:
        raise ValueError("Case evidence availability precedes its dated source.")
    effective = _instant(row["effective_at"]) if row.get("effective_at") is not None else None
    measurement = None
    if row.get("measurement") is not None:
        item = row["measurement"]
        _keys(item, ("label", "value", "unit", "role"))
        if item["role"] not in ("forecast", "reported-outcome", "observation"):
            raise ValueError("Unsupported measurement role.")
        if item["unit"] not in ("calendar-days", "transits-per-day", "percent-capacity", "JPY", "USD", "TWD"):
            raise ValueError("Unsupported measurement unit.")
        if type(item["value"]) is not int or not 0 <= item["value"] <= 10**15:
            raise ValueError("A case measurement requires a bounded nonnegative integer.")
        if item["role"] == "reported-outcome" and (effective is None or effective > available):
            raise ValueError("Outcome evidence requires an effective time no later than its availability.")
        measurement = {"label": _text(item["label"], 150), "unit": item["unit"], "value": item["value"],
                       "role": item["role"]}
    result = {"id": key, "title": _text(row["title"], 150), "summary": _text(row["summary"], 1000),
              "source_url": source, "publisher": publisher, "kind": kind,
              "published_at": _utc(pub) if pub is not None else None,
              "publication_date": pub_date.isoformat() if pub_date is not None else None,
              "effective_at": _utc(effective) if effective is not None else None, "available_at": _utc(available),
              "document_version": _text(row.get("document_version", key + "/1"), 120)}
    if measurement is not None:
        result["measurement"] = measurement
    content_digest = record_digest(result)
    if "content_digest" in row and row["content_digest"] != content_digest:
        raise ValueError("Case evidence digest does not match the normalized record.")
    return result | {"content_digest": content_digest}


def _entity(row):
    _keys(row, ("id", "name", "kind", "available_at"), ("coordinates", "aliases", "classification"))
    kind = row["kind"]
    classification = row.get("classification", "unverified")
    if kind not in ENTITY_KINDS or classification not in EVIDENCE_KINDS:
        raise ValueError("Unsupported case entity type or classification.")
    coords = row.get("coordinates")
    if coords is not None and (not isinstance(coords, list) or len(coords) != 2
            or not all(type(value) in (int, float) and -limit <= value <= limit
                       for value, limit in zip(coords, (180, 90)))):
        raise ValueError("Entity coordinates must be a valid longitude and latitude pair.")
    aliases = [_text(alias, 120) for alias in _items(row.get("aliases", []))]
    if len(set(aliases)) != len(aliases):
        raise ValueError("Entity aliases must be distinct.")
    return {"id": _slug(row["id"]), "name": _text(row["name"], 120), "kind": kind,
            "available_at": _utc(_instant(row["available_at"])), "coordinates": coords,
            "aliases": aliases, "classification": classification}


def _edge(row, entities, evidence):
    _keys(row, ("id", "source", "target", "kind", "evidence_id", "effective_at", "available_at",
                "confidence"), ("supersedes", "valid_until"))
    key, source, target, citation = map(_slug, (row["id"], row["source"], row["target"], row["evidence_id"]))
    if source == target or source not in entities or target not in entities or citation not in evidence:
        raise ValueError("Relationship references an invalid case entity or evidence record.")
    confidence = row["confidence"]
    if confidence not in ("documented", "candidate", "synthetic"):
        raise ValueError("Unsupported relationship confidence.")
    if confidence == "documented" and (
            evidence[citation]["kind"] in ("synthetic", "unverified")
            or any(entities[entity]["classification"] in ("synthetic", "unverified") for entity in (source, target))):
        raise ValueError("Documented relationships need public evidence and non-synthetic endpoints.")
    effective, available = _instant(row["effective_at"]), _instant(row["available_at"])
    antecedents = (_instant(entities[source]["available_at"]), _instant(entities[target]["available_at"]),
                   _instant(evidence[citation]["available_at"]))
    if available < max(antecedents):
        raise ValueError("Relationship availability precedes a cited record or entity.")
    until = _instant(row["valid_until"]) if row.get("valid_until") is not None else None
    if until is not None and until <= effective:
        raise ValueError("Relationship end needs to follow its effective time.")
    supersedes = _slug(row["supersedes"]) if row.get("supersedes") is not None else None
    return {"id": key, "source": source, "target": target, "kind": _text(row["kind"], 100),
            "evidence_id": citation, "effective_at": _utc(effective), "available_at": _utc(available),
            "confidence": confidence, "supersedes": supersedes,
            "valid_until": _utc(until) if until is not None else None}


def _unique(items, message):
    indexed = {item["id"]: item for item in items}
    if len(indexed) != len(items):
        raise ValueError(message)
    return indexed


def _validate(payload):
    _keys(payload, ("format", "case", "evidence", "entities", "relationships", "model", "limitations"))
    if payload["format"] != FORMAT:
        raise ValueError("Unsupported case package format.")
    meta = payload["case"]
    _keys(meta, ("id", "title", "event", "region", "incident_date", "checkpoints"))
    case_id = _slug(meta["id"])
    incident_date = _date(meta["incident_date"])
    checkpoints = []
    for raw in _items(meta["checkpoints"], minimum=1):
        _keys(raw, ("id", "label", "cutoff"))
        at = _instant(raw["cutoff"])
        if at.date() < incident_date - timedelta(days=1):
            raise ValueError("A case checkpoint cannot precede the incident.")
        checkpoints.append({"id": _slug(raw["id"]), "label": _text(raw["label"], 100), "cutoff": _utc(at)})
    _unique(checkpoints, "Duplicate case checkpoint ID.")
    if len({item["cutoff"] for item in checkpoints}) != len(checkpoints):
        raise ValueError("Duplicate case checkpoint time.")
    checkpoints.sort(key=lambda row: _instant(row["cutoff"]))
    evidence = _unique([_evidence(row) for row in _items(payload["evidence"], minimum=1)],
                       "Duplicate case evidence ID.")
    entities = _unique([_entity(row) for row in _items(payload["entities"])], "Duplicate case entity ID.")
    edges = _unique([_edge(row, entities, evidence) for row in _items(payload["relationships"])],
                    "Duplicate case relationship ID.")
    replaced = set()
    for edge in edges.values():
        prior_id = edge["supersedes"]
        if prior_id is None:
            continue
        prior = edges.get(prior_id)
        if (prior is None or prior_id in replaced or _instant(prior["available_at"]) >= _instant(edge["available_at"])
                or (edge["source"], edge["target"]) != (prior["source"], prior["target"])):
            raise ValueError("Relationship correction needs one earlier version with the same endpoints.")
        replaced.add(prior_id)
    model = payload["model"]
    _keys(model, ("kind", "available_at", "inputs"))
    kind = model["kind"]
    inputs = _model_inputs(kind, model["inputs"])
    decision_at = _instant(model["available_at"])
    if decision_at.date() < incident_date - timedelta(days=1):
        raise ValueError("A decision scenario cannot precede the incident.")
    return {"format": FORMAT, "case": {"id": case_id, "title": _text(meta["title"], 150),
             "event": _text(meta["event"], 150), "region": _text(meta["region"], 100),
             "incident_date": incident_date.isoformat(), "checkpoints": checkpoints},
             "evidence": list(evidence.values()), "entities": list(entities.values()),
             "relationships": list(edges.values()),
             "model": {"kind": kind, "available_at": _utc(decision_at), "inputs": inputs},
             "limitations": [_text(value, 350) for value in _items(payload["limitations"], minimum=1)]}


def _strict_object(items):
    value = dict(items)
    if len(value) != len(items):
        raise ValueError("Case JSON contains a duplicate object field.")
    return value


def _bad_number(value):
    raise ValueError(f"Unsupported non-finite case value: {value}.")


def parse_case(content: bytes) -> dict:
    """Validate an untrusted local case package without loading any referenced URL."""
    if not isinstance(content, bytes) or not 1 <= len(content) <= MAX_CASE_BYTES:
        raise ValueError("Case upload must be UTF-8 JSON no larger than 128 KiB.")
    try:
        payload = json.loads(content.decode("utf-8"), object_pairs_hook=_strict_object,
                             parse_constant=_bad_number)
        return _validate(payload)
    except (KeyError, TypeError, RecursionError, UnicodeError, OverflowError) as error:
        raise ValueError("Malformed case package.") from error


def _read_case(path):
    with path.open("rb") as stream:
        return parse_case(stream.read(MAX_CASE_BYTES + 1))


def _legacy(case_id):
    existing = next((case for case in historical.read_corpus()["cases"] if case["id"] == case_id), None)
    if existing is None:
        raise ValueError("Unknown case.")
    checkpoints = [
        {"id": item.key, "label": item.label, "cutoff": item.as_of}
        for item in historical.CHECKPOINTS if item.case_id == case_id
    ]
    decision = "inventory-v1" if case_id == "hualien-2024" else "observation-only"
    evidence = [{
        "id": row["id"], "title": row["title"], "summary": row["summary"],
        "kind": row["kind"].replace("_", "-"), "publisher": row["publisher"], "source_url": row["source_url"],
        "published_at": row["published_at"], "publication_date": row["document_date"],
        "available_at": row["replay_available_at"], "document_version": row["document_version"],
        "effective_at": row["effective_on"] + "T00:00:00Z" if row["effective_on"] else None,
        "content_digest": row["content_digest"],
    } for row in existing["records"] if row["replay_available_at"]]
    return {"format": FORMAT, "case": {"id": existing["id"], "title": existing["title"],
            "event": existing["incident"], "region": existing["region"],
            "incident_date": existing["incident_local_date"], "checkpoints": checkpoints},
            "evidence": evidence, "entities": [], "relationships": [],
            "model": {"kind": decision, "available_at": checkpoints[0]["cutoff"],
                      "inputs": {"days": 14, "stock": 600, "capacity": 800} if decision == "inventory-v1" else {}},
            "limitations": existing["limits"]}


def _built_in_ids():
    return {"hualien-2024", "naka-2011"} | {path.stem for path in TEMPLATES.glob("*.json")}


def _directory_path(directory, case_id):
    path = Path(directory) / (case_id + ".json")
    if path.is_symlink():
        raise ValueError("Case package cannot be a symbolic link.")
    return path


def load_case(case_id, *, directory=None):
    case_id = _slug(case_id)
    if case_id in ("hualien-2024", "naka-2011"):
        return _legacy(case_id)
    if case_id in _built_in_ids():
        path = _directory_path(TEMPLATES, case_id)
    elif directory is not None:
        path = _directory_path(directory, case_id)
    else:
        raise ValueError("Unknown case.")
    if not path.is_file():
        raise ValueError("Unknown case.")
    package = _read_case(path)
    if package["case"]["id"] != case_id:
        raise ValueError("Case filename and stable identifier disagree.")
    return package


def _checkpoint_labels(checkpoints, at):
    # Later dates remain selectable. Their descriptive labels are evidence too.
    return [row if _instant(row["cutoff"]) <= at else
            row | {"label": f'Replay {row["cutoff"][:10]}'}
            for row in checkpoints]


def catalog(*, directory=None):
    """List installed case identities without disclosing later case observations."""
    builtin = _built_in_ids()
    user_ids = ({path.stem for path in Path(directory).glob("*.json") if SLUG.fullmatch(path.stem)}
                if directory is not None else set())
    results = []
    for case_id in sorted(builtin | user_ids):
        try:
            package = load_case(case_id, directory=directory)
        except (ValueError, OSError):
            if case_id in builtin:
                raise
            continue
        meta = package["case"]
        first = _instant(meta["checkpoints"][0]["cutoff"])
        results.append(meta | {"checkpoints": _checkpoint_labels(meta["checkpoints"], first),
                               "decision_kind": package["model"]["kind"],
                                         "data_class": "curated-public" if case_id in builtin else "local-unverified"})
    return results


def install_case(content: bytes, directory) -> str:
    """Atomically install a validated local package with an unused identifier."""
    package = parse_case(content)
    case_id = package["case"]["id"]
    if case_id in _built_in_ids():
        raise ValueError("A local case cannot replace a built-in case identifier.")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = _directory_path(directory, case_id)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(package, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)
            stream.write("\n")
        if temporary.stat().st_size > MAX_CASE_BYTES:
            raise ValueError("Normalized case package exceeds the 128 KiB storage limit.")
        # Compare-and-create without overwriting or showing a partial write.
        try:
            os.link(temporary, target)
        except FileExistsError as error:
            if not target.is_symlink() and target.is_file() and _read_case(target) == package:
                return case_id
            raise ValueError("A different case package already uses that identifier.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return case_id


def _routing(inputs):
    wait_days, reroute_days = inputs["wait_days"], inputs["reroute_days"]
    grace, late_price = inputs["grace_days"], inputs["late_cents_per_day"]
    wait_cash = wait_days * inputs["wait_cents_per_day"]
    reroute_cash = inputs["reroute_cents"]
    candidates = [
        ("wait", "Wait for the original route", wait_days, wait_cash),
        ("reroute", "Reroute cargo", reroute_days, reroute_cash),
    ]
    options = []
    for key, label, days, cash in candidates:
        delay_loss = max(0, days - grace) * late_price
        options.append({"id": key, "label": label, "days": days, "cash_cents": cash,
                        "late_cost_cents": delay_loss, "total_cents": cash + delay_loss,
                        "feasible": cash <= inputs["budget_cents"]})
    feasible = [row for row in options if row["feasible"]]
    # Existing routing on a tie is an explicit conservative policy.
    winner = min(feasible, key=lambda row: (row["total_cents"], row["id"] != "wait"), default=None)
    return {"model_version": "routing-v1", "units": "USD cents; whole elapsed days", "currency": "USD",
            "assumptions": inputs, "synthetic": True, "options": options,
            "recommendation": winner["id"] if winner else None,
            "status": "optimal-for-enumerated-options" if winner else "infeasible",
            "calculation_trace": ["Wait cash = wait_days × wait_cents_per_day.",
                                  "Reroute cash = reroute_cents.",
                                  "Late cost = max(0, days − grace_days) × late_cents_per_day.",
                                  "Minimize cash plus late cost subject to the cash budget."]}


def calculate(kind, inputs):
    """Evaluate a fixed model against typed bounded scenario inputs."""
    fields = _model_inputs(kind, inputs)
    if kind == "observation-only":
        return None
    if kind == "routing-v1":
        return _routing(fields)
    plan = simulate_versioned(**fields)
    return {"model_version": "atlas-inventory-1", "units": "USD; qualified lots; days", "currency": "USD",
            "assumptions": fields, "synthetic": True, "options": [
                {"id": "no-order", "label": "No order", "total_cents": round(plan["baseline"] * 100),
                 "order_lots": 0, "feasible": True},
                {"id": "optimize", "label": "Optimized inventory", "total_cents": round(plan["cost"] * 100),
                 "order_lots": plan["order"], "feasible": True}],
            "recommendation": "optimize" if plan["order"] else "no-order",
            "status": "optimal-for-single-supplier", "plan": plan,
            "calculation_trace": ["Evaluate demand at the registered duration offsets.",
                                  "Minimize weighted contribution loss plus purchasing cash."]}


def case_view(case_id, cutoff=None, *, directory=None, inputs=None):
    """Resolve an explicit cutoff before reading evidence, graph edges or outcomes."""
    package = load_case(case_id, directory=directory)
    meta, model = package["case"], package["model"]
    checks = {item["id"]: item["cutoff"] for item in meta["checkpoints"]}
    if cutoff in (None, ""):
        cutoff = next(iter(checks.values()))
    elif isinstance(cutoff, str) and cutoff in checks:
        cutoff = checks[cutoff]
    at = _instant(cutoff)
    record_rows = sorted((row for row in package["evidence"] if _instant(row["available_at"]) <= at),
                         key=lambda row: (_instant(row["available_at"]), row["id"]))
    entities = [row for row in package["entities"] if _instant(row["available_at"]) <= at]
    released_edges = [row for row in package["relationships"] if _instant(row["available_at"]) <= at]
    retired = {row["supersedes"] for row in released_edges
               if row["supersedes"] is not None and _instant(row["effective_at"]) <= at}
    active_edges = [row for row in released_edges if row["id"] not in retired and
                    _instant(row["effective_at"]) <= at and
                    (row["valid_until"] is None or at < _instant(row["valid_until"]))]
    local = case_id not in _built_in_ids()
    if local:
        # Local uploads may cite sources, but ATLAS did not attest their claims.
        record_rows = [row | {"submitted_kind": row["kind"], "kind": "unverified"}
                       for row in record_rows]
        active_edges = [row | {"submitted_confidence": row["confidence"], "confidence": "candidate"}
                        for row in active_edges]
    kind = model["kind"]
    overrides = _model_inputs(kind, {} if inputs is None else inputs, partial=True)
    scenario = (calculate(kind, model["inputs"] | overrides)
                if at >= _instant(model["available_at"]) else None)
    measurements = [
        row["measurement"] | {"evidence_id": row["id"], "classification": row["kind"],
                              "available_at": row["available_at"], "effective_at": row["effective_at"]}
        for row in record_rows if row.get("measurement", {}).get("role") == "reported-outcome"
    ]
    forecasts = [
        row["measurement"] | {"evidence_id": row["id"], "classification": row["kind"],
                              "available_at": row["available_at"]}
        for row in record_rows if row.get("measurement", {}).get("role") == "forecast"
    ]
    result = {"format": VIEW_FORMAT, "case": meta | {"decision_kind": kind,
              "checkpoints": _checkpoint_labels(meta["checkpoints"], at)},
              "cutoff": _utc(at), "data_class": "local-unverified" if local else "curated-public",
              "evidence": record_rows, "entities": entities, "relationships": active_edges,
              "scenario": scenario, "outcome": {"reported": measurements, "forecasts": forecasts, "evaluation": None},
              "limitations": list(package["limitations"])}
    if local:
        result["limitations"].append("Operator-uploaded claims have not been verified by ATLAS.")
    if case_id in ("hualien-2024", "naka-2011"):
        existing = next(row for row in historical.read_corpus()["cases"] if row["id"] == case_id)
        result["outcome"]["evaluation"] = historical._case_view(existing, at)["comparisons"]
    if at >= _instant(model["available_at"]) and kind == "routing-v1" and not local:
        if calendar := next((row for row in reversed(measurements) if row["unit"] == "calendar-days"), None):
            # Historic closure length is a different clock from the remaining delay
            # faced at the planning cutoff. Compare only prospective costs.
            elapsed = _instant(calendar["effective_at"]) - _instant(model["available_at"])
            remaining_days = max(0, elapsed.days + bool(elapsed.seconds or elapsed.microseconds))
            counterfactual = calculate(kind, scenario["assumptions"] | {"wait_days": remaining_days})
            result["outcome"]["evaluation"] = {
                "kind": "synthetic-counterfactual", "evidence_ids": [calendar["evidence_id"]],
                "label": "Same synthetic costs with whole days remaining at the planning cutoff",
                "elapsed_from_planning_days": remaining_days,
                "counterfactual": counterfactual,
            }
        elif measurements and forecasts:
            observed = measurements[-1]
            prediction = next((row for row in forecasts if row["label"] == observed["label"]
                               and row["unit"] == observed["unit"]), None)
            if prediction:
                result["outcome"]["evaluation"] = {
                    "kind": "announced-vs-reported", "label": observed["label"], "unit": observed["unit"],
                    "planned": prediction["value"], "reported": observed["value"],
                    "difference": observed["value"] - prediction["value"],
                    "announced_revisions": forecasts,
                    "evidence_ids": [prediction["evidence_id"], observed["evidence_id"]],
                }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--case")
    group.add_argument("--import-file", type=Path)
    parser.add_argument("--cutoff")
    args = parser.parse_args()
    try:
        if args.import_file is not None:
            with args.import_file.open("rb") as stream:
                result = {"id": install_case(stream.read(MAX_CASE_BYTES + 1), args.directory)}
        elif args.case:
            result = case_view(args.case, args.cutoff, directory=args.directory)
        else:
            result = catalog(directory=args.directory)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
