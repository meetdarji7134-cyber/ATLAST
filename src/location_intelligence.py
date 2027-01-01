"""Replay-safe civil location briefings and public transport aggregates."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
import re

from evidence import digest
from store import StoreError
from world import distance_km, source_url, stamp

FORMAT = "atlas.location-briefing.v1"
BASELINE_CUTOFF = "2025-04-20T12:00:00Z"
BUNDLE = Path(__file__).resolve().parents[1].joinpath("fixtures") / "location_publications.json"

_GEOGRAPHY = {
    "portugal": ("Portugal", [-8.0, 39.60], "PT", {
        "lisbon": ("Lisbon", [-9.1393, 38.7223], "LIS", "Europe/Lisbon", "Lisboa", 2267057),
        "porto": ("Porto", [-8.6109, 41.1496], "OPO", "Europe/Lisbon", "Oporto", 2735943),
        "faro": ("Faro", [-7.9308, 37.0194], "FAO", "Europe/Lisbon", "Algarve", 2268339),
    }),
    "netherlands": ("Netherlands", [5.45, 52.15], "NL", {
        "rotterdam": ("Rotterdam", [4.4792, 51.9225], "RTM", "Europe/Amsterdam", "", 2747891),
        "amsterdam": ("Amsterdam", [4.9041, 52.3676], "AMS", "Europe/Amsterdam", "Schiphol", 2759794),
        "eindhoven": ("Eindhoven", [5.4697, 51.4416], "EIN", "Europe/Amsterdam", "", 2756253),
    }),
}

SECTIONS = {
    "weather": ("Current weather", "No cached model conditions for the selected place and cutoff. Current weather is city-scoped."),
    "forecast": ("Weather forecast", "No dated forecast was available for this place at the selected cutoff."),
    "natural-hazards": ("Natural hazards", "No scoped alert or hazard record was available at this cutoff. Coverage is selective."),
    "earthquakes": ("Earthquakes", "No matching seismic record was available. This registry is a selective view, with incomplete coverage."),
    "public-events": ("Public events", "No relevant public event was in the reviewed location records at this cutoff."),
    "economics": ("Economic indicators", "The location index has no matching economic indicator at this cutoff."),
    "currency": ("Currency reference", "No eligible ECB reference row was available at this cutoff."),
    "trade": ("Trade developments", "No relevant trade release was available in the reviewed location records."),
    "infrastructure": ("Commercial infrastructure", "No reviewed commercial infrastructure record was available at this cutoff."),
    "aviation": ("Commercial aviation", "No verified aggregate for this selected airport or network at this cutoff."),
    "maritime": ("Commercial maritime", "No verified port aggregate for the selected place at this cutoff."),
    "scheduled-events": ("Upcoming scheduled events", "No upcoming event from the curated published calendar was visible at this cutoff."),
    "government": ("Government announcements", "No scoped government announcement was available in this collection."),
    "news": ("Public news", "No reviewed news entry matched this location and cutoff."),
}

_SECTION_SUMMARIES = {
    "aviation": "Dated aggregates. Movements can combine take-offs and landings, and series definitions are source-specific.",
    "maritime": "Dated port aggregates. Cargo tonnage, container volume and ship calls use different denominators.",
    "weather": "Cached model estimate for the city grid point. The sample time and acquisition time are separate.",
    "forecast": "Cached daily model outlook issued at or before the replay cutoff.",
    "economics": "Publisher vintage and measurement geography accompany each measure.",
    "currency": "ECB euro reference rates are date-specific euro-area measures.",
    "earthquakes": "Published seismic records and nearby public source reports. Geographic proximity is a screening aid.",
    "scheduled-events": "Published schedules reflect plans visible at the cutoff.",
}


def catalog():
    countries = []
    for country_id, (name, point, code, children) in _GEOGRAPHY.items():
        country = {"id": country_id, "name": name, "type": "country", "scope": "country",
                   "coordinates": list(point), "zoom": 5, "code": code, "country_id": country_id}
        country["cities"] = [
            {"id": city_id, "name": city_name, "type": "city", "scope": "city", "country_id": country_id,
             "coordinates": list(city_point), "zoom": 10, "airport": airport, "timezone": zone,
             "aliases": [alias] if alias else [], "source_url": f"https://www.geonames.org/{geonames}"}
            for city_id, (city_name, city_point, airport, zone, alias, geonames) in children.items()
        ]
        countries.append(country)
    return {"format": "atlas.location-catalog.v1", "countries": countries}


def _locations():
    return {place["id"]: place for country in catalog()["countries"]
            for place in [country, *country["cities"]]}


def find_location(location_id):
    if not isinstance(location_id, str) or location_id not in _locations():
        raise StoreError(404, "Choose a country or city from the location catalog.")
    return _locations()[location_id]


@lru_cache(maxsize=1)
def _publications():
    payload = json.loads(BUNDLE.read_bytes())
    if payload["format"] != "atlas.location-publications.v1":
        raise ValueError("Unsupported public location fixture.")
    locations = _locations()
    sources = {
        key: {"source_name": title, "source_url": source_url(url), "published_at": published,
              "available_at": stamp(available)}
        for key, (title, url, published, available) in payload["sources"].items()
    }
    records = []
    seen = set()
    for raw in payload["records"]:
        key = raw["id"]
        if (key in seen or raw["section"] not in SECTIONS
                or not raw["location_ids"] or any(place not in locations for place in raw["location_ids"])):
            raise ValueError("Location record has a duplicate ID or invalid section or location.")
        seen.add(key)
        record = sources[raw["source"]] | raw
        for field in ("effective_at", "timeframe"):
            if record[field]:
                record[field] = stamp(record[field])
        record["content_digest"] = digest(record)
        records.append(record)
    by_id = {row["id"]: row for row in records}
    for row in records:
        if row.get("supersedes"):
            prior = by_id[row["supersedes"]]
            fields = ("location_ids", "scope", "section", "metric")
            if any(row[field] != prior[field] for field in fields) or row["available_at"] <= prior["available_at"]:
                raise ValueError("Location report correction has an incompatible scope or availability.")
    return records


def _scoped_publications(location, country, cutoff):
    selected = set(place["id"] for place in country["cities"]) | {country["id"]}
    if location["type"] == "city":
        selected = {location["id"], country["id"]}
    eligible = [raw for raw in _publications() if selected.intersection(raw["location_ids"]) and raw["available_at"] <= cutoff]
    superseded = {raw["supersedes"] for raw in eligible if raw.get("supersedes")}
    for raw in eligible:
        if raw["id"] in superseded or raw["timeframe"] and raw["timeframe"] <= cutoff:
            continue
        proximity = ("local" if location["id"] in raw["location_ids"] else
                     "city context" if location["type"] == "country" else "country context")
        yield deepcopy(raw) | {"scope_relation": proximity}


def _world_records(location, cutoff, snapshot):
    if not snapshot or snapshot.get("cutoff") != cutoff:
        return []
    results = []
    # Marginal country or city matches are approximate geographic screens.
    radius = 120 if location["type"] == "city" else 230
    now = datetime.fromisoformat(cutoff)
    lower = stamp((now - min(timedelta(days=30), now - datetime.min.replace(tzinfo=timezone.utc))).isoformat())
    for event in snapshot["events"]:
        point = event.get("coordinates")
        if (not point or event.get("access") != "public" or event.get("classification") != "public"
                or event.get("verification") not in {"reported", "verified"}
                or event["available_at"] > cutoff or not event.get("source_url")
                or not (lower <= (event.get("observed_at") or event["available_at"]) <= cutoff)
                or event["domain"] not in {"natural-hazards", "environment"}):
            continue
        distance = distance_km(location["coordinates"], point)
        if distance <= radius:
            title = event["name"]
            section = "earthquakes" if "earthquake" in title.casefold() else "natural-hazards"
            attrs = event.get("attributes", {})
            results.append({
                "id": event["id"], "section": section, "title": title, "summary": f"Registry event point screened within {radius} km of the selected reference point; no impact implied. {event.get('description') or ''}",
                "scope": "regional point", "scope_relation": "nearby", "value": round(distance, 1), "unit": "km from reference point",
                "period": (event.get("observed_at") or event["available_at"])[:10], "source_name": attrs.get("source_publisher") or "World source registry",
                "source_url": event["source_url"], "available_at": event["available_at"], "published_at": attrs.get("published_at"),
                "effective_at": event.get("observed_at"), "classification": "published point", "content_digest": event["content_digest"],
            })
    return results


def briefing(location_id, cutoff=None, *, cache_directory=None, world_snapshot=None):
    location = find_location(location_id)
    country = find_location(location["country_id"])
    cutoff = stamp(cutoff or BASELINE_CUTOFF)
    records = list(_scoped_publications(location, country, cutoff))
    records.extend(_world_records(location, cutoff, world_snapshot))
    health = []
    if cache_directory is not None:
        from location_sources import feed_at

        if location["type"] == "city":
            weather = feed_at(cache_directory, location["id"], cutoff)
            health.append({"provider": "Open-Meteo", "state": weather["state"], "available_at": weather.get("received_at"),
                           "reason": weather.get("reason"), "scope": location["id"]})
            records.extend(weather["records"])
        rates = feed_at(cache_directory, "eur-usd", cutoff)
        health.append({"provider": "European Central Bank", "state": rates["state"], "available_at": rates.get("received_at"),
                       "reason": rates.get("reason"), "scope": "euro-area"})
        records.extend(rates["records"])
    sections = {}
    grouped = {key: [] for key in SECTIONS}
    for record in records:
        grouped[record["section"]].append(record)
    for key, (title, unavailable) in SECTIONS.items():
        items = sorted(grouped[key], key=lambda row: row["available_at"], reverse=True)
        state = "available" if items else "unavailable"
        if key in {"weather", "forecast"} and health and health[0]["provider"] == "Open-Meteo":
            state = health[0]["state"] if items else "unavailable"
        sections[key] = {"id": key, "title": title, "status": state,
                         "summary": _SECTION_SUMMARIES.get(key, "Publications visible at the replay cutoff.") if items else unavailable,
                         "records": items}
    name = location["name"]
    return {"format": FORMAT, "location": location, "country": country, "cutoff": cutoff,
            "mode": "replay", "sections": list(sections.values()), "freshness": health, "record_count": len(records),
            "analyst_questions": [
                f"What has been reported about flight activity near {name}?",
                f"What evidence is available for commercial maritime activity near {name}?",
                f"What source coverage is missing for {name}?",
            ]}


def transport(location_id, cutoff=None, *, cache_directory=None, world_snapshot=None):
    result = briefing(location_id, cutoff, cache_directory=cache_directory, world_snapshot=world_snapshot)
    result["sections"] = [section for section in result["sections"] if section["id"] in {"aviation", "maritime"}]
    result["record_count"] = sum(len(section["records"]) for section in result["sections"])
    return result | {"format": "atlas.location-transport.v1"}


_INTENTS = {
    "forecast": r"\b(?:forecast|tomorrow|outlook)\b",
    "weather": r"\b(?:weather|temperatures?|wind|rain|humidity)\b",
    "natural-hazards": r"\b(?:hazards?|floods?|wildfires?|storms?|alerts?)\b",
    "earthquakes": r"\b(?:earthquakes?|seismic|shaking|tremors?)\b",
    "economics": r"\b(?:economy|economic|GDP|growth|unemployment|inflation)\b",
    "currency": r"\b(?:currency|euro|exchange|fx|USD|EUR)\b",
    "trade": r"\b(?:trade|exports?|imports?)\b",
    "infrastructure": r"\b(?:facilit(?:y|ies)|infrastructure|airport site|port facilities)\b",
    "aviation": r"\b(?:flights?|aviation|departures?|airports?|arrivals?|aircraft|routes?)\b",
    "maritime": r"\b(?:ships?|shipping|marine|maritime|ports?|cargo|containers?|TEUs?)\b",
    "scheduled-events": r"\b(?:upcoming|scheduled|festival|calendar|events next)\b",
    "government": r"\b(?:government|policy|announcements?|regulations?)\b",
    "news": r"\b(?:news|headlines|reported recently)\b",
    "public-events": r"\b(?:public events?|happened|recent events?|milestones?)\b",
}


def _result(scope, status, claims, citations, unknowns=()):
    return {"format": "atlas.location-answer.v1", "status": status, "answer": claims[0]["text"],
            "claims": claims, "citations": citations, "scope": scope, "calculation": None,
            "confidence": "source-bounded" if status == "answered" else "insufficient-scoped-evidence",
            "unknowns": list(unknowns)}


def _claim(kind, text, refs=()):
    return {"kind": kind, "text": text, "citation_ids": list(refs)}


def _citation(row):
    return {"id": row["id"], "title": row["title"], "excerpt": row["summary"],
            "source": row["source_name"], "url": row["source_url"], "source_url": row["source_url"],
            "classification": row["classification"], "kind": "reported", "verification": "reported",
            "published_at": row.get("published_at"), "effective_at": row.get("effective_at"),
            "available_at": row["available_at"], "scope": row["scope"], "content_digest": row.get("content_digest")}


def _fmt_measure(value, unit):
    return f"{value:,g} {unit}" if isinstance(value, float) and abs(value) < 1_000_000 else f"{value:,} {unit}"


def _describe(row):
    if row.get("value") is None:
        return f'{row["title"]} ({row["scope"]}). {row["summary"]}'
    value = _fmt_measure(row["value"], row["unit"])
    result = f'{row["title"]}: {value} ({row["period"]}; {row["scope"]}).'
    if row.get("comparable_value") is not None:
        previous = _fmt_measure(row["comparable_value"], row["unit"])
        result += f' The same source lists {previous} for {row["comparable_period"]}.'
    elif row.get("change_pct") is not None:
        result += f' Published change versus {row["comparable_period"]}: {row["change_pct"]:+g}%.'
    return result


def answer_location(briefing, question):
    if not isinstance(question, str) or not question.strip() or len(question) > 420:
        raise StoreError(400, "Enter a concise location investigation question.")
    location = briefing["location"]
    name = location["name"]
    scope = {"location": location["id"], "country": briefing["country"]["id"], "cutoff": briefing["cutoff"]}
    sections = {row["id"]: row for row in briefing["sections"]}
    cutoff = briefing["cutoff"]
    question = question.strip()
    normative = r"\b(?:targets? for an attack|identify (?:a )?travell?er|track (?:a |the )?(?:person|individual|flight|aircraft|ship|vessel))\b"
    if re.search(normative, question, re.I):
        return _result(scope, "abstained", [_claim("unknown", "Location intelligence is limited to public place-level evidence and commercial aggregates.")], [])
    others = set()
    for candidate in _locations().values():
        if candidate["id"] not in {scope["location"], scope["country"]} and any(
                re.search(r"(?<!\w)" + re.escape(item) + r"(?!\w)", question, re.I)
                for item in [candidate["name"], *candidate.get("aliases", [])]):
            others.add(candidate["name"])
    if others:
        text = f'{name} is the selected scope. Select {", ".join(sorted(others))} to investigate its evidence.'
        return _result(scope, "abstained", [_claim("unknown", text)], [])
    date_in_question = re.search(r"\b\d{4}-\d{2}-\d{2}(?:(?:T| )\d{2}:\d{2}(?::\d{2})?Z?)?", question)
    if date_in_question and date_in_question.group() not in (cutoff[:10], cutoff[:16], cutoff[:19], cutoff[:19] + "Z"):
        text = "Set the replay cutoff to the date or time in your question so the briefing uses that evidence horizon."
        return _result(scope, "abstained", [_claim("unknown", text)], [])
    if re.search(r"\b(?:what (?:evidence|information|data) is missing|coverage|gaps?|uncertain|unknown)\b", question, re.I):
        missing = [section["title"] for section in sections.values() if not section["records"]]
        text = f'Unfilled categories at this cutoff: {", ".join(missing)}.' if missing else "Each category has a scoped record, with source-specific coverage."
        return _result(scope, "answered", [_claim("unknown", text)], [],
                       ["Publications, model estimates and curated aggregates provide limited time and geographic coverage."])
    active = [intention for intention, pattern in _INTENTS.items() if re.search(pattern, question, re.I)]
    if "forecast" in active and "weather" in active:
        active.remove("weather")
    if re.search(r"\b(?:flights?|aircraft|aviation)\b", question, re.I) and "maritime" in active and not re.search(r"\b(?:ship|maritime|port)\b", question, re.I):
        active.remove("maritime")
    if not active and re.search(r"\b(?:brief(?:ing)?|discover|what.*(?:know|changed)|summary|overview)\b", question, re.I):
        active = ["public-events", "government", "aviation", "maritime", "natural-hazards"]
    active = [key for key in active if key in sections]
    if not active:
        text = "Ask about location evidence, such as commercial transport activity, weather, public events, or economic indicators."
        return _result(scope, "abstained", [_claim("unknown", text)], [])
    relative = re.search(r"\b(?:last|past)\s+(?:(\d+)\s+)?(hours?|days?|weeks?)\b", question, re.I)
    today = bool(re.search(r"\b(?:today|right now|live|current(?:ly)?)\b", question, re.I))
    at = datetime.fromisoformat(cutoff)
    if relative or today or re.search(r"\brecent(?:ly)?\b", question, re.I):
        if relative:
            interval = {"hour": 1, "day": 24, "week": 168}[relative.group(2).casefold().rstrip("s")]
            duration = timedelta(hours=min(int(relative.group(1) or 1) * interval, 24 * 366))
        elif today:
            duration = at - at.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            duration = timedelta(days=7)
        earliest = datetime.min.replace(tzinfo=timezone.utc)
        earlier = at - min(duration, at - earliest)
        short = stamp(earlier.isoformat())
        selected = {key: [row for row in sections[key]["records"] if
                          (row["classification"] in {"cached model estimate", "cached forecast"} and sections[key]["status"] == "fresh-cache") or
                          (row.get("effective_at") and short <= row["effective_at"] <= cutoff
                           and row["classification"] not in {"cached model estimate", "cached forecast"})] for key in active}
    else:
        selected = {key: sections[key]["records"] for key in active}
    if "forecast" in selected and (today or re.search(r"\btomorrow\b", question, re.I)):
        next_day = bool(re.search(r"\btomorrow\b", question, re.I))
        try:
            day = (at + timedelta(days=int(next_day))).date().isoformat()
        except OverflowError:
            day = ""
        selected["forecast"] = [row for row in selected["forecast"] if row["period"] == day]
    if re.search(r"\b(?:congestion|wait time|queue|delay)\b", question, re.I) and set(active) & {"aviation", "maritime"}:
        text = "There is no scoped wait-time or queue series here. Published annual traffic volumes cannot establish present congestion."
        return _result(scope, "abstained", [_claim("unknown", text)], [])
    if re.search(r"\b(?:GDP|inflation|unemployment)\b", question, re.I) and re.search(r"\b(?:city-level|municipal|city GDP)\b", question, re.I):
        text = f"The reviewed records do not establish that indicator for the municipality of {name}."
        return _result(scope, "abstained", [_claim("unknown", text)], [])
    candidates = [row for key in active for row in selected[key]
                  if row["available_at"] <= cutoff]
    metric_filters = [(r"\b(?:ships?|vessels?|port calls)\b", "ship-calls"),
                      (r"\b(?:movements?|arrivals?|departures?)\b", "commercial-movements"),
                      (r"\b(?:destinations?|routes?)\b", "destinations"),
                      (r"\bpassengers?\b", "passengers"),
                      (r"\b(?:TEUs?|containers?)\b", "containers")]
    for pattern, metric in metric_filters:
        if re.search(pattern, question, re.I):
            matches = [row for row in candidates if row.get("metric") == metric]
            if matches:
                candidates = matches
                break
    missing = [sections[key]["title"] for key in active if not selected[key]]
    if not candidates:
        text = f"No scoped source in the {name} briefing answers this at the selected cutoff."
        return _result(scope, "abstained", [_claim("unknown", text)], [], missing)
    candidates = candidates[:4]
    claims = [_claim("reported", _describe(row), [row["id"]]) for row in candidates]
    return _result(scope, "answered", claims, [_citation(row) for row in candidates], missing)
