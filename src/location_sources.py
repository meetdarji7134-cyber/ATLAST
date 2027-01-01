"""Opt-in Open-Meteo and ECB feeds for local, time-scoped location briefings."""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import ssl
import subprocess
import sys
from time import sleep
from urllib.parse import urlencode
from urllib.error import URLError

from evidence import digest
from location_intelligence import catalog, find_location
from source_cache import DEFAULT_DIRECTORY, Response, _https, _load, _lock, _retry_after, _save
from store import StoreError
from world import distance_km, stamp

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_DOC = "https://open-meteo.com/en/docs"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A"
ECB_DOC = "https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A"
WEATHER_MAX_AGE = timedelta(hours=1)
ECB_MAX_AGE = timedelta(days=4)
HISTORY_LIMIT = 48
NET_BYTES = 512_000
UTC = timezone.utc
MIN_INTERVAL = {"weather": 60, "ecb": 3600}


def _now(clock=None):
    value = clock() if callable(clock) else clock
    return stamp(value or datetime.now(UTC).isoformat())


def _keys():
    return ["eur-usd", *(city["id"] for country in catalog()["countries"] for city in country["cities"])]


def _request(url, headers, timeout):
    try:
        return _https(url, headers, timeout)
    except URLError as error:
        if (sys.platform != "darwin" or url != _config("eur-usd")[1]
                or not isinstance(error.reason, ssl.SSLCertVerificationError)
                or not Path("/usr/bin/curl").is_file()):
            raise
    # Use macOS system certificate verification when Python's trust bundle lacks the ECB chain.
    args = ["/usr/bin/curl", "--disable", "--silent", "--show-error", "--include", "--suppress-connect-headers",
            "--proto", "=https", "--max-time", str(timeout), "--max-filesize", str(NET_BYTES)]
    for key, value in headers.items():
        args.extend(("--header", f"{key}: {value}"))
    try:
        response = subprocess.run([*args, url], capture_output=True, timeout=timeout + 1, check=True)
    except (subprocess.SubprocessError, OSError) as error:
        raise OSError("System TLS request failed.") from error
    header, separator, body = response.stdout.partition(b"\r\n\r\n")
    lines = header.decode("iso-8859-1").splitlines()
    if not separator or not lines or len(lines[0].split()) < 2 or not lines[0].startswith("HTTP/"):
        raise ValueError("Provider response lacks an HTTP envelope.")
    status = int(lines[0].split()[1])
    return Response(status, body, {line.split(":", 1)[0]: line.split(":", 1)[1].strip()
                                  for line in lines[1:] if ":" in line})


def _config(key):
    if key == "eur-usd":
        return ("ecb", ECB_URL + "?" + urlencode({"lastNObservations": 7, "format": "csvdata"}), "text/csv")
    location = find_location(key)
    if location["type"] != "city":
        raise ValueError("Weather requires a supported city.")
    lon, lat = location["coordinates"]
    params = {"longitude": lon, "latitude": lat, "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
              "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
              "forecast_days": 3, "timezone": "GMT"}
    return "weather", WEATHER_URL + "?" + urlencode(params), "application/json"


def _numeric(value, lower, upper):
    if type(value) not in (int, float) or not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError("Provider number is missing or outside its expected range.")
    return value


def _record(key, section, metric, title, value, unit, *, source_name, source_url, effective, received, summary,
            classification):
    row = {"id": f"{key}-{metric}-{effective.replace(':', '').replace('.', '')}", "section": section, "scope": "city grid point"
           if section in {"weather", "forecast"} else "euro area", "scope_relation": "local" if section != "currency"
           else "euro-area context", "metric": metric, "title": title, "value": value, "unit": unit,
           "period": effective[:10] if section != "weather" else effective[:16].replace("T", " ") + " UTC", "effective_at": effective,
           "available_at": received, "published_at": None, "source_name": source_name, "source_url": source_url,
           "summary": summary, "classification": classification}
    return row | {"content_digest": digest(row)}


