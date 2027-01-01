"""Shared temporal intelligence registry and audited simulation workflow."""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from uuid import uuid4

from evidence import canonical_json, digest
from store import StoreError

FORMAT = "atlas.world-registry.v1"
BUNDLE = Path(__file__).resolve().parents[1].joinpath("fixtures") / "world_registry.json"
KINDS = {"organization", "location", "infrastructure", "asset", "resource", "event", "observation",
         "document", "relationship", "dependency", "constraint", "scenario", "evidence", "decision", "outcome"}
RECORD_REQUIRED = {"id", "kind", "name", "domain", "available_at", "source_url", "verification",
                   "classification", "access"}
RECORD_OPTIONAL = {"coordinates", "valid_from", "valid_to", "observed_at", "supersedes", "confidence",
                   "description", "attributes", "aliases"}
MAX_BYTES = 240_000
REGIONS = {
    "americas": ("Americas", -170, -60, -30, 83),
    "europe": ("Europe", -25, 35, 45, 72),
    "africa-middle-east": ("Africa and Middle East", -25, -38, 64, 42),
    "asia-pacific": ("Asia and Pacific", 64, -52, 180, 78),
}


def stamp(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value):
        raise StoreError(400, "Use a timestamp with an explicit timezone offset.")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat(
            timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError) as exc:
        raise StoreError(400, "The timestamp is invalid.") from exc


def clock_now():
    return stamp(datetime.now(timezone.utc).isoformat())


def stable_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", value):
        raise StoreError(400, "An intelligence identifier is invalid.")
    return value


def text(value, limit, label, *, multiline=False):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit or
            not (value.replace("\n", " ") if multiline else value).isprintable()):
        raise StoreError(400, f"Invalid {label}.")
    return value.strip()


def coordinates(value):
    if (not isinstance(value, list) or len(value) != 2 or any(
            type(number) not in (int, float) or not -bound <= number <= bound
            for number, bound in zip(value, (180, 90)))):
        raise StoreError(400, "Coordinates require finite longitude and latitude in range.")
    return value


def source_url(value):
    if (not isinstance(value, str) or len(value) > 900 or
            any(character.isspace() or not character.isprintable() for character in value)):
        raise StoreError(400, "Use a readable HTTPS source link.")
    try:
        target = urlsplit(value)
        safe = (target.scheme == "https" and target.hostname and "." in target.hostname and
                target.username is None and target.password is None and target.port in (None, 443))
    except ValueError:
        safe = False
    if not safe:
        raise StoreError(400, "Public evidence needs an HTTPS source link without credentials.")
    return value


def _properties(items):
    result = {}
    for key, value in items:
        if key in result:
            raise StoreError(400, "The intelligence package contains a duplicate JSON field.")
        result[key] = value
    return result


def _numeric(value):
    raise StoreError(400, "The intelligence package contains a non-finite number.")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        _numeric(value)
    return number


def decode(data):
    if len(data) > MAX_BYTES:
        raise StoreError(413, "The intelligence package exceeds the upload limit.")
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_properties,
                          parse_constant=_numeric, parse_float=_finite_float)
    except StoreError:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise StoreError(400, "The intelligence package must be bounded UTF-8 JSON.") from exc


