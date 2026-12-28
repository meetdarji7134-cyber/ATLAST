"""Opt-in GDELT DOC headline discovery. No article fetching, fact verification or inferred event time.

See https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/ for the ArtList protocol.
A location is a headline mention, never the publisher's address or proof of an incident.
"""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from http.client import HTTPException
import json
import re
from urllib.parse import urlencode, urlsplit, parse_qsl, urlunsplit

from source_cache import _https, _load, _lock, _save

CACHE = "gdelt-headlines"
URL = "https://api.gdeltproject.org/api/v2/doc/doc?" + urlencode({
    "query": '(Cuba OR Portugal OR Netherlands OR "trade agreement" OR "port closure" OR earthquake OR sanctions OR "ceasefire") sourcelang:english',
    "mode": "ArtList", "maxrecords": 100, "format": "json", "timespan": "6h", "sort": "DateDesc"
})
LOCATIONS = {
    "Portugal": r"Portugal|Portuguese|Lisbon|Porto|Faro",
    "Netherlands": r"Netherlands|Dutch|Amsterdam|Rotterdam|Eindhoven",
    "Cuba": r"Cuba|Cuban|Havana",
}
TOPICS = {
    "Natural hazards": r"earthquake|quake|storm|flood\w*|tsunami|hurricane",
    "Transport": r"airport|flights?|shipping|port closure|airspace",
    "Trade": r"trade|tariffs?|sanctions?|exports?|imports?",
    "Diplomacy": r"ceasefire|diploma\w*|negotiations?|treaty|talks|embassy",
}


def _now():
    return datetime.now(timezone.utc)


def _timestamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("A timezone-aware news cutoff is required.")
    return value.astimezone(timezone.utc)


def _iso(value):
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _headline(article, now):
    if not isinstance(article, dict):
        return None
    url, title = article.get("url"), article.get("title")
    if not isinstance(url, str) or not isinstance(title, str) or len(url)>2048 or len(title)>400:
        return None
    if not url.isascii() or not url.isprintable() or re.search(r'[\s<>"\\]', url):
        return None
    title = " ".join(title.split())
    if not title.isprintable() or len(title)<5:
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username is not None or parts.port not in (443,None)
                or not re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}",host)
                or host.endswith((".local",".localhost",".internal"))):
            return None
        params = [(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True,max_num_fields=50)
                  if not k.lower().startswith("utm_") and k.lower() not in ("fbclid","gclid")]
        canonical = urlunsplit(("https",host,parts.path,urlencode(sorted(params)),""))
        seen = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        if seen > now or now - seen > timedelta(hours=7):
            return None
    except (ValueError,KeyError,TypeError):
        return None

    def tags(patterns):
        return [name for name, pattern in patterns.items() if re.search(r"\b(?:"+pattern+r")\b",title,re.I)]

    return {"id":"gdelt-"+sha256(canonical.encode()).hexdigest()[:24],
            "title":title,"url":url,"source":host.removeprefix("www."),
            "available_at":_iso(now),"seen_at":_iso(seen),"topic":next(iter(tags(TOPICS)),"World"),
            "country":", ".join(tags(LOCATIONS)) or "Global", "status":"Unverified report"}


def read(directory, cutoff=None):
    """Local only. Previously unseen headlines cannot appear in historical replays."""
    limit = _iso(_timestamp(cutoff) if cutoff is not None else _now())
    return [row for row in _load(directory,CACHE).get("rows",[]) if row["available_at"] <= limit]


def refresh(directory):
    """Return up to 500 headlines, newest acquisition first. Never replace cache on failure."""
    with _lock(directory,CACHE):
        cache = _load(directory,CACHE)
        now = _now()
        if cache and timedelta() <= now - _timestamp(cache["checked"]) < timedelta(minutes=5):
            return read(directory,now)
        try:
            response = _https(URL,{"Accept":"application/json","User-Agent":"ATLAS-local/3.1"},8)
            if response.status != 200 or len(response.body)>1_000_000:
                raise ValueError
            data = json.loads(response.body)
            articles = data["articles"]
            if not isinstance(articles,list) or len(articles)>100:
                raise ValueError
            now = _now()
            rows = [row for item in articles if (row := _headline(item,now))]
            if articles and not rows:
                raise ValueError
        except (HTTPException,OSError,ValueError,TypeError,KeyError,RecursionError) as error:
            raise ValueError("GDELT refresh failed. Prior headlines retained.") from error
        indexed = {row["id"]:row for row in cache.get("rows",[])}
        for row in rows:
            indexed.setdefault(row["id"],row)
        records = sorted(indexed.values(),key=lambda r:(r["available_at"],r["seen_at"]),reverse=True)[:500]
        _save(directory,CACHE,{"checked":_iso(now),"rows":records})
        return [r for r in records if r["available_at"]<=_iso(now)]