def _weather(key, body, received):
    payload = json.loads(body)
    if (not isinstance(payload, dict) or type(payload.get("utc_offset_seconds")) is not int
            or payload["utc_offset_seconds"] != 0):
        raise ValueError("Forecast did not return the requested UTC time convention.")
    location = find_location(key)
    point = [_numeric(payload.get("longitude"), -180, 180), _numeric(payload.get("latitude"), -90, 90)]
    if distance_km(location["coordinates"], point) > 30:
        raise ValueError("Weather payload belongs to another place.")
    current = payload["current"]
    units = payload["current_units"]
    valid = stamp(current["time"] + ":00Z")
    received_time = datetime.fromisoformat(received)
    probable = datetime.fromisoformat(valid)
    if not received_time - timedelta(hours=4) <= probable <= received_time:
        raise ValueError("Current model step falls outside the accepted acquisition window.")
    rows = []
    current_fields = (("temperature_2m", "Temperature", "°C", -95, 65),
                      ("relative_humidity_2m", "Relative humidity", "%", 0, 100),
                      ("wind_speed_10m", "Wind speed", "km/h", 0, 450))
    for field, title, unit, lower, upper in current_fields:
        if units.get(field) != unit:
            raise ValueError("Unexpected weather response unit.")
        rows.append(_record(key, "weather", field, title, _numeric(current[field], lower, upper), unit,
                            source_name="Open-Meteo", source_url=WEATHER_DOC, effective=valid, received=received,
                            summary="Modeled grid estimate, usable for contextual browsing.",
                            classification="cached model estimate"))
    daily = payload["daily"]
    daily_units = payload["daily_units"]
    days = daily["time"]
    if not isinstance(days, list) or len(days) != 3 or days != sorted(set(days)):
        raise ValueError("Daily forecast does not have the requested three unique days.")
    for forecast_day in days:
        candidate_day = date.fromisoformat(forecast_day)
        if not received_time.date() <= candidate_day <= received_time.date() + timedelta(days=3):
            raise ValueError("The forecast date is outside the request horizon.")
    forecast_fields = (("temperature_2m_max", "Daily high", "°C", -95, 65),
                       ("temperature_2m_min", "Daily low", "°C", -95, 65),
                       ("precipitation_probability_max", "Maximum precipitation chance", "%", 0, 100))
    for field, title, unit, lower, upper in forecast_fields:
        values = daily[field]
        if daily_units.get(field) != unit or not isinstance(values, list) or len(values) != len(days):
            raise ValueError("Daily forecast schema and units do not match.")
        for day, value in zip(days, values):
            if value is None and field == "precipitation_probability_max":
                continue
            effective = stamp(day + "T00:00:00Z")
            rows.append(_record(key, "forecast", field, title, _numeric(value, lower, upper), unit,
                                source_name="Open-Meteo", source_url=WEATHER_DOC, effective=effective, received=received,
                                summary="Model outlook for the indicated UTC date. Effective forecast dates can follow the acquisition time.",
                                classification="cached forecast"))
    if any(low > high for low, high in zip(daily["temperature_2m_min"], daily["temperature_2m_max"])):
        raise ValueError("Forecast daily low exceeds its corresponding high.")
    return rows


def _ecb(key, body, received):
    with io.StringIO(body.decode("utf-8-sig"), newline="") as data:
        table = csv.DictReader(data)
        rows = []
        seen = set()
        received_date = datetime.fromisoformat(received).date()
        for item in table:
            if item.get("KEY") != "EXR.D.USD.EUR.SP00.A" or item.get("OBS_STATUS") not in {"A", "P"}:
                raise ValueError("ECB payload has an unexpected series identity or observation status.")
            day = date.fromisoformat(item["TIME_PERIOD"])
            if day > received_date or day < received_date - timedelta(days=21) or day in seen or len(rows) >= 7:
                raise ValueError("ECB payload has an invalid, duplicate or out-of-window observation date.")
            seen.add(day)
            value = _numeric(float(item["OBS_VALUE"]), 0.0001, 100)
            rows.append(_record(key, "currency", "eur-usd", "Euro reference rate · USD", value, "USD per EUR",
                                source_name="ECB statistics", source_url=ECB_DOC, effective=stamp(day.isoformat() + "T00:00:00Z"),
                                received=received, summary="Published reference rate for one euro on the indicated fixing date.",
                                classification="cached publication"))
        if not rows:
            raise ValueError("ECB result has no observations.")
    return sorted(rows, key=lambda row: row["effective_at"], reverse=True)


def _result(entry, provider, cutoff):
    snapshots = [item for item in entry.get("snapshots", []) if item["received_at"] <= cutoff]
    attempts = [item for item in entry.get("attempts", []) if item["checked_at"] <= cutoff]
    last = attempts[-1] if attempts else {}
    latest = snapshots[-1] if snapshots else None
    failure = last and last["state"] != "success"
    freshness = WEATHER_MAX_AGE if provider == "weather" else ECB_MAX_AGE
    if latest:
        evidence_at = last["checked_at"] if last and not failure else latest["received_at"]
        age = datetime.fromisoformat(cutoff) - datetime.fromisoformat(evidence_at)
        state = "fallback" if failure else "stale" if age >= freshness else "fresh-cache"
    else:
        state = last["state"] if failure else "missing"
    forecast_day = cutoff[:10]
    rows = [row for row in latest["records"] if row["section"] != "forecast" or row["period"] >= forecast_day] if latest else []
    return {"state": state, "records": rows, "received_at": latest["received_at"] if latest else None, "checked_at": last.get("checked_at"),
            "reason": last.get("reason"), "http_status": last.get("http_status"), "retry_after": last.get("retry_after"),
            "upstream_digest": latest["upstream_digest"] if latest else None}