def _record(data, *, edge, trusted):
    extra = {"origin_id", "target_id", "evidence_ids"} if edge else set()
    asked = RECORD_REQUIRED | extra
    if not isinstance(data, dict) or not asked <= data.keys() or data.keys() - asked - RECORD_OPTIONAL:
        raise StoreError(400, "Intelligence record fields do not match atlas.world-registry.v1.")
    row = {**data}
    for key in ("id", "domain"):
        stable_id(row[key])
    if row["id"].startswith("feed-") and not trusted:
        raise StoreError(400, "The feed- identifier namespace is reserved for official connectors.")
    text(row["name"], 160, "entity or relationship name")
    if not isinstance(row["kind"], str) or row["kind"] not in ({"relationship", "dependency"} if edge else KINDS):
        raise StoreError(400, "The intelligence record kind is unsupported.")
    if (row["classification"] not in ("public", "synthetic") or row["access"] not in ("public", "restricted") or
            row["verification"] not in ("reported", "verified", "unverified") or
            row.get("confidence", "unknown") not in ("high", "medium", "low", "unknown")):
        raise StoreError(400, "Unknown access, classification or verification.")
    if row["source_url"] is not None or row["classification"] == "public":
        source_url(row["source_url"])
    row["available_at"] = stamp(row["available_at"])
    for field in ("observed_at", "valid_from", "valid_to"):
        row[field] = stamp(row[field]) if row.get(field) is not None else None
    if (row["valid_from"] and row["valid_to"] and row["valid_from"] >= row["valid_to"] or
            row["observed_at"] and row["observed_at"] > row["available_at"]):
        raise StoreError(400, "An intelligence record has an impossible time interval.")
    if row.get("coordinates") is not None:
        coordinates(row["coordinates"])
    if row.get("description"):
        text(row["description"], 2200, "record description", multiline=True)
    if row.get("supersedes") is not None:
        stable_id(row["supersedes"])
    aliases = row.get("aliases", [])
    if not isinstance(aliases, list) or len(aliases) > 12:
        raise StoreError(400, "Supply at most 12 aliases.")
    for alias in aliases:
        text(alias, 120, "entity alias")
    attributes = row.get("attributes", {})
    if not isinstance(attributes, dict) or len(canonical_json(attributes)) > 9000:
        raise StoreError(400, "Intelligence record attributes must be a bounded JSON object.")
    if row["kind"] == "event":
        models = attributes.get("scenario_models", [])
        if not isinstance(models, list) or len(models) > 12:
            raise StoreError(400, "An event must declare scenario model IDs as an array.")
        for model in models:
            stable_id(model)
        inputs = attributes.get("scenario_inputs", {})
        if not isinstance(inputs, dict) or any(not isinstance(key, str) or type(value) is not int
                                               for key, value in inputs.items()):
            raise StoreError(400, "An event's scenario inputs must be named whole numbers.")
    if edge:
        stable_id(row["origin_id"])
        stable_id(row["target_id"])
        refs = row["evidence_ids"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 12:
            raise StoreError(400, "A relationship requires one to twelve evidence IDs.")
        for ref in refs:
            stable_id(ref)
        if len(set(refs)) != len(refs):
            raise StoreError(400, "A relationship repeats an evidence ID.")
    row["aliases"] = aliases
    row["attributes"] = attributes
    row["confidence"] = row.get("confidence", "unknown") if trusted else "unknown"
    row["verification"] = row["verification"] if trusted else "unverified"
    row["supersedes"] = row.get("supersedes")
    return row


def parse_bundle(content, *, trusted=False):
    bundle = decode(content)
    if (not isinstance(bundle, dict) or set(bundle) != {"format", "replay_at", "entities", "relationships"}
            or bundle["format"] != FORMAT):
        raise StoreError(400, "Use the atlas.world-registry.v1 package format.")
    if not all(isinstance(bundle[key], list) for key in ("entities", "relationships")):
        raise StoreError(400, "Entities and relationships must be arrays.")
    data = [(_record(row, edge=key == "relationships", trusted=trusted),
             "relationship" if key == "relationships" else "entity")
            for key in ("entities", "relationships") for row in bundle[key]]
    if not 1 <= len(data) <= 240 or len({row["id"] for row, _ in data}) != len(data):
        raise StoreError(400, "The package contains duplicate IDs or too many records.")
    return stamp(bundle["replay_at"]), data


def distance_km(a, b):
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1, h)))


def traverse(snapshot, root, direction="downstream"):
    if direction not in ("upstream", "downstream"):
        raise StoreError(400, "Choose upstream or downstream.")
    indexed = defaultdict(list)
    start, end = ("origin_id", "target_id") if direction == "downstream" else ("target_id", "origin_id")
    for edge in snapshot["relationships"]:
        indexed[edge[start]].append(edge)
    seen, visited_edges, queue = {root}, {}, deque([root])
    while queue:
        for edge in indexed[queue.popleft()]:
            visited_edges[edge["id"]] = edge
            target = edge[end]
            if target not in seen:
                seen.add(target)
                queue.append(target)
    return {"entities": [item for item in snapshot["entities"] if item["id"] in seen],
            "relationships": list(visited_edges.values())}


