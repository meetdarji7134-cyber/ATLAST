"""Explain evidence associations without inferring operational or causal links."""

from datetime import datetime, timezone
from itertools import combinations
import re
from uuid import uuid4

from evidence import digest
from store import StoreError

TOPICS = {
    "earthquake": re.compile(r"earthquake|mainshock|aftershock|hualien|seismic", re.I),
    "freight": re.compile(r"suez|panama|shipping lane|freight|rerout", re.I),
    "inventory": re.compile(r"inventory|stock on hand|wafer scrap", re.I),
    "recovery": re.compile(r"production recovery|resum|tool recovery|restart", re.I),
}


def candidates(view):
    """Require a source-backed signal or an explicitly declared common topic."""
    case_id, site_id = view["case"]["id"], view["site"]["id"]
    known = [row for row in view["observations"] if row.get("active", True) and not row["synthetic"]]
    results = []
    for a, b in combinations(known[:100], 2):
        if a["source_id"] == b["source_id"]:
            continue
        ids = {a["id"], b["id"]}
        terms = []
        basis = "shared_topic"
        if ids == {"usgs-report", "tsmc-call"} and (
                case_id == "taiwan-2024" or view["case"].get("template_id") == "taiwan-2024"):
            basis = "documented_event_reference"
            explanation = ("USGS documents the Taiwan earthquake. TSMC’s filing-era earnings call "
                           "discusses its own tool recovery after the earthquake.")
        elif a.get("event_id") and a["event_id"] == b.get("event_id"):
            basis = "explicit_event_identifier"
            explanation = "Both source records carry the same declared event identifier."
        else:
            terms = [name for name, pattern in TOPICS.items() if
                     all(pattern.search(row["title"] + " " + row["detail"]) for row in (a, b))]
            if not terms:
                continue
            explanation = "Shared subject in both records: " + ", ".join(terms) + "."
        pair = sorted((record["id"], record["content_digest"]) for record in (a, b))
        results.append({
            "id": digest([case_id, site_id, pair])[:28], "method": basis, "topics": terms,
            "confidence": "documented relevance" if basis != "shared_topic" else "candidate relevance",
            "explanation": explanation, "unknown": "Causation and supplier-level impact remain unverified.",
            "evidence": [{"id": row["id"], "title": row["title"], "url": row.get("url"),
                          "available_at": row.get("available_at"), "content_digest": row["content_digest"]}
                         for row in (a, b)],
        })
    return results


def view_reviews(store, view):
    """Return only reviews of currently visible associations, newest first."""
    with store._transaction() as db:
        records = db.execute(
            """SELECT id, candidate_id, available_hour, status, reason, supersedes_id
               FROM correlation_reviews WHERE case_id=? AND site_id=? AND available_hour<=?
               ORDER BY available_hour DESC, seq DESC""",
            (view["case"]["id"], view["site"]["id"], view["hours"]),
        ).fetchall()
    history = {}
    for record in records:
        history.setdefault(record["candidate_id"], []).append(dict(record))
    return [item | {"reviews": history.get(item["id"], [])} for item in candidates(view)]


def review(store, case_id, site_id, hours, candidate_id, role, request_id, status, reason):
    reason = store._validate_action(hours, role, "reviewer", request_id, reason)
    if status not in ("confirmed_relevance", "rejected_relevance"):
        raise StoreError(400, "Choose a relevance verdict.")
    signature = digest([case_id, site_id, hours, candidate_id, status, reason])
    with store._transaction(write=True) as db:
        state = store._context(db, case_id, hours, site_id)
        if candidate_id not in {item["id"] for item in candidates(state)}:
            raise StoreError(404, "This association is not available in the current case and replay.")
        existing = db.execute("SELECT id, request_digest FROM correlation_reviews WHERE case_id=? AND request_id=?",
                              (case_id, request_id)).fetchone()
        if existing:
            if existing["request_digest"] == signature:
                return existing["id"]
            raise StoreError(409, "This correlation review request has already been used.")
        previous = db.execute(
            """SELECT id, available_hour FROM correlation_reviews WHERE case_id=? AND site_id=? AND candidate_id=?
               ORDER BY available_hour DESC, seq DESC LIMIT 1""",
            (case_id, site_id, candidate_id),
        ).fetchone()
        if previous and previous["available_hour"] > hours:
            raise StoreError(409, "Cannot rewrite a later association review.")
        event = uuid4().hex
        db.execute(
            """INSERT INTO correlation_reviews
                (id,case_id,site_id,candidate_id,available_hour,recorded_at,request_id,request_digest,
                 status,reason,supersedes_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (event, case_id, site_id, candidate_id, hours,
             datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), request_id, signature,
             status, reason, previous["id"] if previous else None),
        )
        return event
