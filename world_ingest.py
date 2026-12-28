"""Append accepted local official-feed observations to the world replay."""

import argparse
import json
from pathlib import Path
import re

from evidence import canonical_json, digest
from source_cache import DEFAULT_DIRECTORY, read_cached_snapshot
from store import Store, StoreError
from world import FORMAT, World, clock_now, stamp


PROVIDERS = {
    "usgs": ("USGS", "https://earthquake.usgs.gov/earthquakes/eventpage/"),
    "eonet": ("NASA EONET", "https://eonet.gsfc.nasa.gov/api/v3/events/"),
    "noaa": ("NOAA National Weather Service", "https://api.weather.gov/alerts/"),
}
EONET_NATURAL = {"drought", "dustHaze", "earthquakes", "floods", "landslides", "seaLakeIce",
                 "severeStorms", "snow", "tempExtremes", "volcanoes", "waterColor", "wildfires"}
BATCH_SIZE = 30


def _display(value, limit):
    if not isinstance(value, str):
        raise ValueError("Cached display text is invalid.")
    return " ".join("".join(char if char.isprintable() else " " for char in value).split())[:limit]


def _measurement(metric, value, unit):
    return {"metric": metric, "label": metric, "value": value, "unit": unit,
            "classification": "reported", "comparator": "="}


def _title_context(provider, row):
    if provider == "usgs":
        place = _display(row.get("place") or "", 140)
        coordinates = [row["longitude"], row["latitude"]]
        measurements = []
        if row["magnitude"] is not None:
            unit = _display(row.get("magnitude_type") or "magnitude scale unspecified", 32)
            measurements.append(_measurement("Earthquake magnitude", row["magnitude"], unit))
        if row["depth_km"] is not None:
            measurements.append(_measurement("Hypocentral depth", row["depth_km"], "km"))
        return (f"Earthquake: {place}" if place else "USGS earthquake", coordinates,
                "USGS catalog observation. The epicenter marks an origin point.", {"measurements": measurements})

    shape = row["geometry"]
    coordinates = shape["coordinates"] if shape and shape["type"] == "Point" else None
    context = {"geometry_type": shape["type"] if shape else None}
    if provider == "eonet":
        categories = row["categories"]
        if not categories or not all(category in EONET_NATURAL for category in categories):
            return None
        context.update(categories=categories, closed_at=row["closed_at"])
        return (_display(row["title"], 145) or "NASA EONET natural event", coordinates,
                "NASA EONET catalog entry, based on its latest dated geometry.", context)
    context.update(affected_area=_display(row["area"], 280), ends_at=row["ends_at"], expires_at=row["expires_at"])
    return (_display(row["title"], 145) or "NOAA/NWS weather advisory", coordinates,
            "NOAA/NWS issued this weather advisory. Its validity window describes the advisory itself.", context)