class World:
    def __init__(self, store):
        self.store = store
        with self.store._transaction(write=True) as db:
            store._apply_schema(db, "world_schema.sql")
        raw = BUNDLE.read_bytes()
        self.default_cutoff, _ = parse_bundle(raw, trusted=True)
        self.install(raw, trusted=True)

    def install(self, raw, *, trusted=False):
        _, rows = parse_bundle(raw, trusted=trusted)
        identity = digest([trusted, raw.decode("utf-8-sig")])
        with self.store._transaction(write=True) as db:
            exists = db.execute("SELECT record_count FROM world_registry_imports WHERE digest=?",
                                (identity,)).fetchone()
            if exists:
                return {"inserted": 0, "existing": exists["record_count"], "digest": identity}
            known = {record["id"]: (json.loads(record["payload"]), record["layer"]) for record in
                     db.execute("SELECT id,payload,layer FROM world_records")}
            available = dict(known)
            for row, layer in rows:
                prior = available.get(row["id"])
                if prior is not None and prior != (row, layer):
                    raise StoreError(409, "An entity ID already exists; use a new ID with a correction link.")
                available[row["id"]] = (row, layer)
            inserted = 0
            # Resolve foreign-key dependencies before writes, regardless of package order.
            pending = list(rows)
            while pending:
                for row, layer in pending[:]:
                    identifier = row["id"]
                    correction = row["supersedes"]
                    if correction and correction not in available:
                        raise StoreError(400, "A correction references an unavailable original ID.")
                    if correction and correction not in known:
                        continue
                    if correction:
                        original, original_layer = known[correction]
                        if ((original_layer, original["domain"], original["kind"], original["access"]) !=
                                (layer, row["domain"], row["kind"], row["access"]) or
                                row["available_at"] <= original["available_at"]):
                            raise StoreError(400, "A correction must keep scope and be available later.")
                    if layer == "relationship":
                        refs = [row["origin_id"], row["target_id"], *row["evidence_ids"]]
                        if any(ref not in available or available[ref][1] != "entity" for ref in refs):
                            raise StoreError(400, "A relationship has unknown endpoints or evidence.")
                        if any(available[ref][0]["available_at"] > row["available_at"] for ref in refs):
                            raise StoreError(400, "A relationship references information not yet available.")
                    if identifier not in known:
                        try:
                            db.execute("INSERT INTO world_records VALUES (?,?,?,?,?,?,?, ?,?)",
                                       (identifier, layer, row["kind"], row["domain"], row["available_at"],
                                        row["access"], correction, canonical_json(row), digest(row)))
                        except sqlite3.IntegrityError as exc:
                            raise StoreError(409, "A record already has a correction in the registry.") from exc
                        inserted += 1
                    known[identifier] = (row, layer)
                    pending.remove((row, layer))
                    break
                else:
                    raise StoreError(400, "The correction chain contains a cycle.")
            db.execute("INSERT INTO world_registry_imports VALUES (?,?,?)", (identity, inserted, clock_now()))
        return {"inserted": inserted, "existing": len(rows)-inserted, "digest": identity}

    def snapshot(self, cutoff=None, *, domain=None, region=None):
        cutoff = stamp(cutoff) if cutoff else self.default_cutoff
        if domain is not None:
            stable_id(domain)
        with self.store._transaction() as db:
            snapshot = self._view(db, cutoff, domain)
        if region is None:
            return snapshot | {"region": None}
        if region not in REGIONS:
            raise StoreError(400, "Choose an available geographic region.")
        _, west, south, east, north = REGIONS[region]
        in_region = {row["id"] for row in snapshot["entities"] if row.get("coordinates") and
                     west <= row["coordinates"][0] <= east and south <= row["coordinates"][1] <= north}
        edges = [row for row in snapshot["relationships"] if
                 in_region.intersection((row["origin_id"], row["target_id"]))]
        references = {ref for row in edges for ref in (row["origin_id"], row["target_id"], *row["evidence_ids"])}
        return snapshot | {"region": region, "relationships": edges,
                           "events": [row for row in snapshot["events"] if row["id"] in in_region],
                           "entities": [row for row in snapshot["entities"] if row["id"] in in_region | references]}

    @staticmethod
    def _view(db, cutoff, domain=None):
        pairs = []
        for row in db.execute(
            """SELECT * FROM world_records WHERE available_at<=? AND access='public'
               ORDER BY available_at DESC,id""", (cutoff,),
        ):
            item = json.loads(row["payload"])
            if digest(item) != row["digest"] or any(item[key] != row[key] for key in ("id", "available_at", "access", "domain")):
                raise StoreError(500, "An intelligence registry record failed integrity verification.")
            pairs.append((item | {"content_digest": row["digest"]}, row["layer"]))
        replaced = {item["supersedes"] for item, _ in pairs if item["supersedes"] and
                    (not item["valid_from"] or item["valid_from"] <= cutoff)}
        visible = [(item, layer) for item, layer in pairs if item["id"] not in replaced and
                   (not item["valid_from"] or item["valid_from"] <= cutoff) and
                   (not item["valid_to"] or item["valid_to"] > cutoff)]
        entities = [item for item, layer in visible if layer == "entity"]
        all_ids = {item["id"] for item in entities}
        domains = sorted({row["domain"] for row in entities})
        events = [row for row in entities if row["kind"] == "event" and (not domain or row["domain"] == domain)]
        edges = [item for item, layer in visible if layer == "relationship" and
                 all(ref in all_ids for ref in (item["origin_id"], item["target_id"], *item["evidence_ids"]))]
        if domain:
            selected = {row["id"] for row in entities if row["domain"] == domain}
            edges = [edge for edge in edges if edge["origin_id"] in selected or edge["target_id"] in selected]
            related = {ref for edge in edges for ref in (edge["origin_id"], edge["target_id"], *edge["evidence_ids"])}
            entities = [row for row in entities if row["id"] in selected | related]
        # Keep explicit cross-domain neighbors and cited proof in a domain-filtered view.
        return {"format": "atlas.world-snapshot.v1", "cutoff": cutoff, "domain": domain,
                "domains": domains, "entities": entities,
                "events": events, "relationships": edges}

    def propose(self, cutoff, event_id, model_id, inputs, persona, request_id, rationale, supersedes=None):
        if persona != "analyst":
            raise StoreError(403, "Use the demonstration analyst persona.")
        cutoff, request_id = stamp(cutoff), stable_id(request_id)
        rationale = text(rationale, 480, "proposal rationale")
        with self.store._transaction(write=True) as db:
            snapshot = self._view(db, cutoff)
            event = next((item for item in snapshot["events"] if item["id"] == event_id), None)
            if not event:
                raise StoreError(404, "The selected event is unavailable at this cutoff.")
            result = simulate_event(event, model_id, inputs)
            signature = digest([cutoff, event_id, model_id, result["inputs"], rationale, supersedes])
            past = db.execute("SELECT id,identity FROM world_proposals WHERE request_id=?", (request_id,)).fetchone()
            if past:
                if past["identity"] == signature:
                    return past["id"]
                raise StoreError(409, "This proposal request ID has already been used.")
            scope = f"{self._event_origin(db, event_id)}:{model_id}"
            if supersedes:
                row = db.execute("SELECT scope,as_of FROM world_proposals WHERE id=?", (supersedes,)).fetchone()
                if not row or row["scope"] != scope or row["as_of"] > cutoff:
                    raise StoreError(409, "A replacement must refer to a prior proposal in the same scope.")
            proofs = {ref for edge in snapshot["relationships"] if event_id in (edge["origin_id"], edge["target_id"])
                      for ref in edge["evidence_ids"]}
            connected = [event] + [item for item in snapshot["entities"] if item["id"] in proofs]
            left = {item["id"]: item["content_digest"] for item in connected}
            identifier = uuid4().hex
            try:
                db.execute("INSERT INTO world_proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (identifier, request_id, signature, event_id, model_id, scope, cutoff, rationale,
                            supersedes, canonical_json(result), digest(result), canonical_json(left), clock_now()))
            except sqlite3.IntegrityError as exc:
                raise StoreError(409, "This proposal already has a replacement.") from exc
        return identifier

    def review(self, cutoff, proposal_id, verdict, persona, request_id, rationale):
        if persona != "reviewer":
            raise StoreError(403, "Use the demonstration reviewer persona.")
        if verdict not in ("accepted", "rejected", "comparison"):
            raise StoreError(400, "Choose an allowed decision review.")
        cutoff, request_id = stamp(cutoff), stable_id(request_id)
        rationale = text(rationale, 480, "review rationale")
        signature = digest([cutoff, proposal_id, verdict, rationale])
        with self.store._transaction(write=True) as db:
            past = db.execute("SELECT id,identity FROM world_reviews WHERE request_id=?", (request_id,)).fetchone()
            if past:
                if past["identity"] == signature:
                    return past["id"]
                raise StoreError(409, "This review request ID has already been used.")
            proposal = db.execute("SELECT * FROM world_proposals WHERE id=? AND as_of<=?",
                                  (proposal_id, cutoff)).fetchone()
            if not proposal:
                raise StoreError(404, "The proposal is unavailable in this replay.")
            if verdict == "accepted":
                result = self._result(proposal)
                if not result["recommendation"]:
                    raise StoreError(409, "An infeasible scenario cannot be authorized.")
                latest = self._authority(db, proposal["scope"])
                expected = latest["proposal_id"] if latest else None
                if not self._corrects(db, proposal, expected) or (latest and latest["as_of"] > cutoff):
                    raise StoreError(409, "This scope has a conflicting authorization. File a linked replacement.")
                state = self._view(db, cutoff)
                visible = {item["id"]: item["content_digest"] for item in state["entities"]}
                if any(visible.get(key) != value for key, value in json.loads(proposal["evidence"]).items()):
                    raise StoreError(409, "An input source was corrected. File a fresh scenario.")
            event = uuid4().hex
            try:
                db.execute("INSERT INTO world_reviews VALUES (?,?,?,?,?,?,?,?)",
                           (event, request_id, signature, proposal_id, cutoff, verdict, rationale, clock_now()))
            except sqlite3.IntegrityError as exc:
                raise StoreError(409, "A review has already been recorded.") from exc
        return event

    @staticmethod
    def _event_origin(db, event_id):
        seen = set()
        while event_id not in seen:
            seen.add(event_id)
            row = db.execute("SELECT supersedes FROM world_records WHERE id=? AND kind='event'",
                             (event_id,)).fetchone()
            if row is None or row["supersedes"] is None:
                return event_id
            event_id = row["supersedes"]
        raise StoreError(500, "The event correction chain is invalid.")

    @staticmethod
    def _corrects(db, proposal, expected):
        ancestor = proposal["supersedes"]
        seen = set()
        while ancestor != expected and ancestor and ancestor not in seen:
            seen.add(ancestor)
            parent = db.execute("SELECT supersedes FROM world_proposals WHERE id=? AND scope=?",
                                (ancestor, proposal["scope"])).fetchone()
            if not parent:
                return False
            ancestor = parent["supersedes"]
        return ancestor == expected

    @staticmethod
    def _authority(db, scope, cutoff=None):
        return db.execute(
            """SELECT r.* FROM world_reviews r JOIN world_proposals p ON p.id=r.proposal_id
               WHERE p.scope=? AND r.verdict='accepted' AND (? IS NULL OR r.as_of<=?)
               ORDER BY r.as_of DESC,r.rowid DESC LIMIT 1""", (scope, cutoff, cutoff),
        ).fetchone()

    @staticmethod
    def _result(row):
        from world_simulations import simulate, simulation_catalog

        value = json.loads(row["result"])
        if digest(value) != row["digest"]:
            raise StoreError(500, "The scenario result failed integrity verification.")
        supported = {model["id"]: model["model_version"] for model in simulation_catalog()}
        if value["model_id"] != row["model_id"]:
            raise StoreError(500, "The scenario model identity was modified.")
        if (supported.get(value["model_id"]) == value["model_version"] and
                simulate(value["model_id"], value["inputs"]) != value):
            raise StoreError(500, "The stored result cannot be reproduced under the captured model version.")
        return value

    def outcomes(self, cutoff, proposal_id, metric, observed, persona, request_id, rationale):
        if persona != "reviewer":
            raise StoreError(403, "Use the demonstration reviewer persona.")
        cutoff, request_id = stamp(cutoff), stable_id(request_id)
        rationale = text(rationale, 480, "outcome rationale")
        if type(observed) is not int or not 0 <= observed <= 1_000_000_000:
            raise StoreError(400, "Outcome measurements must be bounded nonnegative integers.")
        identity = digest([cutoff, proposal_id, metric, observed, rationale])
        with self.store._transaction(write=True) as db:
            existing = db.execute("SELECT id,identity FROM world_outcomes WHERE request_id=?", (request_id,)).fetchone()
            if existing:
                if existing["identity"] == identity:
                    return existing["id"]
                raise StoreError(409, "This outcome request ID has already been used.")
            row = db.execute("SELECT * FROM world_proposals WHERE id=? AND as_of<=?", (proposal_id, cutoff)).fetchone()
            current = self._authority(db, row["scope"], cutoff) if row else None
            if not current or current["proposal_id"] != proposal_id or current["as_of"] >= cutoff:
                raise StoreError(409, "Outcomes require a later checkpoint and the active authorized proposal.")
            result = self._result(row)
            inputs = result["inputs"]
            hours = inputs.get("hours", inputs.get("days", 0) * 24)
            if hours and cutoff < stamp((datetime.fromisoformat(current["as_of"].replace("Z", "+00:00")) +
                                             timedelta(hours=hours)).isoformat()):
                raise StoreError(409, "The selected cutoff is before this outcome's modeled observation horizon.")
            typed = {item["id"]: item for item in result.get("outcome_metrics", ()) if isinstance(item, dict)}
            if metric not in typed:
                raise StoreError(400, "This measurement is not declared by the domain model.")
            option = next(item for item in result["options"] if item["id"] == result["recommendation"])
            modeled = option["metrics"].get(metric)
            observation = {"metric": metric, "unit": typed[metric]["unit"], "observed": observed,
                           "modeled": modeled, "classification": "synthetic"}
            if type(modeled) is int:
                observation["difference"] = observed - modeled
            identifier = uuid4().hex
            try:
                db.execute("INSERT INTO world_outcomes VALUES (?,?,?,?,?,?,?,?)",
                           (identifier, request_id, identity, proposal_id, cutoff,
                            canonical_json(observation), rationale, clock_now()))
            except sqlite3.IntegrityError as exc:
                raise StoreError(409, "This scenario already has an outcome record.") from exc
        return identifier

    def ledger(self, cutoff, event_id=None):
        cutoff = stamp(cutoff)
        with self.store._transaction() as db:
            origin = self._event_origin(db, event_id) if event_id else None
            result = []
            for row in db.execute("SELECT * FROM world_proposals WHERE as_of<=? AND "
                                  "(? IS NULL OR substr(scope,1,length(?)+1)=?||':') ORDER BY as_of DESC,rowid DESC",
                                  (cutoff, origin, origin, origin)):
                review = db.execute("SELECT id,as_of,verdict,rationale FROM world_reviews "
                                    "WHERE proposal_id=? AND as_of<=?", (row["id"], cutoff)).fetchone()
                outcome = db.execute("SELECT as_of,observed,rationale FROM world_outcomes "
                                     "WHERE proposal_id=? AND as_of<=?", (row["id"], cutoff)).fetchone()
                authority = self._authority(db, row["scope"], cutoff)
                result.append({key: row[key] for key in ("id", "event_id", "model_id", "as_of", "rationale", "supersedes")} |
                              {"result": self._result(row), "evidence": json.loads(row["evidence"]),
                               "review": dict(review) if review else None,
                               "active": bool(authority and authority["proposal_id"] == row["id"]),
                               "outcome": dict(outcome) | {"observed": json.loads(outcome["observed"])} if outcome else None})
            return result


def simulate_event(event, model_id, overrides):
    """Combine the event's registered exercise assumptions with input overrides."""
    from world_simulations import simulate, simulation_catalog

    if event is None or model_id not in event["attributes"].get("scenario_models", []):
        raise StoreError(409, "The selected domain model is not registered for this event.")
    model = next((item for item in simulation_catalog() if item["id"] == model_id), None)
    if model is None:
        raise StoreError(409, "The selected registry model is not installed.")
    keys = {item["name"] for item in model["inputs"]}
    defaults = event["attributes"].get("scenario_inputs", {})
    if not isinstance(defaults, dict):
        raise StoreError(400, "The event model inputs must be a named object.")
    defaults = {name: value for name, value in defaults.items() if name in keys}
    return simulate(model_id, defaults | (overrides or {}))
