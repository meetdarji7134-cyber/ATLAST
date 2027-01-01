"""Offline exercise. Availability hours model injections, not observed publication times."""
from datetime import datetime, timedelta
from copy import deepcopy
from hashlib import sha256
import json

ORIGIN = datetime.fromisoformat("2024-04-03T07:58:12+08:00")
RECORDS = (
    dict(available_hour=0, kind="synthetic", title="Exercise alert • Hualien",
         detail="Simulated initial report of shaking in eastern Taiwan. No facility outage confirmed. USGS origin linked for retrospective context only.",
         url="https://earthquake.usgs.gov/earthquakes/eventpage/us7000m9g4/origin/detail"),
    dict(available_hour=24, kind="observed", title="USGS • April 3 report",
         detail="USGS described a magnitude 7.4 mainshock near Hualien and a magnitude 6.4 aftershock. Neither confirms supplier downtime.",
         url="https://www.usgs.gov/news/featured-story/strong-quake-and-aftershocks-rattle-eastern-taiwan"),
    dict(available_hour=384, kind="reported", title="TSMC • April 18 call, p. 5",
         detail="TSMC reported over 70% tool recovery within ten hours and full recovery by day three. This does not establish the status of the fictional supplier.",
         url="https://investor.tsmc.com/schinese/encrypt/files/encrypt_file/reports/2024-04/"
             "34ff75e23e53246302ce3a8d90d0423c57c6b120/TSMC%201Q24%20Transcript.pdf#page=5"),
)


def valid_coordinates(coords):
    """Check GeoJSON longitude and latitude without replacing missing values with zero."""
    return (isinstance(coords, (tuple, list)) and len(coords) >= 2 and
            all(type(x) in (int, float) and -bound <= x <= bound
                for x, bound in zip(coords, (180, 90))))


PUBLIC_STREAM = {"exercise", "usgs", "tsmc"}
DERIVED_FIELDS = {"content_digest", "source_name", "active", "digest_scope"}
EVIDENCE_GROUPS = ("supporting", "context", "superseded")


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical_json(value).encode("utf-8")).hexdigest()


def verify_observations(records):
    for row in records:
        if row["version"] not in {"fixture-v1", "atlas-public-v1"}:
            raise ValueError("Unsupported evidence version.")
        if row["content_digest"] != digest({key: value for key, value in row.items()
                                           if key not in DERIVED_FIELDS}):
            raise ValueError("Evidence integrity check failed.")


def capture_records(records, critical_ids):
    """Capture the records and their role at the original proposal cutoff."""
    selected = set(critical_ids)
    superseded = {row["supersedes"] for row in records}
    result = []
    for row in records:
        group = "superseded" if row["id"] in superseded else (
            "supporting" if row["id"] in selected else "context")
        result.append({
            "group": group,
            "record": {key: value for key, value in row.items() if key != "active"},
        })
    return result


def legacy_replay(hours=0, *, state=None):
    """Project the legacy stream contract from the authoritative state when available."""
    if type(hours) is not int or not 0 <= hours <= 8760:
        raise ValueError("Use an integer from 0 through 8760 for elapsed hours.")
    fields = ("available_hour", "kind", "title", "detail", "url")
    rows = RECORDS if state is None else [row for row in state["observations"]
                                         if row["source_id"] in PUBLIC_STREAM]
    public = [deepcopy({key: row[key] for key in fields}) for row in rows
              if row["available_hour"] <= hours]
    stale = bool(public) and hours - max(row["available_hour"] for row in public) > 12
    warning = "Evidence over 12 hours old. Verify before acting. " if stale else ""
    pairs = [("Taiwan", "Fab A"), ("Fab A", "Chip X"), ("Chip X", "Order 17")]
    if state is not None:
        pairs = [("Taiwan", state["site"]["name"])] + [
            (row["source_name"], row["target_name"]) for row in state["relationships"]]
    result = dict(hours=hours, as_of=(ORIGIN + timedelta(hours=hours)).isoformat(),
                  status="stale" if stale else "fresh", evidence=public,
                  links=[dict(source=a, target=b, kind="synthetic") for a, b in pairs],
                  warning=warning + "Simulated timing and business links. No verified supplier outage.")
    if state is not None:
        result.update(records=state["observations"], approval=state["approval"])
    return result
