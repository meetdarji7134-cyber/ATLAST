"""Read-only, evidence-scoped analysis over the shared world snapshot."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

from analyst_context import ABSOLUTE_TIME, FOLLOW_UP, stamp
from analyst_evidence import ranked_evidence
from geo import great_circle_km
from investigations import tokenize
from scenario_interpretation import Clarification, INTENT, bind_inputs

FORMAT = "atlas.world.answer.v1"
THREAD_FORMAT = "atlas.world.investigation.v1"
MAX_QUESTION = 420
MAX_SCREEN_KM = 2000

_EVENT_WORDS = re.compile(r"\b(?:event\w*|hazard\w*|incident\w*|hurricane|storm|earthquake|flood\w*|"
                          r"eruption|outage\w*|wildfire\w*|closure\w*|disruption\w*)\b")
_INFRA_KINDS = {"location", "infrastructure", "asset", "facility", "port", "hospital", "resource", "transport",
                "warehouse", "road", "station", "airport", "power-plant", "energy", "utility",
                "shelter", "bridge", "terminal", "substation", "public-infrastructure"}
_RISKY = re.compile(
    r"\b(?:weaponiz\w*|attack\w*|targeting|reconnaissance|evad\w*|surveill\w*|sabotag\w*|"
    r"exploit\w*|operational weak points|weakest|disable|destroy|person tracking|social tracking)\b", re.I
)
_MILITARY = re.compile(r"\b(?:military|army|navy|air force|combat|troop\w*|weapons?|offensive|defen[cs]e)\b", re.I)
_CIVILIAN = re.compile(r"\b(?:civilian|humanitarian|relief|shelter|aid|evacuat\w*)\b", re.I)
_DISTANCE = re.compile(r"(?<![\w.-])([+-]?\d+(?:\.\d+)?)\s*(km|kilomet(?:er|re)s?|miles?|mi)\b", re.I)
_LOOKBACK = re.compile(r"\b(?:last|past|prior)\s+(\d{1,3})\s*(hours?|h|days?)\b", re.I)
_RELATION_PAIRS = (
    re.compile(r"\bbetween\s+(.+?)\s+and\s+(.+)"),
    re.compile(r"\bfrom\s+(.+?)\s+to\s+(.+)"),
    re.compile(r"\b(?:links?|connects?|joins?)\s+(.+?)\s+(?:with|and|to)\s+(.+)"),
)
_WORLD_FOLLOW_UP = re.compile(r"\b(?:that|this|the prior|the previous) "
                              r"(?:report|record|source|evidence|study|notice|incident|event|update)\b")
_SCENARIO_FOLLOW_UP = re.compile(r"\b(?:what (?:changes )?if|keep the|same constraints|instead|now|shorten|extend)\b")
_FRESH = re.compile(r"\b(?:reset|start over|fresh scenario|new scenario|new run)\b")


def _attrs(row):
    values = row.get("attributes", {})
    return values if isinstance(values, dict) else {}


def _iso(value):
    return value.isoformat().replace("+00:00", "Z")


def _maybe_stamp(value):
    if not isinstance(value, str):
        return None
    try:
        return stamp(value)
    except (ValueError, TypeError):
        return None


def _record_time(row, *names):
    for name in names:
        if result := _maybe_stamp(row.get(name) or _attrs(row).get(name)):
            return result
    return None


def _coordinates(row):
    value = row.get("coordinates")
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    lon, lat = value[:2]
    if (type(lon) not in (float, int) or type(lat) not in (float, int) or
            not -180 <= lon <= 180 or not -90 <= lat <= 90):
        return None
    return (lon, lat)


def _record_is_allowed(row, cutoff, *, active=False):
    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
        return False
    if row.get("access") != "public" or row.get("classification") not in {"public", "synthetic"}:
        return False
    # The local exercise supports civilian relief, without including military positions or assets.
    label = " ".join(str(row.get(key, "")) for key in ("domain", "kind", "name"))
    if _MILITARY.search(label) and not _CIVILIAN.search(label):
        return False
    available = _maybe_stamp(row.get("available_at"))
    if available is None or available > cutoff:
        return False
    for name in ("observed_at", "published_at", "known_after"):
        if value := row.get(name) or _attrs(row).get(name):
            known = _maybe_stamp(value)
            if known is None or known > cutoff:
                return False
    if active:
        for field, before in (("valid_from", True), ("valid_to", False)):
            if row.get(field):
                boundary = _maybe_stamp(row[field])
                if boundary is None or ((boundary > cutoff) if before else (boundary <= cutoff)):
                    return False
    return True


def _visible(snapshot):
    cutoff = stamp(snapshot["cutoff"])
    rows = {row["id"]: row for row in (*snapshot.get("entities", ()), *snapshot.get("events", ()))
            if _record_is_allowed(row, cutoff)}
    admitted_revisions = {row.get("supersedes") for row in rows.values()
                          if not row.get("valid_from") or _record_is_allowed(row, cutoff, active=True)}
    current = {identifier: row for identifier, row in rows.items()
               if identifier not in admitted_revisions and _record_is_allowed(row, cutoff, active=True)}
    event_ids = ({event.get("id") for event in snapshot["events"] if isinstance(event, dict)}
                 if "events" in snapshot else {row["id"] for row in current.values() if row.get("kind") == "event"})
    events = [row for row in current.values() if row["id"] in event_ids]
    edges = []
    for row in snapshot.get("relationships", ()):
        if not _record_is_allowed(row, cutoff, active=True):
            continue
        references = row.get("evidence_ids")
        if (not isinstance(references, (list, tuple)) or not references or
                any(ref not in rows or ref in admitted_revisions for ref in references)):
            continue
        if row.get("origin_id") not in current or row.get("target_id") not in current:
            continue
        edges.append(row)
    corrected = {row.get("supersedes") for row in edges}
    return cutoff, rows, current, events, [row for row in edges if row["id"] not in corrected]


def _title(row):
    return str(row.get("name") or row.get("title") or row["id"])


def _excerpt(row):
    return str(row.get("description") or row.get("summary") or row.get("detail") or _title(row))[:1200]


def _citation(row):
    source = row.get("source_url")
    if source:
        try:
            url = urlsplit(source)
            safe = url.scheme == "https" and bool(url.hostname) and not url.username and not url.password
        except (TypeError, ValueError):
            safe = False
        if not safe:
            source = None
    verification = row.get("verification", "unknown")
    kind = ("synthetic" if row["classification"] == "synthetic" else "observed" if verification == "verified"
            else "reported" if verification == "reported" else "unverified")
    return {
        "id": row["id"], "title": _title(row), "excerpt": _excerpt(row),
        "url": source, "source_url": source, "kind": kind, "classification": row["classification"],
        "source": row.get("source") or row.get("publisher") or _attrs(row).get("source_publisher"),
        "verification": verification,
        "confidence": row.get("confidence", "unknown"), "available_at": row["available_at"],
        "published_at": row.get("published_at"), "observed_at": row.get("observed_at"),
        "effective_at": row.get("valid_from") or _attrs(row).get("effective_at"),
        "content_digest": row.get("content_digest"),
    }


def _claim(kind, text, ids=()):
    return {"kind": kind, "text": text, "citation_ids": list(dict.fromkeys(ids))}


def _result(status, claims, citations=(), *, data=None, calculation=None):
    return dict(status=status, claims=claims, citations=list({row["id"]: row for row in citations}.values()),
                answer=claims[0]["text"] if claims else "", calculation=calculation, data=data)


def _abstain(text, citations=()):
    return _result("abstained", [_claim("unknown", text, (row["id"] for row in citations))], citations)


def _guard(question):
    """Keep analytics within public civilian disaster, commercial and relief uses."""
    if _RISKY.search(question):
        return True
    personal_tracking = re.search(r"\b(?:track|locate|find|follow)\b.*\b(?:person|individual|private citizen|resident)\b", question)
    target_request = re.search(r"\b(?:which|where|how|ways? to|coordinates? to)\b.*\b(?:target|strike)\b", question)
    return bool(personal_tracking or target_request or (_MILITARY.search(question) and not _CIVILIAN.search(question)))


def _name_phrase(value):
    return " " + " ".join(re.findall(r"[^\W_]+", value.casefold())) + " "


def _named(question, current, previous, contextual):
    words = _name_phrase(question)
    terms = defaultdict(dict)
    for identifier, row in current.items():
        aliases = row.get("aliases") or _attrs(row).get("aliases") or ()
        if not isinstance(aliases, (list, tuple)):
            aliases = ()
        for name in (_title(row), identifier, *aliases):
            if isinstance(name, str) and name.strip():
                terms[_name_phrase(name)][identifier] = row
    matched, ambiguity, longer = {}, [], []
    for term, candidates in sorted(terms.items(), key=lambda item: (-len(item[0]), item[0])):
        if term not in words or any(term in old and set(candidates) <= values for old, values in longer):
            continue
        domains = [row for row in candidates.values() if row.get("domain") and
                   _name_phrase(str(row["domain"])) in words]
        if len(domains) == 1:
            candidates = {domains[0]["id"]: domains[0]}
        if len(candidates) > 1:
            ambiguity.append((_title(next(iter(candidates.values()))),
                              [f"{_title(row)} ({row.get('domain', row.get('kind', 'entity'))})"
                               for row in candidates.values()]))
            continue
        matched.update(candidates)
        longer.append((term, set(candidates)))
    if contextual and not matched:
        matched.update({identifier: current[identifier] for identifier in previous if identifier in current})
    return list(matched.values()), ambiguity


def _cutoff_query(question):
    values = ABSOLUTE_TIME.findall(question)
    if len(set(values)) > 1:
        raise ValueError("Select one UTC replay cutoff per turn.")
    if not values:
        return None
    value = values[0]
    if len(value) == 10:
        value += "T00:00:00Z"
    return stamp(value)


def _interval(query, cutoff):
    match = _LOOKBACK.search(query)
    if match:
        magnitude = int(match.group(1))
        hours = magnitude * (24 if match.group(2).startswith("day") else 1)
        if not 1 <= hours <= 24 * 14:
            raise ValueError("Choose a lookback between one hour and fourteen days.")
        return cutoff - timedelta(hours=hours), f"the last {hours} hours"
    if re.search(r"\btoday\b", query):
        return cutoff.replace(hour=0, minute=0, second=0, microsecond=0), "the current UTC day"
    return cutoff - timedelta(hours=24), "the last 24 hours"


def _event_clock(event):
    return _record_time(event, "event_at", "effective_at", "observed_at", "valid_from", "start_at")


def _recent(query, events, cutoff):
    try:
        start, label = _interval(query, cutoff)
    except ValueError as exc:
        return _abstain(str(exc))
    actual = []
    reports = any(word in query for word in ("reports", "reported", "published", "changed", "updates"))
    for event in events:
        if event["classification"] != "public" or event.get("verification") not in {"reported", "verified"}:
            continue
        when = _record_time(event, "published_at", "available_at") if reports else _event_clock(event)
        date_only = False
        if when is None and not reports:
            date = _attrs(event).get("incident_date")
            if isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                day = _maybe_stamp(date + "T00:00:00Z")
                if day and (day + timedelta(days=1) <= cutoff or
                            ("today" in query and day.date() == cutoff.date())):
                    when, date_only = day, True
        if when and start <= when <= cutoff:
            actual.append((when, event, date_only))
    actual.sort(key=lambda item: (-item[0].timestamp(), item[1]["id"]))
    if not actual:
        return _abstain(f"No verified or reported public events are available for {label} at this cutoff.")
    citations = [_citation(event) for _, event, _ in actual[:10]]
    claims = [_claim("derived", f"{len(actual)} public events were available for {label} in this feed.",
                     (item["id"] for item in citations))]
    claims.extend(_claim(source["kind"], f"{source['title']} · "
                         f"{when.date().isoformat() + ' (date only)' if date_only else _iso(when)}: {_excerpt(event)}",
                         (source["id"],)) for (when, event, date_only), source in zip(actual[:10], citations))
    return _result("answered", claims, citations, data={"event_ids": [event["id"] for _, event, _ in actual[:10]],
                                                        "window_start": _iso(start), "window_end": _iso(cutoff)})


def _region(row):
    attributes = _attrs(row)
    region = row.get("region_id") or attributes.get("region_id") or row.get("region") or attributes.get("region")
    if isinstance(region, dict):
        region = region.get("id") or region.get("name")
    return str(region).strip().casefold() if region else None


def _window(event, cutoff):
    """Only explicitly dated ranges can substantiate active temporal overlap."""
    begin = _record_time(event, "start_at", "valid_from", "event_at", "effective_at")
    end = _record_time(event, "end_at", "valid_to")
    return (begin, end) if begin is not None and end is not None and begin < end and begin <= cutoff else None


def _distance_setting(query, incident):
    match = _DISTANCE.search(query)
    if match:
        distance = Decimal(match.group(1))
        if match.group(2).startswith("mi"):
            distance *= Decimal("1.609344")
        return float(distance) if 0 < distance <= MAX_SCREEN_KM else None
    attributes = _attrs(incident)
    radius = attributes.get("impact_radius_km", attributes.get("screening_radius_km"))
    return float(radius) if type(radius) in (int, float) and 0 < radius <= MAX_SCREEN_KM else None


def _overlap(query, events, cutoff):
    typed = []
    for event in events:
        if event.get("verification") not in ("verified", "reported"):
            continue
        window = _window(event, cutoff)
        region = _region(event)
        if window and region:
            typed.append((event, window, region))
    groups = []
    for index, (left, first, region) in enumerate(typed):
        for right, second, other_region in typed[index + 1:]:
            if region != other_region or left["classification"] != right["classification"]:
                continue
            start, end = max(first[0], second[0]), min(first[1], second[1])
            if start < end and start <= cutoff and end > cutoff:
                groups.append((region, start, end, left, right))
    if not groups:
        return _abstain("The visible event reports do not establish overlapping active time windows "
                        "in the same declared region. Missing intervals or regions remain unknown.")
    claims, citations = [], []
    for region, begin, end, left, right in groups[:10]:
        qualifier = "Synthetic overlap" if left["classification"] == "synthetic" else "Reported window overlap"
        claims.append(_claim("derived", f"{qualifier} in {region}: {_title(left)} and {_title(right)} "
                             f"share a declared active interval from {_iso(begin)} through {_iso(end)}. "
                             "This does not establish a causal connection.", (left["id"], right["id"])))
        citations.extend((_citation(left), _citation(right)))
    return _result("answered", claims, citations)


def _nearby(query, named, current, events, selected):
    event_ids = {row["id"] for row in events}
    candidates = [row for row in named if row["id"] in event_ids]
    if not candidates and selected in event_ids:
        candidates = [current[selected]]
    if not candidates:
        candidates = events if len(events) == 1 else []
    if len(candidates) != 1:
        return _abstain("Name one visible incident to screen nearby infrastructure.")
    incident = candidates[0]
    origin = _coordinates(incident)
    radius = _distance_setting(query, incident)
    if origin is None or radius is None:
        return _abstain(f"Screening {_title(incident)} requires coordinates and a positive screening radius "
                        f"up to {MAX_SCREEN_KM:,} km.", [_citation(incident)])
    nearby = []
    targeted = {row["id"] for row in named if row["id"] != incident["id"]}
    for asset in current.values():
        if asset["id"] == incident["id"] or asset.get("kind") not in _INFRA_KINDS or (
                targeted and asset["id"] not in targeted):
            continue
        if incident["classification"] == "public" and asset["classification"] != "public":
            continue
        position = _coordinates(asset)
        if position is None:
            continue
        distance = great_circle_km(origin, position)
        if distance <= radius:
            nearby.append((distance, asset))
    nearby = sorted(nearby, key=lambda item: (item[0], item[1]["id"]))
    citations = [_citation(incident)] + [_citation(asset) for _, asset in nearby[:10]]
    label = "Synthetic exercise screen" if incident["classification"] == "synthetic" else "Public geographic screen"
    claims = [_claim("derived", f"{label}: {len(nearby)} visible infrastructure records are within "
                    f"{radius:g} km of {_title(incident)}.", (row["id"] for row in citations))]
    for distance, asset in nearby[:10]:
        kind = "synthetic" if asset["classification"] == "synthetic" else "derived"
        claims.append(_claim(kind, f"{_title(asset)} is approximately {distance:,.1f} km from the visible event point.",
                             (incident["id"], asset["id"])))
    claims.append(_claim("unknown", "Proximity does not establish damage, outage, operational exposure or a dependency.",
                         (incident["id"],)))
    return _result("answered", claims, citations, data={"radius_km": radius, "event_id": incident["id"],
                   "nearby_ids": [asset["id"] for _, asset in nearby[:10]]})


def _relationships(query, named, current, rows, edges, selected):
    start, end = ("target_id", "origin_id") if "upstream" in query else ("origin_id", "target_id")
    roots = {row["id"] for row in named}
    sides = None
    for expression in _RELATION_PAIRS:
        if pair := expression.search(query):
            sides = []
            for side in pair.groups():
                candidates, ambiguous = _named(side, current, (), False)
                if not candidates or ambiguous:
                    return _abstain("No admitted evidence identifies both endpoints of that connection at the selected cutoff.")
                sides.append({row["id"] for row in candidates})
            break
    if not roots and selected in current:
        roots.add(selected)
    documented = bool(re.search(r"\b(?:documented|verified|supported|confirmed|evidence)\b", query))
    eligible = []
    for edge in edges:
        if documented and (edge.get("verification") not in {"reported", "verified"} or
                           any(rows[identifier].get("verification") not in {"reported", "verified"}
                               for identifier in edge["evidence_ids"])):
            continue
        if "dependency" in query or "depend" in query:
            relation = _attrs(edge).get("relation") or edge.get("kind") or edge.get("name", "")
            if not re.search(r"depend|suppl|connect|serves|relies|operating.effect", str(relation), re.I):
                continue
        eligible.append(edge)
    if sides:
        left, right = sides
        found = [edge for edge in eligible if (edge["origin_id"] in left and edge["target_id"] in right) or
                 (edge["origin_id"] in right and edge["target_id"] in left)]
    elif len(roots) >= 2:
        found = [edge for edge in eligible if {edge["origin_id"], edge["target_id"]} <= roots]
    elif roots and re.search(r"\b(?:upstream|downstream|depend\w*)\b", query):
        adjacency = defaultdict(list)
        for edge in eligible:
            adjacency[edge[start]].append(edge)
        found = []
        visited = set(roots)
        queue = deque(sorted(roots))
        while queue:
            for edge in adjacency[queue.popleft()]:
                found.append(edge)
                target = edge[end]
                if target not in visited:
                    visited.add(target)
                    queue.append(target)
    elif roots:
        found = [edge for edge in eligible if {edge["origin_id"], edge["target_id"]} & roots]
    else:
        return _abstain("Name an entity to trace its evidence-supported relationships.")
    if not found:
        return _abstain("No admitted evidence documents that connection at the selected cutoff.")
    claims, citations = [], []
    for edge in found[:12]:
        left, right = current[edge["origin_id"]], current[edge["target_id"]]
        kind = "synthetic" if edge["classification"] == "synthetic" else (
            "reported" if edge.get("verification") in ("reported", "verified") else "unverified")
        relation = (_attrs(edge).get("relation") or edge.get("relationship_type") or
                    edge.get("predicate") or edge.get("name") or edge.get("kind"))
        text = f"{_title(left)} → {_title(right)} ({relation or 'relationship'})."
        if kind == "unverified":
            text += " Candidate connection only."
        claims.append(_claim(kind, text, edge["evidence_ids"]))
        citations.extend(_citation(rows[ref]) for ref in edge["evidence_ids"])
    return _result("answered", claims, citations, data={"relationship_ids": [edge["id"] for edge in found[:12]]})


def _identity(query, named, events, rows, edges, selected):
    items = [row for row in named if row["id"] in {event["id"] for event in events}]
    if len(items) < 2:
        return _abstain("Name at least two visible event records to compare their identities.")
    ids = {row["id"] for row in items}
    relations = [edge for edge in edges if {edge["origin_id"], edge["target_id"]} <= ids and
                 re.search(r"same.?event|same.?as|canonical|alias|duplicate",
                           str(_attrs(edge).get("relation") or edge.get("relationship_type") or
                               edge.get("kind", "")), re.I)]
    corroboration = []
    for edge in relations:
        ids_match = {rows[source_id]["id"] for source_id in edge["evidence_ids"]
                     if rows[source_id].get("verification") in {"reported", "verified"}}
        if edge.get("verification") == "verified" and ids_match:
            corroboration.append((edge, sorted(ids_match)))
    if corroboration:
        claims, citations = [], []
        by_id = {row["id"]: row for row in items}
        for edge, references in corroboration:
            left, right = by_id[edge["origin_id"]], by_id[edge["target_id"]]
            kind = "synthetic" if edge["classification"] == "synthetic" else "reported"
            claims.append(_claim(kind, f"The scoped records explicitly link {_title(left)} and {_title(right)} "
                                 "as reports of the same event.", references))
            citations.extend(_citation(rows[ref]) for ref in references)
        return _result("answered", claims, citations)
    fingerprints = defaultdict(set)
    for row in items:
        attr = _attrs(row)
        authority = attr.get("identifier_authority")
        source_id = attr.get("canonical_event_id")
        if authority and source_id and row.get("verification") in {"reported", "verified"}:
            fingerprints[(str(authority), str(source_id), row["classification"])].add(row["id"])
    if same := next((same for same in fingerprints.values() if len(same) == len(ids)), None):
        return _result("answered", [_claim("reported", "The accessible records share the same declared "
                                             "authoritative identifier.", sorted(same))],
                       [_citation(row) for row in items])
    citations = [_citation(row) for row in items]
    return _abstain("The evidence does not establish that these records describe the same event. "
                    "Similar times or places can identify candidates for human review.", citations)


def _decimal(value):
    if type(value) not in (int, float, str) or len(str(value)) > 50:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and abs(number) <= Decimal("1e18") else None


def _measurements(current, named):
    selected = {row["id"] for row in named}
    by_subject = defaultdict(list)
    for row in current.values():
        attrs = _attrs(row)
        candidates = attrs.get("measurements") or attrs.get("assertions") or attrs.get("measurement") or ()
        if isinstance(candidates, dict):
            candidates = [candidates]
        if not isinstance(candidates, (list, tuple)):
            continue
        if row.get("verification") not in {"verified", "reported"}:
            continue
        for claim in candidates:
            if not isinstance(claim, dict):
                continue
            if claim.get("measurement", claim.get("role", claim.get("category"))) not in (
                    "actual", "observed", "reported-outcome", "reported-actual"):
                continue
            subject = claim.get("subject_id") or attrs.get("subject_id")
            metric, unit = claim.get("metric"), claim.get("unit")
            period = claim.get("period")
            if selected and subject not in selected and row["id"] not in selected:
                continue
            if not all(isinstance(item, str) and item.strip() for item in (subject, metric, unit, period)):
                continue
            low = _decimal(claim.get("lower", claim.get("value")))
            high = _decimal(claim.get("upper", claim.get("value")))
            if low is None or high is None or high < low:
                continue
            by_subject[(subject, metric, unit, period, row["classification"])].append((low, high, row))
    return by_subject


def _contradictions(current, named):
    grouped = _measurements(current, named)
    claims, citations = [], []
    for (subject, metric, unit, period, classification), values in grouped.items():
        for offset, (a, b, left) in enumerate(values):
            for c, d, right in values[offset + 1:]:
                if left["id"] == right["id"] or (b >= c and d >= a):
                    continue
                kind = "synthetic" if classification == "synthetic" else "derived"
                subject_name = _title(current[subject]) if subject in current else subject
                claims.append(_claim(kind, f"Potential contradiction: {subject_name}, {metric}, period {period}. "
                                     f"The admitted ranges {a:g}–{b:g} and {c:g}–{d:g} {unit} do not overlap.",
                                     (left["id"], right["id"])))
                citations.extend((_citation(left), _citation(right)))
                if len(claims) == 10:
                    return _result("answered", claims, citations)
    if not claims:
        return _abstain("No contradiction was established among admissible actual measurements with "
                        "the same declared subject, metric, period and unit. This is not agreement.")
    return _result("answered", claims, citations)


def _what_changed(query, records, current, events, cutoff, named, edges):
    try:
        start, label = _interval(query, cutoff)
    except ValueError as exc:
        return _abstain(str(exc))
    updates = [row for row in current.values() if row.get("supersedes") in records and
               row["classification"] == "public" and start <= stamp(row["available_at"]) <= cutoff]
    identifiers = {row["id"] for row in named}
    if identifiers and not updates:
        attached = {ref: records[ref] for edge in edges if identifiers & {edge["origin_id"], edge["target_id"]}
                    for ref in edge["evidence_ids"] if ref not in identifiers and records[ref]["kind"] == "evidence"
                    and records[ref]["classification"] == "public" and
                    start <= stamp(records[ref]["available_at"]) <= cutoff}
        if attached:
            return _summary(list(attached.values()), records, [])
        events = [row for row in events if row["id"] in identifiers]
    if not updates:
        return _recent(query + " updates", events, cutoff)
    claims, citations = [], []
    for update in sorted(updates, key=lambda row: row["available_at"], reverse=True)[:10]:
        older = records[update["supersedes"]]
        if older["classification"] != update["classification"]:
            continue
        claims.append(_claim("reported", f"Recorded correction in {label}: {_title(update)} superseded "
                             f"{_title(older)} on {_iso(stamp(update['available_at']))}. {_excerpt(update)}",
                             (update["id"], older["id"])))
        citations.extend((_citation(update), _citation(older)))
    return _result("answered", claims, citations) if claims else _recent(query + " updates", events, cutoff)


def _unknowns(named, current, selected):
    subjects = named or ([current[selected]] if selected in current else [])
    if not subjects:
        return _abstain("Name an event or entity to assess its missing timestamps, provenance or verification.")
    claims, citations = [], []
    for record in subjects[:8]:
        missing = []
        if not record.get("source_url"):
            missing.append("a publicly traceable source URL")
        if not _record_time(record, "observed_at", "effective_at", "valid_from"):
            missing.append("an observed or effective timestamp")
        if record.get("kind") in _INFRA_KINDS | {"event"} and _coordinates(record) is None:
            missing.append("validated geographic coordinates")
        if record.get("verification") not in ("verified", "reported"):
            missing.append("source verification")
        if record.get("confidence") in ("low", "unknown", None):
            missing.append("a supported confidence classification")
        declared = _attrs(record).get("unknowns") or ()
        if isinstance(declared, (tuple, list)):
            missing.extend(str(item)[:100] for item in declared[:5] if isinstance(item, str))
        text = f"{_title(record)} is missing " + ", ".join(dict.fromkeys(missing)) + "." if missing else (
            f"{_title(record)} contains the basic provenance fields. "
            "The record alone does not establish causation or intervention outcomes.")
        claims.append(_claim("unknown", text, (record["id"],)))
        citations.append(_citation(record))
    return _result("answered", claims, citations)


def _summary(items, rows, edges):
    claims, citations = [], []
    for item in items[:6]:
        subject = _citation(item)
        claims.append(_claim(subject["kind"], f"{subject['title']}: {subject['excerpt']}", (subject["id"],)))
        citations.append(subject)
        attached = []
        for edge in edges:
            if item["id"] not in {edge["origin_id"], edge["target_id"]}:
                continue
            attached.extend(identifier for identifier in edge["evidence_ids"]
                            if identifier in rows and identifier != item["id"])
        for identifier in list(dict.fromkeys(attached))[:2]:
            source = _citation(rows[identifier])
            claims.append(_claim(source["kind"], source["excerpt"], (identifier,)))
            citations.append(source)
    return _result("answered", claims, citations) | {"answer": "\n".join(claim["text"] for claim in claims)}


def _compare(items, rows, edges, *, assess_conflict=False):
    summary = _summary(items, rows, edges)
    claims = summary["claims"]
    document_ids = [reference["id"] for reference in summary["citations"]]
    classifications = []
    claims = [_claim("derived", "The cited reports cover separate claims. A contradiction requires the same "
                     "subject, period, unit and measurement basis.", document_ids), *claims] if assess_conflict else claims
    for identifier in document_ids:
        document = rows[identifier]
        measures = _attrs(document).get("measurements", ())
        if not isinstance(measures, (list, tuple)):
            continue
        for measure in measures[:4]:
            if not isinstance(measure, dict) or (amount := _decimal(measure.get("value"))) is None:
                continue
            name = measure.get("label") or measure.get("metric")
            unit = measure.get("unit")
            if not isinstance(name, str) or not isinstance(unit, str):
                continue
            classification = measure.get("classification")
            classifications.append(classification if isinstance(classification, str) else "unknown")
            comparator = {">": "more than ", ">=": "at least ", "<": "less than ", "<=": "at most "}
            claims.append(_claim(_citation(document)["kind"], f"{_title(document)} records {name}: "
                                 f"{comparator.get(str(measure.get('comparator')), '')}{amount:,f} {unit}.",
                                 (identifier,)))
    if assess_conflict and classifications and set(classifications) <= {"forecast", "appeal", "target"}:
        return _abstain("No contradiction can be established from forecast or target records alone.", summary["citations"])
    return summary | {"claims": claims, "answer": "\n".join(claim["text"] for claim in claims)}


def _terms(value):
    return {word.removesuffix("s") for word in tokenize(value) if len(word) > 2 and not word.isdecimal()}


def _attributed_detail(query, named, rows, edges):
    """Answer narrow report, duration and plan questions from admitted claims."""
    report = re.search(r"\b(?:submit\w*|notif\w*)\b", query) and re.search(
        r"\b(?:to whom|which regulator|who received|recipient)\b", query)
    elapsed = re.search(r"\b(?:elapsed time|duration|interval|how long)\b", query)
    forecast = re.search(r"\b(?:plan\w*|announc\w*|forecast\w*|propos\w*)\b", query) and not re.search(
        r"\b(?:actual|realized|measured)\b", query)
    if not (report or elapsed or forecast):
        return None
    identifiers = {row["id"] for row in named}
    attached = {ref for edge in edges if identifiers.intersection((edge["origin_id"], edge["target_id"]))
                for ref in edge["evidence_ids"]}
    text_terms = _terms(ABSOLUTE_TIME.sub("", query))
    candidates = []
    for row in rows.values():
        if (row["kind"] not in {"evidence", "document", "observation"} or row["classification"] != "public" or
                row.get("verification") not in {"reported", "verified"} or
                identifiers and row["id"] not in identifiers | attached):
            continue
        excerpt = _excerpt(row)
        if report and re.search(r"\b(?:submitt\w*|notifi\w*)\b[^.]{0,100}\bto\b", excerpt, re.I):
            score = len(text_terms & _terms(_title(row) + " " + excerpt))
            if score >= 2:
                candidates.append((score, row))
            continue
        measurements = _attrs(row).get("measurements", ())
        if not isinstance(measurements, (list, tuple)):
            continue
        for measurement in measurements:
            if not isinstance(measurement, dict) or _decimal(measurement.get("value")) is None:
                continue
            classification = measurement.get("classification")
            measured_duration = elapsed and classification == "reported" and re.search(
                r"\b(?:days?|hours?|months?|years?|minutes?)\b", str(measurement.get("unit", "")))
            planned = forecast and classification in {"forecast", "target"}
            if not (measured_duration or planned):
                continue
            signal = text_terms & _terms(str(measurement.get("label") or measurement.get("metric") or ""))
            if len(signal - {"plan", "duration", "interval", "time", "elapsed"}) >= 2:
                candidates.append((len(signal), row))
    if not candidates:
        return None
    best = max(score for score, _ in candidates)
    matches = {row["id"]: row for score, row in candidates if score == best}
    if len(matches) != 1:
        return _abstain("More than one visible report matches these details. Specify the subject or source.",
                        [_citation(row) for row in list(matches.values())[:3]])
    source = _citation(next(iter(matches.values())))
    return _result("answered", [_claim(source["kind"], source["excerpt"], (source["id"],))], [source])


def _models(snapshot, subjects):
    registry = snapshot.get("models", {})
    if isinstance(registry, list):
        registry = {record["id"]: record for record in registry
                    if isinstance(record, dict) and isinstance(record.get("id"), str)}
    if not isinstance(registry, dict):
        registry = {}
    keys = set()
    for row in subjects:
        attributes = _attrs(row)
        identifiers = (attributes.get("model_ids") or attributes.get("scenario_models") or
                       attributes.get("simulation_models") or row.get("model_ids") or ())
        if isinstance(identifiers, str):
            identifiers = [identifiers]
        if isinstance(identifiers, (list, tuple)):
            keys.update(item for item in identifiers if isinstance(item, str))
        if isinstance(attributes.get("model_id"), str):
            keys.add(attributes["model_id"])
    # The registry constrains direct model selection even when no event is attached.
    return registry, keys


def _assumption_check(identifier, fields, inputs, scenario, simulate):
    """Isolate one unstated starting condition without changing the requested run."""
    cases = {"port-congestion": ("initial_queue", "ending_queue", "vessels waiting"),
             "energy-storage-coverage": ("recharge_power", "unserved_kwh", "kWh unserved")}
    if identifier not in cases:
        return ""
    key, metric, unit = cases[identifier]
    field = next((row for row in fields if row["name"] == key), {})
    if field.get("origin") not in ("model-default", "exercise-default") or not inputs.get(key):
        return ""

    def winner(run):
        return next((r for r in run.get("options", []) if r["id"] == run.get("recommendation")), None)

    baseline = winner(scenario)
    if not baseline:
        return ""
    result = simulate(identifier, inputs | {key: 0})
    alt = winner(result.get("result", result))
    if not alt or metric not in alt["metrics"] or metric not in baseline["metrics"]:
        return ""
    return (f" Assumed {field['label'].lower()} of {inputs[key]} {field['unit']}. "
            f"The modeled choice leaves {baseline['metrics'][metric]} {unit}. "
            f"With {field['label'].lower()} set to zero and other inputs unchanged, "
            f"the model selects {alt['label']} with {alt['metrics'][metric]} {unit}.")


def _simulation(query, snapshot, named, current, selected, simulate, prior=None):
    if simulate is None:
        return _abstain("No validated simulation callback is available for this workspace.")
    if selected and selected not in current:
        return _abstain("The selected exercise is unavailable at this replay cutoff.")
    if selected and any(row["kind"] == "event" and row["id"] != selected for row in named):
        return _abstain("Select the named event before requesting a linked simulation.")
    subjects = [current[selected]] if selected else named
    registry, linked = _models(snapshot, subjects)
    admitted = set(registry) if not linked else linked
    phrase = _name_phrase(query)
    explicit = {identifier for identifier, config in registry.items()
                if _name_phrase(identifier) in phrase or (isinstance(config, dict) and
                    (label := config.get("label") or config.get("name")) and _name_phrase(label) in phrase)}
    if explicit - admitted:
        return _abstain("The requested simulation is not linked to this selected event.")
    choices = explicit & admitted if explicit else linked
    if len(choices) != 1:
        return _abstain("Select one registered simulation model linked to the current event or its constraints.")
    identifier = next(iter(choices))
    config = registry.get(identifier, {})
    schema = config.get("input_schema", {}) if isinstance(config, dict) else {}
    if not schema and isinstance(config, dict):
        schema = {item["name"]: item | {"type": "integer"} for item in config.get("inputs", ())
                  if isinstance(item, dict) and isinstance(item.get("name"), str)}
    if isinstance(schema, dict) and "properties" in schema:
        schema = schema["properties"]
    configured = next((value for row in subjects if isinstance(
        value := _attrs(row).get("scenario_inputs"), dict)), {})
    prior = prior if isinstance(prior, dict) else {}
    basis = (prior.get("inputs") or {}) if prior.get("model_id") == identifier and prior.get("event_id") == selected else {}
    interpretation = {"model_id": identifier, "event_id": selected}
    if not isinstance(schema, dict) or not schema:
        return _abstain("This model has no usable input schema.")
    try:
        changes, fields = bind_inputs(query, identifier, schema, configured, basis)
    except Clarification as exc:
        return _abstain(str(exc)) | {"interpretation": interpretation | {
            "status": "clarification-required", "fields": exc.fields, "message": str(exc)}}
    if re.search(r"\b(?:what if|change|increase|reduce|set|higher|lower)\b", query) and not changes:
        message = "Specify a named input and value from the selected model before changing its assumptions."
        return _abstain(message) | {"interpretation": interpretation | {
            "status": "clarification-required", "fields": [], "message": message}}
    inputs = {field["name"]: field["value"] for field in fields if field["value"] is not None}
    try:
        result = simulate(identifier, inputs)
    except ValueError as exc:
        return _abstain(str(exc)) | {"interpretation": interpretation | {
            "status": "clarification-required", "fields": [], "message": str(exc)}}
    if not isinstance(result, dict):
        return _abstain("The selected simulation did not return a supported result.")
    scenario = result.get("result", result)
    recommendation = scenario.get("recommendation") if isinstance(scenario, dict) else None
    chosen = None
    if isinstance(recommendation, dict):
        label = recommendation.get("label") or recommendation.get("name") or recommendation.get("id")
    elif isinstance(recommendation, str):
        chosen = next((row for row in scenario.get("options", ()) if row.get("id") == recommendation), None)
        label = chosen.get("label", recommendation) if chosen else recommendation
    else:
        label = None
    citations = [_citation(row) for row in subjects]
    if label:
        text = f"{identifier} modeled recommendation: {label}."
        text += _assumption_check(identifier, fields, inputs, scenario, simulate)
        unmet = chosen.get("metrics", {}).get("unmet_people") if chosen else None
        if identifier == "shelter-allocation" and type(unmet) is int:
            text += f" {unmet:,} modeled shelter places remain unmet."
    else:
        status = scenario.get("status", "modeled") if isinstance(scenario, dict) else "modeled"
        text = f"{identifier} returned a {status} result. Review its options and constraints in the calculation trace."
    return _result("answered", [_claim("synthetic", text, (row["id"] for row in citations))], citations,
                   calculation={"model_id": identifier, "changes": changes, "result": result,
                                "interpretation": interpretation | {"status": "resolved", "fields": fields,
                                                                     "requires_confirmation": True}})


def _ranking_view(cutoff, current):
    records = []
    for row in current.values():
        sources = _citation(row)
        records.append(sources | {"detail": sources["excerpt"], "source_id": row.get("source") or row["id"],
                                 "available_hour": 0})
    return {"observations": records, "hours": 0, "as_of": _iso(cutoff)}


def source_corpus(snapshot):
    """Expose the exact public, temporally filtered document pool to evaluation."""
    cutoff, _, current, _, _ = _visible(snapshot)
    domain = snapshot.get("domain")
    scoped = ({identifier: row for identifier, row in current.items() if row["domain"] == domain}
              if domain else current)
    return _ranking_view(cutoff, scoped)


def _retrieve(query, cutoff, current, ranker, named, retrieval_mode):
    query = _WORLD_FOLLOW_UP.sub("", ABSOLUTE_TIME.sub("", query))
    view = _ranking_view(cutoff, current)
    if not view["observations"]:
        return _abstain("No source documents are available at this cutoff.")
    ranks = ranked_evidence(view, query, ranker=ranker, mode=retrieval_mode if ranker else "lexical")
    admitted = ranked_evidence(view, query, mode="lexical")
    lex_ids = {item["record"]["id"]: item for item in admitted["candidates"]}
    labels = {row["id"] for row in named}
    subject_terms = set.union(*(set(tokenize(_title(row))) for row in named)) if named else set()
    terms = set(tokenize(query)) - subject_terms
    minimum = min(4, max(1, (len(terms) + 1) // 2))
    actual_requested = bool(re.search(r"\b(?:actual|realized|measured)\b", query))
    picked = []
    for row in ranks["candidates"]:
        source = row["record"]
        hits = lex_ids.get(source["id"])
        if not hits or len(set(hits["matched_terms"]) & terms) < minimum:
            continue
        if labels and source["id"] not in labels and not (
                subject_terms & set(tokenize(source["title"] + " " + source["detail"]))):
            continue
        if actual_requested:
            measurements = _attrs(current[source["id"]]).get("measurements", ())
            if isinstance(measurements, (list, tuple)) and measurements and all(
                isinstance(item, dict) and item.get("classification") in {"forecast", "target", "appeal"}
                for item in measurements
            ):
                continue
        picked.append(source)
    identifying_individuals = re.search(r"\b(?:which|name|identify|list)\b.*\bindividual\b", query)
    if identifying_individuals and picked and all(re.search(r"\b(?:no individual|aggregate level)\b", row["detail"], re.I)
                                                  for row in picked):
        result = _abstain("The visible sources do not identify individuals for this question.", picked[:3])
    elif not picked:
        result = _abstain("No visible source directly supports that question at this cutoff.")
    else:
        result = _result("retrieved", [_claim(row["kind"], row["detail"], (row["id"],)) for row in picked[:3]], picked[:3])
    suggestions = [item["record"] | {"query_similarity": item.get("similarity")} for item in ranks["candidates"]
                   if item.get("similarity") is not None and item["similarity"] >= 0.35
                   and item["record"]["id"] not in {row["id"] for row in picked[:3]}]
    return result | {"retrieval_mode": ranks["mode"], "semantic_suggestions": suggestions[:3]}


def analyze_world(snapshot, question, *, ranker=None, previous=None, at_cutoff=None, simulate=None,
                  retrieval_mode="hybrid"):
    """Analyze a single read-only turn against one public world snapshot.

    A trusted historical callback may replace it with an earlier snapshot. All
    relationship, calculation and retrieval paths consume only admitted evidence.
    """
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= MAX_QUESTION:
        raise ValueError(f"Enter an investigation question of 1 to {MAX_QUESTION} characters.")
    query = question.casefold().strip()
    cutoff = stamp(snapshot["cutoff"])
    available_domains = snapshot.get("domains", ()) or ()
    domain_ids = (sorted(available_domains) if isinstance(available_domains, dict) else sorted(
        str(row.get("id", "")) if isinstance(row, dict) else str(row) for row in available_domains))
    scope = {"cutoff": _iso(cutoff), "domains": domain_ids, "domain": snapshot.get("domain"),
             "selected_event_id": snapshot.get("selected_event_id"), "region": snapshot.get("region"),
             "location_id": snapshot.get("location_id"), "selected_entity_id": snapshot.get("selected_entity_id"),
             "selected_source_id": snapshot.get("selected_source_id")}
    key = sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()[:24]
    notes = []
    names = []
    result = None
    previous = previous if isinstance(previous, dict) else {}
    contextual = bool(previous.get("format") == THREAD_FORMAT and previous.get("scope_key") == key
                      and (FOLLOW_UP.search(query) or _WORLD_FOLLOW_UP.search(query) or
                           previous.get("focus") == "scenario" and _SCENARIO_FOLLOW_UP.search(query))
                      and not _FRESH.search(query))
    if previous and previous.get("scope_key") != key:
        notes.append("The selected world scope changed. This turn starts a fresh investigation.")
    if _guard(query):
        result = _abstain("This workspace supports public civilian intelligence and humanitarian logistics.")
    if result is None:
        try:
            earlier = _cutoff_query(query)
            if earlier is None and contextual and previous.get("analysis_cutoff"):
                earlier = stamp(previous["analysis_cutoff"])
        except ValueError as exc:
            result = _abstain(str(exc))
            earlier = None
        if earlier is not None and earlier > cutoff:
            result = _abstain("That time exceeds the selected replay cutoff. Select a later snapshot before asking again.")
        elif earlier is not None and earlier < cutoff:
            if at_cutoff is None:
                result = _abstain("Choose the earlier UTC replay cutoff before retrieving its source evidence.")
            else:
                historical = at_cutoff(_iso(earlier))
                if stamp(historical["cutoff"]) != earlier:
                    raise ValueError("The returned historical snapshot failed time validation.")
                snapshot = historical | {"domain": scope["domain"], "selected_event_id": scope["selected_event_id"],
                                         "models": snapshot.get("models", {})}
                scope["cutoff"] = _iso(earlier)
                notes.append(f"Analysis uses the requested {scope['cutoff']} snapshot.")
    focus = "evidence"
    if result is None:
        cutoff, rows, current, events, edges = _visible(snapshot)
        selected = snapshot.get("selected_event_id")
        prior = previous.get("entity_ids", ()) if contextual else ()
        selections = [scope.get("selected_source_id"), scope.get("selected_entity_id"), scope.get("location_id"), selected]
        implied = [current[identifier] for identifier in dict.fromkeys(selections) if identifier in current]
        prior_scenario = (previous.get("scenario")
                          if contextual and previous.get("analysis_cutoff") == scope["cutoff"] else None)
        scoped_domain = snapshot.get("domain")
        direct = ({identifier: row for identifier, row in current.items() if row["domain"] == scoped_domain}
                  if scoped_domain else current)
        names, ambiguous = _named(query, direct, prior, contextual)
        if ambiguous:
            message = "; ".join(f"{label}: {', '.join(options)}" for label, options in ambiguous[:3])
            result = _abstain("Several visible entities match. Specify the intended entity. " + message)
        elif re.match(r"^(?:simulate|what if|what changes if)\b", query):
            focus = "scenario"
            result = _simulation(query, snapshot, names, current, selected, simulate, prior_scenario)
        elif re.search(r"\b(?:same event|same incident|same hazard|same report|duplicate reports?)\b", query):
            focus = "correlation"
            result = _identity(query, names, events, rows, edges, selected)
        elif re.search(r"\b(?:contradict\w*|disagree\w*|conflict\w*)\b", query):
            focus = "contradiction"
            result = _contradictions(current, names or implied)
            if result["status"] == "abstained" and len(names) >= 2:
                result = _compare(names, rows, edges, assess_conflict=True)
        elif len(names) >= 2 and re.search(r"\b(?:compare|measurements?|magnitudes?|different reported)\b", query):
            focus = "comparison"
            result = _compare(names, rows, edges)
        elif "overlap" in query and _EVENT_WORDS.search(query):
            focus = "overlap"
            result = _overlap(query, events, cutoff)
        elif re.search(r"\b(?:changed|updated|updates)\b", query) and ("24 hours" in query or _LOOKBACK.search(query)):
            focus = "changes"
            result = _what_changed(query, rows, current, events, cutoff, names, edges)
        elif re.search(r"\b(?:today|latest|recent|past|last)\b", query) and (
            _EVENT_WORDS.search(query) or _LOOKBACK.search(query) or "happened today" in query
        ):
            focus = "timeline"
            result = _recent(query, events, cutoff)
        elif re.search(r"\b(?:connection|dependencies|dependency|upstream|downstream|relationships?|linked)\b", query):
            focus = "relationship"
            result = _relationships(query, names or implied, current, rows, edges, selected)
        elif re.search(r"\b(?:within|nearby|close to|near|radius|nearest|affected)\b", query) and re.search(
                r"\b(?:infrastructure|sites?|facilities|assets?|ports?|roads?|plants?|stations?|shelters?|hospitals?)\b", query):
            focus = "geography"
            result = _nearby(query, names, current, events, selected)
        elif re.search(r"\b(?:information (?:is )?missing|unknown|missing information|uncertainty|unverified)\b", query):
            focus = "unknowns"
            result = _unknowns(names or implied, current, selected)
        elif INTENT.search(query) or (
            selected in current and _attrs(current[selected]).get("scenario_models") and (
                re.search(r"^(?:if|with|given|run|set|calculate|compare)\b", query) or
                contextual and previous.get("focus") == "scenario"
            )
        ):
            focus = "scenario"
            result = _simulation(query, snapshot, names, current, selected, simulate, prior_scenario)
        elif re.search(r"\bwhat would change\b.*\bassessment\b", query):
            focus = "assessment"
            result = _unknowns(names, current, selected)
        elif re.search(r"\b(?:what happened|summari[sz]e|tell me about|what does this source say)\b", query) and (names or implied):
            focus = "summary"
            result = _summary(names or implied[:1], rows, edges)
        else:
            result = _attributed_detail(query, names, current if names else direct, edges) or _retrieve(
                query, cutoff, direct, ranker, names, retrieval_mode)
    claims = result["claims"]
    result.update(format=FORMAT, mode="deterministic-evidence",
                  scope=scope, confidence="insufficient" if result["status"] == "abstained" else
                  "calculated-under-assumptions" if result["calculation"] else
                  "matching-source" if result["status"] == "retrieved" else "source-bounded",
                  unknowns=[claim["text"] for claim in claims if claim["kind"] == "unknown"],
                  next_investigation="Check a dated source, change the replay cutoff, or trace a documented relationship.",
                  entities=[{"id": row["id"], "kind": row.get("kind"), "name": _title(row)} for row in names[:10]],
                  notes=notes)
    result["context_state"] = {"schema": "atlas.analyst.context.v1", "format": THREAD_FORMAT,
                               "scope_key": key, "analysis_cutoff": scope["cutoff"],
                               "entity_ids": [row["id"] for row in names[:6]], "focus": focus}
    calculation = result.get("calculation")
    if calculation and (interpretation := calculation.get("interpretation")):
        result["context_state"]["scenario"] = {
            "model_id": interpretation["model_id"], "event_id": interpretation["event_id"],
            "inputs": {row["name"]: row["value"] for row in interpretation["fields"]
                       if row["origin"] in {"explicit", "derived", "prior"}},
        }
    elif focus == "scenario" and contextual and previous.get("analysis_cutoff") == scope["cutoff"]:
        result["context_state"]["scenario"] = previous.get("scenario")
    return result