def _group(provider, row, received_at, acquisition):
    label, source_root = PROVIDERS[provider]
    original = row["original_record_id"]
    fingerprint = row["source_digest"]
    if (row["source_id"] != provider or row["validation"] != "accepted" or row["synthetic"] is not False
            or not isinstance(original, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{3,240}", original)
            or not re.fullmatch(r"[0-9a-f]{64}", fingerprint) or row["source_url"] != source_root + original):
        raise ValueError("Cached record identity does not match the connector.")
    available = stamp(row["ingested_at"])
    version = stamp(row["document_version"])
    effective = stamp(row["effective_at"])
    published = stamp(row["published_at"]) if row["published_at"] else None
    if (available != received_at or version > available or (published and published > available)
            or (provider != "noaa" and effective > available)):
        raise ValueError("Cached record clocks are inconsistent.")
    display = _title_context(provider, row)
    if display is None:
        return None
    title, coordinates, description, context = display
    entity_key = digest([provider, original])[:24]
    version_key = digest([version, fingerprint, acquisition])[:24]
    identifier = f"feed-{provider}-{entity_key}-{version_key}"
    attributes = context | {
        "source_publisher": label, "source_provider": provider, "original_record_id": original,
        "document_version": version, "source_digest": fingerprint, "digest_scope": row["digest_scope"],
        "effective_at": effective, "published_at": published, "source_received_at": available,
        "acquisition": acquisition, "provider_classification": row["classification"],
        "license": row["license"], "transformations": row["transformations"],
    }
    common = {
        "domain": "natural-hazards", "available_at": available,
        "source_url": row["source_url"], "verification": "reported" if acquisition == "live" else "unverified",
        "classification": "public", "access": "public", "description": description,
    }
    if provider != "noaa":
        common["observed_at"] = effective
    else:
        common["valid_to"] = stamp(row["expires_at"])
    event = common | {"id": identifier, "kind": "event", "name": title, "aliases": [original],
                      "attributes": attributes}
    if coordinates is not None:
        event["coordinates"] = coordinates
    evidence = common | {"id": f"{identifier}-source", "kind": "evidence",
                         "name": f"{label} record {title}"[:160], "attributes": attributes}
    relationship = common | {"id": f"{identifier}-link", "kind": "relationship",
                             "name": f"Public source record from {label}",
                             "origin_id": identifier, "target_id": evidence["id"], "evidence_ids": [evidence["id"]],
                             "attributes": {"relation": "described-by"}}
    return event, evidence, relationship


def _history(world, provider):
    with world.store._transaction() as db:
        records = db.execute(
            "SELECT id,payload FROM world_records WHERE layer='entity' AND kind='event' AND id LIKE ? "
            "ORDER BY available_at,id", (f"feed-{provider}-%",),
        )
        seen, latest = set(), {}
        for record in records:
            row = json.loads(record["payload"])
            attributes = row["attributes"]
            if attributes.get("source_provider") != provider or "document_version" not in attributes:
                raise ValueError("A feed ID conflicts with a record outside its connector.")
            seen.add(record["id"])
            latest[attributes["original_record_id"]] = row
    return seen, latest


def _append(world, groups, received_at):
    rows = 0
    for begin in range(0, len(groups), BATCH_SIZE):
        selected = groups[begin:begin + BATCH_SIZE]
        bundle = {
            "format": FORMAT, "replay_at": received_at,
            "entities": [row for event, evidence, _ in selected for row in (event, evidence)],
            "relationships": [link for _, _, link in selected],
        }
        rows += world.install(canonical_json(bundle).encode(), trusted=True)["inserted"]
    return rows


def import_cached(world, cache, provider):
    """Import a validated snapshot. Retry-safe IDs cover provider versions and payload changes."""
    if provider not in PROVIDERS:
        raise ValueError("Choose a supported world source: usgs, eonet, or noaa.")
    snapshot = read_cached_snapshot(cache, provider)
    if snapshot is None:
        return {"provider": provider, "state": "missing", "events": 0, "records": 0}
    received_at = stamp(snapshot["checked_at"])
    if received_at > clock_now():
        raise ValueError("The cache was received after the current clock.")
    try:
        candidates = [_group(provider, row, received_at, snapshot["mode"]) for row in snapshot["records"]]
    except (KeyError, TypeError, OverflowError) as error:
        raise ValueError("A cached record does not match its normalized schema.") from error
    seen, latest = _history(world, provider)
    groups = []
    duplicates, outdated, excluded = 0, 0, 0
    for group in candidates:
        if group is None:
            excluded += 1
            continue
        event, evidence, link = group
        identifier = event["id"]
        if identifier in seen:
            duplicates += 1
            continue
        origin = event["attributes"]["original_record_id"]
        ancestor = latest.get(origin)
        if ancestor:
            prior_source = ancestor["attributes"]
            if (ancestor["available_at"] >= received_at
                    or prior_source["document_version"] > event["attributes"]["document_version"]
                    or prior_source["acquisition"] == "live" and snapshot["mode"] == "offline"):
                outdated += 1
                continue
            event["supersedes"] = ancestor["id"]
            evidence["supersedes"] = f'{ancestor["id"]}-source'
            link["supersedes"] = f'{ancestor["id"]}-link'
        groups.append(group)
        seen.add(identifier)
        latest[origin] = event
    try:
        records = _append(world, groups, received_at)
    except StoreError as error:
        if error.status == 409:
            raise ValueError("Another registry change conflicted with this import. Rerunning is safe.") from error
        raise
    return {"provider": provider, "state": snapshot["state"], "acquisition": snapshot["mode"],
            "received_at": received_at, "events": records // 3, "records": records,
            "duplicates": duplicates, "outdated": outdated, "excluded": excluded}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=PROVIDERS)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=DEFAULT_DIRECTORY)
    args = parser.parse_args()
    try:
        result = import_cached(World(Store(args.db)), args.cache, args.provider)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
