"""Optional explicit source refresh with bounded retry and independent on-disk health."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import ssl
import sys
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPSHandler, Request, build_opener

from sources import (
    SEC_FACTS, USGS_FEED, FixedOrigin, _decode, _utc, coordinate_pair,
    disclosure_records, earthquake_records, record_digest, stamp,
)

LIMIT = 16 * 1024 * 1024
CACHE_LIMIT = 48 * 1024 * 1024
FORMAT = "atlas.source-cache.v1"
DEFAULT_DIRECTORY = Path(".atlas/case-data/sources")
EONET = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=50"
NWS = "https://api.weather.gov/alerts/active"
UTC = timezone.utc
MAX_ISSUER_SLOTS = 32


@dataclass(frozen=True)
class Policy:
    minimum_seconds: int
    maximum_age_seconds: int
    timeout_seconds: int
    maximum_attempts: int


POLICY = {
    "usgs": Policy(60, 120, 8, 1),
    "sec": Policy(1, 3600, 8, 2),
    "eonet": Policy(60, 900, 8, 1),
    "noaa": Policy(30, 120, 8, 1),
}


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes
    headers: object


def _now(clock=None):
    if clock is None:
        return datetime.now(UTC)
    value = clock() if callable(clock) else clock
    return stamp(value) if isinstance(value, str) else value.astimezone(UTC)


def _identifier(provider, cik):
    if not isinstance(provider, str) or provider not in POLICY:
        raise ValueError("Unknown provider.")
    if provider != "sec":
        if cik is not None:
            raise ValueError("Only SEC requests accept a CIK.")
        return provider, None
    if not isinstance(cik, str) or not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
        raise ValueError("SEC requests require a positive numeric CIK.")
    normalized = cik.zfill(10)
    return f"sec-{normalized}", normalized


def _endpoint(provider, cik, contact):
    if (provider == "sec" or provider == "noaa" and contact is not None) and (
            not isinstance(contact, str) or len(contact) > 150 or
            not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact)):
        raise ValueError(f"{provider.upper()} requires a valid email for the operator contact.")
    agent = "ATLAS/3.0 source reader"
    if provider in {"sec", "noaa"} and contact:
        agent = f"{agent} ({contact})"
    if provider == "sec":
        url = SEC_FACTS.format(cik=cik)
    else:
        url = {"usgs": USGS_FEED, "eonet": EONET, "noaa": NWS}[provider]
    return url, agent


def _https(url, headers, timeout):
    tls = ssl.create_default_context()
    system_pem = Path("/etc/ssl/cert.pem")
    if sys.platform == "darwin" and system_pem.is_file():
        tls.load_verify_locations(cafile=system_pem)
    # Provider redirects are rejected by FixedOrigin, including redirects to a peer host.
    opener = build_opener(HTTPSHandler(context=tls), FixedOrigin)
    deadline = monotonic() + timeout
    try:
        with opener.open(Request(url, headers=headers), timeout=timeout) as response:
            chunks = []
            size = 0
            while True:
                if monotonic() > deadline:
                    raise TimeoutError("Provider body read deadline elapsed.")
                chunk = response.read1(min(64 * 1024, LIMIT - size + 1))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > LIMIT:
                    raise ValueError("Provider payload exceeds 16 MiB.")
            return Response(response.status, b"".join(chunks), response.headers)
    except HTTPError as error:
        with error:
            return Response(error.code, b"", error.headers or {})


def _header(headers, name):
    item = next((value for key, value in headers.items() if key.casefold() == name.casefold()), None)
    if isinstance(item, str) and 1 <= len(item) <= 200 and all(32 <= ord(char) <= 126 for char in item):
        return item
    return None


def _retry_after(headers, at):
    date_or_count = _header(headers, "Retry-After")
    if date_or_count is None:
        return None
    if re.fullmatch(r"[0-9]{1,8}", date_or_count):
        return min(int(date_or_count), 86400)
    try:
        when = parsedate_to_datetime(date_or_count)
        if when.tzinfo is None:
            return None
        return min(86400, max(0, int((when.astimezone(UTC) - at).total_seconds())))
    except (ValueError, OverflowError, TypeError):
        return None


def _bounded_text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Required provider text is missing or too long.")
    return value.strip()


def _point(coords):
    if not isinstance(coords, list) or len(coords) != 2 or not coordinate_pair(coords):
        raise ValueError("Expected a bounded GeoJSON longitude and latitude pair.")
    return coords


def _area(coords):
    if not isinstance(coords, list) or not 1 <= len(coords) <= 20:
        raise ValueError("Invalid polygon rings.")
    pair_count = 0
    for ring in coords:
        if not isinstance(ring, list) or len(ring) < 4 or ring[0] != ring[-1]:
            raise ValueError("Polygon rings must close.")
        pair_count += len(ring)
        if pair_count > 4_096:
            raise ValueError("Geometry exceeds bounded point count.")
        for pair in ring:
            _point(pair)
    return coords


def _geometry(kind, coordinates):
    if kind == "Point":
        return {"type": kind, "coordinates": _point(coordinates)}
    if kind == "Polygon":
        return {"type": kind, "coordinates": _area(coordinates)}
    if kind == "MultiPolygon" and isinstance(coordinates, list) and 1 <= len(coordinates) <= 20:
        if sum(len(ring) for polygon in coordinates if isinstance(polygon, list)
               for ring in polygon if isinstance(ring, list)) > 4_096:
            raise ValueError("Geometry exceeds bounded point count.")
        return {"type": kind, "coordinates": [_area(polygon) for polygon in coordinates]}
    raise ValueError("Unsupported geometry type.")


def _value_fields(provider, identifier, source, *, effective, ingested, version, title):
    return {"source_id": provider, "original_record_id": identifier, "document_version": version,
            "source_digest": record_digest(source), "digest_scope": "selected upstream fields before transformation",
            "effective_at": _utc(effective), "published_at": None, "ingested_at": _utc(ingested),
            "source_url": source["url"], "exercise_available_at": None,
            "title": title, "validation": "accepted", "synthetic": False}


def _eonet(event, ingested):
    if not isinstance(event, dict):
        raise ValueError("Expected an EONET event object.")
    identifier = event.get("id")
    if not isinstance(identifier, str) or not re.fullmatch(r"EONET_[0-9]{1,18}", identifier):
        raise ValueError("EONET event identifier is invalid.")
    entries = event.get("geometry")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 365:
        raise ValueError("Expected a bounded EONET geometry list.")
    epochs = [(stamp(row.get("date")), row) for row in entries if isinstance(row, dict)]
    if len(epochs) != len(entries):
        raise ValueError("Malformed EONET geometry entry.")
    effective, newest = max(epochs, key=lambda item: item[0])
    closed = stamp(event["closed"]) if event.get("closed") else None
    if effective > ingested or (closed is not None and closed > ingested):
        raise ValueError("EONET event contains a future observation.")
    if closed is not None and closed < min(at for at, _ in epochs):
        raise ValueError("EONET closure predates its first observation.")
    title = _bounded_text(event.get("title"), 200)
    categories = event.get("categories")
    if (not isinstance(categories, list) or not 1 <= len(categories) <= 12
            or any(not isinstance(category, dict) for category in categories)):
        raise ValueError("Missing or invalid EONET event categories.")
    kinds = sorted({_bounded_text(category.get("id"), 60) for category in categories})
    shape = _geometry(newest.get("type"), newest.get("coordinates"))
    source = {"url": f"https://eonet.gsfc.nasa.gov/api/v3/events/{identifier}", "id": identifier,
              "title": title, "observed": newest["date"], "geometry": shape,
              "categories": kinds, "closed": event.get("closed")}
    version = _utc(effective)
    fields = _value_fields("eonet", identifier, source, effective=effective, ingested=ingested,
                           version=version, title=title)
    return fields | {"locked_publication": False, "classification": "discovery",
                     "geometry": shape, "categories": kinds,
                     "closed_at": _utc(closed) if closed is not None else None,
                     "license": "NASA EONET metadata; follow underlying source terms for redistribution",
                     "transformations": ["Selected latest dated geometry", "Normalized observation time to UTC"]}


def _noaa(feature, ingested):
    if not isinstance(feature, dict) or feature.get("type") != "Feature" or not isinstance(
            feature.get("properties"), dict):
        raise ValueError("Expected a NOAA alert feature.")
    properties = feature["properties"]
    identifier = _bounded_text(properties.get("id"), 240)
    if not re.fullmatch(r"[A-Za-z0-9._:-]{4,240}", identifier):
        raise ValueError("Invalid NOAA alert identifier.")
    sent = stamp(properties.get("sent"))
    effective = stamp(properties.get("effective"))
    expires = stamp(properties.get("expires"))
    ends = stamp(properties["ends"]) if properties.get("ends") else None
    if sent > ingested or expires < effective or expires < sent or (ends is not None and ends < effective):
        raise ValueError("Inconsistent NOAA alert timestamps.")
    if properties.get("status") != "Actual":
        raise ValueError("Excluded non-actual NOAA alert.")
    title = _bounded_text(properties.get("event"), 130)
    area = _bounded_text(properties.get("areaDesc"), 2_000)
    gross = feature.get("geometry")
    if gross is not None and not isinstance(gross, dict):
        raise ValueError("Invalid NOAA alert geometry.")
    geometry = _geometry(gross.get("type"), gross.get("coordinates")) if gross is not None else None
    source = {"url": f"https://api.weather.gov/alerts/{identifier}",
              "sent": properties["sent"], "event": title, "area": area, "geometry": geometry,
              "effective": properties["effective"], "expires": properties["expires"],
              "ends": properties.get("ends"), "status": properties["status"]}
    fields = _value_fields("noaa", identifier, source, effective=effective, ingested=ingested,
                           version=_utc(sent), title=title)
    return fields | {"published_at": _utc(sent), "classification": "authority-warning", "area": area,
                     "geometry": geometry, "expires_at": _utc(expires),
                     "ends_at": _utc(ends) if ends is not None else None,
                     "license": "NOAA/NWS public alert metadata; see NOAA use and attribution policies",
                     "transformations": ["Validated alert effectiveness, expiry and source identifier",
                                         "Retained null geometry rather than inferring a point"]}


def normalize(provider, payload, *, acquired_at, live=False):
    at = stamp(acquired_at)
    if provider == "usgs":
        return earthquake_records(payload, ingested_at=acquired_at, network=live)
    if provider == "sec":
        verdict = disclosure_records(payload, ingested_at=acquired_at, network=live)
        # Companyfacts sometimes includes a filing from the ingestion calendar
        # day without publication time. Keep it out of the live cache until the
        # same conservative availability gate as historical reads is satisfied.
        verdict["records"] = [row for row in verdict["records"] if stamp(row["known_after"]) <= at]
        if not verdict["records"] and verdict["state"] in ("healthy", "partial"):
            verdict["state"] = "invalid" if verdict["rejected"] else "missing"
        return verdict
    if provider not in ("eonet", "noaa") or not isinstance(payload, dict):
        raise ValueError("Unknown provider or invalid source object.")
    key, adapt = ("events", _eonet) if provider == "eonet" else ("features", _noaa)
    if provider == "noaa" and payload.get("type") != "FeatureCollection":
        raise ValueError("Expected a NOAA GeoJSON FeatureCollection.")
    if not isinstance(payload.get(key), list) or len(payload[key]) > 2_000:
        raise ValueError("Provider record list is missing or too large.")
    rows, rejected, identities = [], [], set()
    for index, raw in enumerate(payload[key]):
        try:
            row = adapt(raw, at)
            identity = row["original_record_id"], row["document_version"]
            if identity in identities:
                raise ValueError("Duplicate provider record and version.")
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            rejected.append({"index": index, "reason": str(error)})
            continue
        identities.add(identity)
        if row.get("expires_at") is None or stamp(row["expires_at"]) > at:
            rows.append(row)
    state = "partial" if rows and rejected else "invalid" if rejected else "healthy" if rows else "missing"
    return {"provider": provider, "state": state, "checked_at": _utc(at),
            "mode": "live" if live else "offline", "source_version": None, "records": rows,
            "rejected": rejected}


def _load(directory, namespace):
    path = Path(directory) / f"{namespace}.json"
    if not path.exists():
        return {}
    if path.is_symlink():
        raise ValueError("Source cache entry cannot be a symbolic link.")
    try:
        with path.open("rb") as stream:
            content = stream.read(CACHE_LIMIT + 1)
        if len(content) > CACHE_LIMIT:
            raise ValueError("Source cache entry is too large.")
        envelope = json.loads(content)
        if (not isinstance(envelope, dict) or envelope.get("format") != FORMAT
                or envelope.get("namespace") != namespace):
            raise ValueError("Source cache format or scope is invalid.")
        expected = envelope.pop("cache_digest", None)
        if expected != record_digest(envelope):
            raise ValueError("Source cache digest does not match.")
        return envelope
    except (TypeError, UnicodeError, RecursionError, KeyError) as error:
        raise ValueError("Malformed source cache entry.") from error


@contextmanager
def _lock(directory, namespace):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / f"{namespace}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _save(directory, namespace, entry):
    envelope = entry | {"format": FORMAT, "namespace": namespace}
    envelope["cache_digest"] = record_digest(envelope)
    content = json.dumps(envelope, ensure_ascii=False, allow_nan=False, sort_keys=True,
                         separators=(",", ":")).encode()
    if len(content) > CACHE_LIMIT:
        raise ValueError("Normalized source cache entry is too large.")
    tmp = None
    try:
        with NamedTemporaryFile(mode="wb", dir=directory, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, Path(directory) / f"{namespace}.json")
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _result(provider, namespace, entry, at):
    last = entry.get("attempt") or {}
    snapshot = entry.get("snapshot") or {}
    verified = entry.get("verified_at")
    if verified is not None and stamp(verified) > at:
        return {"provider": provider, "scope": namespace, "state": "invalid", "mode": "cache",
                "reason": "Cache verification time follows the current clock.", "records": [], "record_count": 0}
    rows = [row for row in snapshot.get("records", [])
            if row.get("expires_at") is None or stamp(row["expires_at"]) > at]
    failure = last.get("state") if last.get("state") in {"offline", "rate-limited", "invalid", "missing"} else None
    if snapshot and last.get("observed_empty"):
        failure = None
    if failure:
        state, mode = failure, "fallback" if rows else "offline"
    elif not snapshot:
        state, mode = "missing", "cache"
    elif snapshot["mode"] == "offline":
        state, mode = "offline", "offline-snapshot"
    elif (snapshot["state"] == "stale" or
          (verified is not None and at - stamp(verified) >= timedelta(seconds=POLICY[provider].maximum_age_seconds)) or
          (provider == "usgs" and snapshot.get("source_version") and
           at - stamp(snapshot["source_version"]) > timedelta(hours=2))):
        state, mode = "stale", "cache"
    else:
        state, mode = snapshot["state"] if rows else "missing", "cache"
    return {"provider": provider, "scope": namespace, "state": state, "mode": mode,
            "record_count": len(rows), "rejected_count": len(snapshot.get("rejected", [])),
            "records": rows, "reason": last.get("reason"),
            "checked_at": last.get("checked_at"), "verified_at": verified,
            "received_at": snapshot.get("checked_at"), "source_version": snapshot.get("source_version"),
            "upstream": entry.get("upstream"), "retry_after": last.get("retry_after")}


def _attempt(state, at, reason=None, *, retry=0, observed_empty=False):
    return {"state": state, "checked_at": _utc(at), "reason": reason,
            "retry_after": _utc(at + timedelta(seconds=retry)) if retry else None, "observed_empty": observed_empty}


def source_status(directory, provider, *, cik=None, now=None):
    namespace, _ = _identifier(provider, cik)
    at = _now(now)
    try:
        return _result(provider, namespace, _load(directory, namespace), at)
    except (OSError, ValueError, KeyError, TypeError):
        return {"provider": provider, "scope": namespace, "state": "invalid", "mode": "cache",
                "reason": "Source cache could not be verified.", "records": [], "record_count": 0}


def source_dashboard(directory, *, now=None):
    """Read a local source-health projection. No fetch or user database access."""
    names = ["usgs", "sec-0001046179", "eonet", "noaa"]
    issuer_names = sorted(path.stem for path in Path(directory).glob("sec-*.json")
                         if re.fullmatch(r"sec-[0-9]{10}", path.stem) and int(path.stem[4:]) > 0)
    names += [name for name in issuer_names[:MAX_ISSUER_SLOTS] if name not in names]
    rows = []
    for name in names:
        provider, separator, cik = name.partition("-")
        row = source_status(directory, provider, cik=cik if separator else None, now=now)
        rows.append({key: value for key, value in row.items() if key != "records"})
    return rows


def read_cached_snapshot(directory, provider):
    """Read the accepted snapshot without polling, expiry projection, or fallback promotion."""
    namespace, _ = _identifier(provider, None)
    entry = _load(directory, namespace)
    if not entry:
        return None
    snapshot = entry.get("snapshot")
    if snapshot is None:
        return None
    if (not isinstance(snapshot, dict) or snapshot.get("provider") != provider
            or snapshot.get("mode") not in {"live", "offline"}
            or not isinstance(snapshot.get("records"), list)):
        raise ValueError("The cached snapshot does not match its provider.")
    return snapshot


def store_snapshot(directory, provider, content, *, cik=None, now=None):
    """Validate and preserve an offline provider file, never marking it live."""
    namespace, normalized_cik = _identifier(provider, cik)
    at = _now(now)
    payload = _decode(content)
    result = normalize(provider, payload, acquired_at=_utc(at))
    if provider == "sec" and (not isinstance(payload, dict) or str(payload.get("cik")).zfill(10) != normalized_cik):
        raise ValueError("SEC response CIK does not match the requested scope.")
    if result["state"] == "invalid":
        raise ValueError("Offline provider snapshot has no valid records.")
    entry = {"snapshot": result, "verified_at": _utc(at), "attempt": _attempt("success", at),
             "upstream": {"digest": sha256(content).hexdigest(), "bytes": len(content), "http_status": None}}
    with _lock(directory, namespace):
        _save(directory, namespace, entry)
    return _result(provider, namespace, entry, at)


def refresh(directory, provider, *, cik=None, contact=None, force=False, now=None, fetch=None, pause=sleep):
    """One explicit refresh. Conditions, provider rate limits and retry windows survive process exit."""
    namespace, normalized_cik = _identifier(provider, cik)
    url, agent = _endpoint(provider, normalized_cik, contact)
    policy = POLICY[provider]
    fetch = _https if fetch is None else fetch
    with _lock(directory, namespace):
        try:
            entry = _load(directory, namespace)
        except ValueError:
            # Preserve a corrupt file until a complete verified response can replace it.
            entry = {}
        at = _now(now)
        known = _result(provider, namespace, entry, at)
        previous = entry.get("attempt") or {}
        not_before = previous.get("retry_after")
        last_seen = previous.get("checked_at")
        if ((not_before is not None and stamp(not_before) > at) or
                (last_seen is not None and (at - stamp(last_seen)).total_seconds() < policy.minimum_seconds)):
            return known
        if not force and known["state"] in {"healthy", "partial", "missing"} and known["verified_at"] is not None:
            if at - stamp(known["verified_at"]) < timedelta(seconds=policy.maximum_age_seconds):
                return known
        headers = {"User-Agent": agent, "Accept": "application/geo+json, application/json" if provider == "noaa" else "application/json"}
        previous_meta = entry.get("upstream") or {}
        for key, request_key in (("etag", "If-None-Match"), ("last_modified", "If-Modified-Since")):
            validator = previous_meta.get(key)
            if validator is not None and _header({request_key: validator}, request_key) is not None:
                headers[request_key] = validator
        for index in range(policy.maximum_attempts):
            retry_window = 0
            try:
                response = fetch(url, headers, policy.timeout_seconds)
                at = _now(now)
                if response.status == 304 and entry.get("snapshot") and entry.get("upstream", {}).get("url") == url:
                    entry["verified_at"] = _utc(at)
                    entry["attempt"] = _attempt("success", at)
                    break
                if response.status == 429:
                    state, reason = "rate-limited", "Upstream returned HTTP 429."
                    retry_window = _retry_after(response.headers, at) or max(60, policy.minimum_seconds)
                elif response.status in (404, 410):
                    state, reason = "missing", f"Upstream returned HTTP {response.status}."
                elif response.status != 200:
                    state, reason = "offline", f"Upstream returned HTTP {response.status}."
                    retry_window = _retry_after(response.headers, at) or 0
                else:
                    body = response.body
                    payload = _decode(body)
                    verdict = normalize(provider, payload, acquired_at=_utc(at), live=True)
                    if provider == "sec" and str(payload.get("cik")).zfill(10) != normalized_cik:
                        raise ValueError("SEC response CIK does not match the requested scope.")
                    if verdict["state"] == "invalid":
                        raise ValueError("Provider response has no valid records.")
                    old_version = (entry.get("snapshot") or {}).get("source_version")
                    new_version = verdict.get("source_version")
                    if old_version and new_version and stamp(new_version) < stamp(old_version):
                        raise ValueError("Upstream feed version moved backwards.")
                    entry.update(snapshot=verdict, verified_at=_utc(at),
                                 attempt=_attempt("success", at, observed_empty=verdict["state"] == "missing"),
                                 upstream={"url": url, "http_status": response.status,
                                           "digest": sha256(body).hexdigest(), "bytes": len(body),
                                           "etag": _header(response.headers, "ETag"),
                                           "last_modified": _header(response.headers, "Last-Modified")})
                    break
            except (TimeoutError, URLError, OSError) as error:
                at = _now(now)
                state, reason = "offline", type(error).__name__
            except (ValueError, UnicodeError, RecursionError, TypeError) as error:
                at = _now(now)
                state, reason = "invalid", str(error)
            transient = state == "offline"
            if transient and index + 1 < policy.maximum_attempts and not retry_window:
                pause(policy.minimum_seconds)
                continue
            entry["attempt"] = _attempt(state, at, reason, retry=max(policy.minimum_seconds, retry_window))
            break
        _save(directory, namespace, entry)
        return _result(provider, namespace, entry, at)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", nargs="?", choices=tuple(POLICY))
    parser.add_argument("--cache", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--cik")
    parser.add_argument("--contact")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--file", type=Path)
    mode.add_argument("--refresh", action="store_true")
    mode.add_argument("--dashboard", action="store_true")
    parser.add_argument("--force", action="store_true", help="Bypass fresh cache, still honor rate limits.")
    args = parser.parse_args()
    try:
        if args.dashboard:
            result = source_dashboard(args.cache)
        elif args.file and args.provider:
            with args.file.open("rb") as stream:
                result = store_snapshot(args.cache, args.provider, stream.read(LIMIT + 1), cik=args.cik)
        elif args.refresh and args.provider:
            result = refresh(args.cache, args.provider, cik=args.cik, contact=args.contact, force=args.force)
        elif args.provider:
            result = source_status(args.cache, args.provider, cik=args.cik)
        else:
            parser.error("Choose a provider or --dashboard.")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
