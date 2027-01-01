"""Cutoff-scoped geospatial projection of the authoritative ATLAS case view."""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
import json
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

from sources import coordinate_pair, disclosure_records, record_digest, stamp

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "geo"
EARTH_RADIUS_KM = 6371.0088
SCREENING_RADII_KM = (50, 100, 200, 300)
TAIWAN_CASE = "taiwan-2024"


@lru_cache(maxsize=4)
def _fixture(filename):
    return json.loads((FIXTURES / filename).read_text(encoding="utf-8"))


def great_circle_km(a, b):
    """Shortest spherical distance using GeoJSON order and the mean Earth radius."""
    if not coordinate_pair(a) or not coordinate_pair(b):
        raise ValueError("Distance requires finite longitude/latitude in range.")
    left_lon, left_lat = map(radians, a[:2])
    right_lon, right_lat = map(radians, b[:2])
    chord = sin((right_lat - left_lat) / 2) ** 2
    chord += cos(left_lat) * cos(right_lat) * sin((right_lon - left_lon) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(min(1, max(0, chord))))


def _visible(observations):
    return {item["id"]: item for item in observations if item.get("active", True)}


def _case_incident(observations: dict, cutoff: datetime):
    report = observations.get("usgs-report")
    if not report:
        return None
    catalog = _fixture("usgs-hualien-origins.json")
    fields = ("id", "updated_ms", "longitude", "latitude", "magnitude", "depth_km",
              "effective_at", "contributor")
    candidates = [
        origin for origin in catalog["versions"]
        if stamp(origin["known_after"]) <= cutoff and
        coordinate_pair((origin["longitude"], origin["latitude"])) and
        record_digest({field: origin[field] for field in fields}) == origin["source_digest"]
    ]
    if not candidates:
        return None
    origin = candidates[-1]
    return {
        "id": catalog["original_record_id"], "name": "Hualien mainshock",
        "latitude": origin["latitude"], "longitude": origin["longitude"],
        "magnitude": 7.4, "magnitude_source": "USGS April 3 feature report",
        "origin_solution_magnitude": origin["magnitude"], "origin_solution_depth_km": origin["depth_km"],
        "effective_at": origin["effective_at"], "origin_version_at": origin["document_version"],
        "origin_revision_kind": origin["revision_kind"],
        "origin_contributor": {"at": "USGS catalog contributor AT", "us": "USGS NEIC"}[origin["contributor"]],
        "origin_digest": origin["source_digest"], "source_url": catalog["source_url"],
        "report_source_url": report["url"], "evidence_id": report["id"],
        "classification": "observed public report and attributed origin solution", "synthetic": False,
    }


def _locations(view, cutoff, incident, radius):
    facility_ids = {site["id"] for site in view.get("sites", [])}
    registry = _fixture("facility-registry.json")
    allocated = []
    for stored in registry["locations"]:
        site_id = stored.get("site_id")
        if site_id and site_id not in facility_ids:
            continue
        known = stored.get("known_after")
        if known and stamp(known) > cutoff:
            continue
        item = dict(stored)
        item["source_digest"] = record_digest(stored)
        if item["kind"] == "public":
            item["source_url"] = registry["public_filing"]
            item["coordinate_source"] = registry["coordinate_source"]
        elif item["kind"] == "alternative" and "fab-a" not in facility_ids:
            continue
        if incident and item["kind"] in ("facility", "public"):
            distance = great_circle_km(
                (incident["longitude"], incident["latitude"]),
                (item["longitude"], item["latitude"]),
            )
            item["distance_km"] = round(distance, 1)
            item["within_screening_radius"] = distance <= radius
        else:
            item["distance_km"] = None
            item["within_screening_radius"] = None
        allocated.append(item)
    return allocated


def _paths(locations, selected_site):
    if selected_site != "fab-a":
        return []
    ids = {item["id"] for item in locations}
    if selected_site not in ids:
        return []
    return [{"from": item["id"], "to": selected_site,
             "name": item["name"], "status": "Fictional scenario route", "synthetic": True}
            for item in locations if item["kind"] == "alternative"]


def _uses_taiwan_template(view):
    case = view["case"]
    return case["id"] == TAIWAN_CASE or case.get("template_id") == TAIWAN_CASE


def public_evidence(view):
    """Return company-reported public evidence for this case and cutoff.

    Kept separate from critical inputs and fictional company relationships.
    """
    observations = _visible(view.get("observations", []))
    cutoff = stamp(view["as_of"])
    # The exercise discloses this filing alongside the TSMC report. Archived
    # SEC submissions independently confirms same-day filing acceptance.
    if not _uses_taiwan_template(view) or "tsmc-call" not in observations:
        return []
    sec = _fixture("sec-tsmc-companyfacts-slice.json")
    snapshot = sec["snapshot"]
    acceptance = snapshot["acceptance"]
    if (record_digest(acceptance) != snapshot["acceptance_record_digest"] or
            record_digest({key: sec[key] for key in ("cik", "entityName", "facts")}) != snapshot["fact_slice_digest"] or
            stamp(acceptance["acceptanceDateTime"]) > cutoff):
        return []
    result = disclosure_records(sec, ingested_at=snapshot["retrieved_at"])
    return [
        dict(record, id="sec-tsmc-fy23-revenue", title="TSMC FY2023 revenue in Form 20-F",
             detail=f"TSMC reported FY2023 consolidated revenue of {record['value']:,} {record['unit']}.",
             kind="reported", active=True, available_hour=observations["tsmc-call"]["available_hour"],
             known_after=acceptance["acceptanceDateTime"],
             accepted_at=acceptance["acceptanceDateTime"],
             acceptance_source=snapshot["acceptance_source"],
             acceptance_record_digest=snapshot["acceptance_record_digest"],
             exercise_available_at=observations["tsmc-call"]["available_at"],
             source_url=("https://www.sec.gov/Archives/edgar/data/1046179/"
                         "000119312524099840/d592628d20f.htm"))
        for record in result["records"] if record["document_version"] == acceptance["accessionNumber"]
    ]


def geography_data(view, plan=None, radius_km=100):
    """Expose only records permitted by the supplied case and exercise cutoff."""
    if type(radius_km) is not int or radius_km not in SCREENING_RADII_KM:
        raise ValueError("Choose a supported screening radius.")
    cutoff = stamp(view["as_of"])
    case = view["case"]["id"]
    selected_site = view["site"]["id"]
    taiwan = _uses_taiwan_template(view)
    active = _visible(view.get("observations", []))
    incident = _case_incident(active, cutoff) if taiwan else None
    locations = _locations(view, cutoff, incident, radius_km) if taiwan else []
    disclosures = public_evidence(view) if taiwan else []
    return {
        "format": "atlas.geography.v1", "case": case, "hours": view["hours"], "as_of": view["as_of"],
        "selected_site": selected_site, "incident": incident, "locations": locations,
        "paths": _paths(locations, selected_site),
        "disclosures": disclosures,
        "dependencies": view.get("relationships", []),
        "radius_km": radius_km,
        "dependence_note": "Spherical epicenter distance screens proximity. It does not estimate damage or verify downtime.",
        "finance": {key: plan[key] for key in ("order", "baseline", "cost", "savings", "days", "stock", "capacity")}
                   if plan else None,
        "source_health": [{"name": row.get("name", row.get("id", "Source")), "state": row["state"]}
                          for row in view.get("sources", [])],
    }