def feed_at(directory, key, cutoff):
    provider, _, _ = _config(key)
    try:
        return _result(_load(directory, "location-" + key), provider, stamp(cutoff))
    except (ValueError, KeyError, OSError, TypeError):
        return {"state": "invalid", "records": [], "reason": "Location cache could not be verified."}


def health_dashboard(directory, cutoff=None):
    at = stamp(cutoff) if cutoff is not None else _now()
    return [
        {"provider": "ecb" if key == "eur-usd" else "open-meteo", "scope": key, "mode": "cache",
         "record_count": len(snapshot["records"]), **{name: value for name, value in snapshot.items() if name != "records"}}
        for key in _keys() for snapshot in [feed_at(directory, key, at)]
    ]


def refresh(directory, key, *, force=False, now=None, fetch=None, pause=sleep):
    provider, request, accept = _config(key)
    cadence = MIN_INTERVAL[provider]
    namespace = "location-" + key
    with _lock(directory, namespace):
        try:
            entry = _load(directory, namespace)
        except (ValueError, KeyError):
            entry = {}
        attempts = entry.setdefault("attempts", [])
        snapshots = entry.setdefault("snapshots", [])
        at = _now(now)
        seconds = lambda left, right: (datetime.fromisoformat(left) - datetime.fromisoformat(right)).total_seconds()
        if attempts and (seconds(at, attempts[-1]["checked_at"]) < cadence or
                         attempts[-1]["retry_after"] and attempts[-1]["retry_after"] > at):
            return _result(entry, provider, at)
        if not force and _result(entry, provider, at)["state"] == "fresh-cache":
            return _result(entry, provider, at)
        retrieve = _request if fetch is None else fetch
        for index in range(2):
            status = None
            retry = 0
            try:
                response = retrieve(request, {"Accept": accept, "User-Agent": "ATLAS/3.0 source reader"}, 7)
                at = _now(now)
                status = response.status
                if status == 200:
                    if len(response.body) > NET_BYTES:
                        raise ValueError("Provider body exceeds the location adapter limit.")
                    rows = (_weather if provider == "weather" else _ecb)(key, response.body, at)
                    body_digest = sha256(response.body).hexdigest()
                    # Ignore source-side timing metadata when deciding if meaningful conditions changed.
                    content = digest([{k: v for k, v in row.items() if k not in {"content_digest", "available_at"}} for row in rows])
                    if not snapshots or content != snapshots[-1]["content_digest"]:
                        snapshots.append({"received_at": at, "records": rows, "upstream_digest": body_digest, "content_digest": content})
                    state, reason = "success", None
                elif status == 429:
                    state, reason = "rate-limited", "Provider returned HTTP 429."
                    retry = _retry_after(response.headers, datetime.fromisoformat(at)) or cadence
                elif status >= 500:
                    state, reason = "offline", f"Provider returned HTTP {status}."
                    retry = _retry_after(response.headers, datetime.fromisoformat(at)) or 0
                else:
                    state, reason = "missing", f"Provider returned HTTP {status}."
            except (OSError, URLError, TimeoutError):
                at = _now(now)
                state, reason = "offline", "Provider did not return a readable response."
            except (KeyError, TypeError, ValueError, UnicodeError, RecursionError):
                state, reason = "invalid", "Provider schema, scope or units failed validation."
            if state == "offline" and not retry and index == 0:
                pause(0.25)
                continue
            retry_after = stamp((datetime.fromisoformat(at) + timedelta(seconds=retry)).isoformat()) if retry else None
            attempts.append({"state": state, "reason": reason, "checked_at": at, "http_status": status, "retry_after": retry_after})
            break
        entry.update(snapshots=snapshots[-HISTORY_LIMIT:], attempts=attempts[-HISTORY_LIMIT:])
        _save(directory, namespace, entry)
        return _result(entry, provider, at)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("location", choices=_keys())
    parser.add_argument("--cache", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--refresh", action="store_true", help="Make one bounded public provider refresh.")
    parser.add_argument("--force", action="store_true", help="Refresh a fresh cache within its provider cadence.")
    parser.add_argument("--cutoff", help="Explicit UTC replay instant for cache inspection.")
    args = parser.parse_args()
    if args.refresh and args.cutoff:
        parser.error("A repeatable cutoff is for cache inspection. Refresh always uses the current time.")
    result = refresh(args.cache, args.location, force=args.force) if args.refresh else feed_at(
        args.cache, args.location, args.cutoff or _now())
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
