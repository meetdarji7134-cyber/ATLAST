"""Bounded adapters for public seismic events and EDGAR structured facts.

The case replay never fetches a network resource. The optional CLI normalizes
public source records into a separately saved JSON snapshot for review.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

USGS_FEED = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
LIMIT = 16 * 1024 * 1024
SEC_METRICS = {
    "ifrs-full": ("Revenue", "ProfitLoss", "Assets", "CashAndCashEquivalents"),
    "us-gaap": ("RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss",
                "Assets", "CashAndCashEquivalentsAtCarryingValue"),
}
UTC = timezone.utc


def _utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def stamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Timestamp must include a UTC offset.")
    converted = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if converted.tzinfo is None:
        raise ValueError("Timestamp must include a UTC offset.")
    return converted.astimezone(UTC)


def milliseconds(value: int) -> str:
    if type(value) is not int:
        raise ValueError("Invalid USGS epoch milliseconds.")
    try:
        instant = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=value)
        return instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except OverflowError as error:
        raise ValueError("Invalid USGS epoch milliseconds.") from error


def record_digest(record) -> str:
    packed = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(packed.encode()).hexdigest()


def coordinate_pair(value) -> bool:
    """Accept finite GeoJSON lon/lat including either axis at zero."""
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return False
    return all(type(axis) in (int, float) and -bound <= axis <= bound
               for axis, bound in zip(value, (180, 90)))


def _finite(value) -> bool:
    return type(value) in (int, float) and abs(value) <= 10**18


def _result(provider, records, rejected, *, network, known_at, source_version=None):
    state = "partial" if records and rejected else "invalid" if rejected else "healthy" if records else "missing"
    return {"provider": provider, "state": state, "checked_at": known_at,
            "mode": "live" if network else "offline", "source_version": source_version,
            "records": records, "rejected": rejected}


def earthquake_records(payload, *, ingested_at: str, network=False):
    """Normalize a USGS GeoJSON summary or detail response without guessing values."""
    known_at = _utc(stamp(ingested_at))
    if not isinstance(payload, dict):
        raise ValueError("USGS response must be an object.")
    features = payload.get("features") if payload.get("type") == "FeatureCollection" else         [payload] if payload.get("type") == "Feature" else None
    if not isinstance(features, list):
        raise ValueError("USGS response must be a GeoJSON feature or feature collection.")
    result, rejected, versions = [], [], set()
    fetched_at = stamp(known_at)
    for index, feature in enumerate(features):
        try:
            record = _earthquake(feature, known_at)
        except (KeyError, TypeError, ValueError) as error:
            rejected.append({"index": index, "reason": str(error)})
            continue
        identity = record["original_record_id"], record["document_version"]
        if identity in versions:
            rejected.append({"index": index, "reason": "Repeated source ID and revision."})
            continue
        versions.add(identity)
        result.append(record)
    metadata = payload.get("metadata")
    edition = metadata.get("generated") if isinstance(metadata, dict) else None
    version = milliseconds(edition) if type(edition) is int else None
    if network and version and stamp(version) > fetched_at:
        raise ValueError("USGS feed generation cannot follow ingestion.")
    response = _result("usgs", result, rejected, network=network, known_at=known_at, source_version=version)
    stale = bool(version and fetched_at - stamp(version) > timedelta(hours=2))
    response["freshness"] = ("stale" if stale else "current" if version else "unknown") if network else "snapshot"
    if stale and network and result:
        # Keep row-quality findings even when feed freshness takes precedence.
        response["quality"] = response["state"]
        response["state"] = "stale"
    return response


def _earthquake(feature, known_at):
    if not isinstance(feature, dict) or feature.get("type") != "Feature":
        raise ValueError("This entry is not a GeoJSON feature.")
    event_id = feature.get("id")
    if not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9]{3,64}", event_id):
        raise ValueError("Missing or invalid USGS original record identifier.")
    geometry, properties = feature.get("geometry"), feature.get("properties")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise ValueError("Expected Point geometry.")
    coordinates = geometry.get("coordinates")
    if not coordinate_pair(coordinates):
        raise ValueError("Missing or out-of-range longitude or latitude.")
    if not isinstance(properties, dict) or properties.get("type") != "earthquake":
        raise ValueError("Not a classified earthquake.")
    magnitude = properties.get("mag")
    if magnitude is not None and (not _finite(magnitude) or not -3 <= magnitude <= 12):
        raise ValueError("Magnitude is outside the supported range.")
    depth = coordinates[2] if len(coordinates) > 2 else None
    if depth is not None and (not _finite(depth) or not -20 <= depth <= 1000):
        raise ValueError("Depth is outside the supported range in kilometers.")
    effective = milliseconds(properties.get("time"))
    revision = milliseconds(properties.get("updated"))
    if stamp(revision) < stamp(effective):
        raise ValueError("USGS revision predates the origin.")
    if stamp(revision) > stamp(known_at):
        raise ValueError("USGS revision follows the ingestion time.")
    place = properties.get("place")
    if not isinstance(place, str) or not place.strip() or len(place) > 400:
        place = None
    source = {"id": event_id, "geometry": {"type": "Point", "coordinates": coordinates},
              "properties": {key: properties.get(key) for key in
                             ("mag", "place", "time", "updated", "type", "status", "magType")}}
    return {
        "source_id": "usgs", "source_url": f"https://earthquake.usgs.gov/earthquakes/eventpage/{event_id}",
        "original_record_id": event_id, "document_version": revision,
        "effective_at": effective, "published_at": None, "ingested_at": known_at,
        "exercise_available_at": None, "source_digest": record_digest(source),
        "digest_scope": "USGS feature fields used by this adapter",
        "license": "USGS factual event data, public domain in the U.S.",
        "transformations": ["Epoch milliseconds converted to UTC", "Validated GeoJSON order: longitude, latitude, depth"],
        "validation": "accepted", "synthetic": False, "classification": "observed",
        "longitude": coordinates[0], "latitude": coordinates[1], "depth_km": depth,
        "magnitude": magnitude, "magnitude_type": properties.get("magType"), "place": place,
    }


def disclosure_records(payload, *, ingested_at: str, as_of: str | None = None, network=False):
    """Normalize selected SEC XBRL numerical facts and retain each filing version."""
    known_at = _utc(stamp(ingested_at))
    cutoff = stamp(as_of) if as_of else None
    if not isinstance(payload, dict) or not isinstance(payload.get("facts"), dict):
        raise ValueError("Expected the SEC companyfacts object.")
    cik = str(payload.get("cik", ""))
    entity = payload.get("entityName")
    if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0 or not isinstance(entity, str) or not entity.strip():
        raise ValueError("Missing SEC company identifier or entity name.")
    records, rejected, ids = [], [], set()
    for namespace, concepts in SEC_METRICS.items():
        table = payload["facts"].get(namespace, {})
        if not isinstance(table, dict):
            rejected.append({"index": namespace, "reason": "Taxonomy must be an object."})
            continue
        for concept in concepts:
            if concept not in table:
                continue
            definition = table[concept]
            units = definition.get("units") if isinstance(definition, dict) else None
            if not isinstance(units, dict):
                rejected.append({"index": concept, "reason": "Missing units."})
                continue
            for unit, values in units.items():
                if not re.fullmatch(r"[A-Z]{3}", unit) or not isinstance(values, list):
                    rejected.append({"index": concept, "reason": "Expected ISO-style currency units."})
                    continue
                for fact in values:
                    try:
                        record = _disclosure(cik, entity, namespace, concept, unit, fact, known_at)
                        if cutoff and stamp(record["known_after"]) > cutoff:
                            continue
                        identity = record["original_record_id"]
                        if identity not in ids:
                            records.append(record)
                            ids.add(identity)
                    except (KeyError, TypeError, ValueError, OverflowError) as error:
                        rejected.append({"index": concept, "reason": str(error)})
    records.sort(key=lambda row: (row["publication_date"], row["original_record_id"]))
    return _result("sec-edgar", records, rejected, network=network, known_at=known_at)


def _disclosure(cik, entity, namespace, concept, unit, fact, known_at):
    if not isinstance(fact, dict):
        raise ValueError("Invalid SEC fact.")
    val, accession = fact.get("val"), fact.get("accn")
    if not _finite(val) or not isinstance(accession, str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
        raise ValueError("Invalid value or accession number.")
    start, end, filed = fact.get("start"), fact.get("end"), fact.get("filed")
    if not isinstance(end, str) or not isinstance(filed, str):
        raise ValueError("SEC period end and filing date are required.")
    end_date, filed_date = date.fromisoformat(end), date.fromisoformat(filed)
    if filed_date > stamp(known_at).date():
        raise ValueError("SEC filing date follows the ingestion time.")
    if filed_date < end_date or (start is not None and (not isinstance(start, str) or date.fromisoformat(start) > end_date)):
        raise ValueError("Inconsistent SEC period and filing dates.")
    form = fact.get("form")
    if not isinstance(form, str) or not re.fullmatch(r"[A-Z0-9/-]{1,16}", form):
        raise ValueError("Invalid SEC form.")
    # Companyfacts exposes a date, not an intraday publication timestamp. The
    # following UTC day at 05:00 is after midnight US Eastern in standard or DST.
    known_after = _utc(datetime.combine(filed_date + timedelta(days=1), time(5), tzinfo=UTC))
    provider_fields = {key: fact.get(key) for key in ("accn", "form", "filed", "start", "end", "val")}
    source = {"cik": cik.zfill(10), "namespace": namespace, "concept": concept,
              "unit": unit, "fact": provider_fields}
    digest = record_digest(source)
    return {
        "source_id": "sec-edgar", "source_url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.html",
        "original_record_id": f"{accession}:{namespace}:{concept}:{unit}:{digest[:16]}",
        "document_version": accession, "effective_at": end, "period_start": start, "period_end": end,
        "published_at": None, "publication_date": filed, "known_after": known_after,
        "ingested_at": known_at, "exercise_available_at": None, "source_digest": digest,
        "digest_scope": "SEC fact fields used by this adapter",
        "license": "Factual filing metadata and numbers; underlying issuer documents not redistributed",
        "transformations": ["Read selected SEC XBRL facts without unit conversion", "Preserved accession and filing date"],
        "validation": "accepted", "synthetic": False, "classification": "company-reported",
        "company_id": f"sec:{cik.zfill(10)}", "company_name": entity, "form": form,
        "taxonomy": namespace, "concept": concept, "unit": unit, "value": val,
    }


class FixedOrigin(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        raise HTTPError(request.full_url, code, "Unexpected redirect", headers, file_pointer)


def _fetch(url, agent):
    request = Request(url, headers={"User-Agent": agent, "Accept": "application/json"})
    trusted = ssl.create_default_context()
    system_pem = Path("/etc/ssl/cert.pem")
    if sys.platform == "darwin" and system_pem.is_file():
        # Apple ships this system trust bundle independently of python.org's
        # framework-specific CA directory, which can be empty on a fresh Mac.
        trusted.load_verify_locations(cafile=system_pem)
    opener = build_opener(HTTPSHandler(context=trusted), FixedOrigin)
    with opener.open(request, timeout=12) as response:
        return _decode(response.read(LIMIT + 1))


def _decode(raw):
    if len(raw) > LIMIT:
        raise ValueError("Source payload exceeds 16 MiB.")
    return json.loads(raw.decode("utf-8"), parse_constant=_reject_json_number,
                      object_pairs_hook=_strict_object)


def _strict_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Source JSON contains duplicate object fields.")
    return value


def _reject_json_number(value):
    raise ValueError(f"Source contains a non-finite number: {value}.")


def fetch_provider(provider, *, contact=None, cik=None, as_of=None):
    """Check one allowlisted upstream. Failures are source-local outcomes."""
    if provider == "usgs":
        url, agent, adapter = USGS_FEED, "ATLAS/1.0 public earthquake reader", earthquake_records
        arguments = {}
    elif provider == "sec":
        if not isinstance(contact, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact):
            raise ValueError("SEC live use requires a valid operator contact email.")
        if not isinstance(cik, str) or not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("SEC live use requires a numeric CIK.")
        url, agent, adapter = SEC_FACTS.format(cik=cik.zfill(10)), f"ATLAS/1.0 {contact}", disclosure_records
        arguments = {"as_of": as_of}
    else:
        raise ValueError("Unknown provider.")
    try:
        payload = _fetch(url, agent)
        return adapter(payload, ingested_at=_utc(datetime.now(UTC)), network=True, **arguments)
    except HTTPError as error:
        with error:
            state = "rate-limited" if error.code == 429 else "missing" if error.code in (404, 410) else "offline"
            reason = f"HTTP {error.code}"
    except (URLError, TimeoutError, OSError) as error:
        state, reason = "offline", type(error).__name__
    except (UnicodeError, ValueError) as error:
        state, reason = "invalid", str(error)
    return {"provider": provider, "state": state, "mode": "live", "checked_at": _utc(datetime.now(UTC)),
            "records": [], "rejected": [], "reason": reason}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=("usgs", "sec"))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="A locally selected official provider JSON snapshot.")
    source.add_argument("--live", action="store_true", help="Perform one request to the public provider.")
    parser.add_argument("--contact", help="Operator email for optional SEC live use.")
    parser.add_argument("--cik", help="SEC company identifier for optional SEC live use.")
    parser.add_argument("--as-of", help="ISO-8601 cutoff for SEC filing visibility.")
    args = parser.parse_args()
    try:
        if args.live:
            result = fetch_provider(args.provider, contact=args.contact, cik=args.cik, as_of=args.as_of)
        else:
            with args.file.open("rb") as source_file:
                data = _decode(source_file.read(LIMIT + 1))
            now = _utc(datetime.now(UTC))
            if args.provider == "usgs":
                result = earthquake_records(data, ingested_at=now)
            else:
                result = disclosure_records(data, ingested_at=now, as_of=args.as_of)
    except (OSError, UnicodeError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
