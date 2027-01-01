"""V3 UI delivery and loopback location API adapters."""

from html import escape
from pathlib import Path

from store import StoreError

ASSETS = {
    "detail.js":"text/javascript",
    "mosaic.jpg":"image/jpeg",
    "field.js":"text/javascript",
    "regions.json":"application/json","layers.css":"text/css",
    "studio.css":"text/css", "country.js":"text/javascript",
    "signals.js": "text/javascript",
    "signals.css": "text/css",
    "v3-workbench.css": "text/css",
    "v3-workbench.js": "text/javascript",
    "v3-views.js": "text/javascript",
    "v3-map.js": "text/javascript",
    "v3-map.css": "text/css",
    "v3-earth.json": "application/json",
    "v3-mark.svg": "image/svg+xml",
}
SHELL = Path(__file__).resolve().parents[1].joinpath("static") / "v3-workbench.html"


def interface(csrf):
    return SHELL.read_text(encoding="utf-8").replace("__ATLAS_CSRF__", escape(csrf, quote=True))


def locations(handler, path, fields):
    from location_intelligence import answer_location, briefing, catalog
    from world_http import get_world

    if path == "/api/locations":
        if fields:
            raise StoreError(400, "The location catalog takes no query parameters.")
        return handler.json(catalog())
    if not fields.get("location") or ("q" in fields and path != "/api/locations/analyst"):
        raise StoreError(400, "Choose a location and a valid location request.")
    world = get_world(handler.server)
    snapshot = world.snapshot(fields.get("cutoff") or None)
    data = briefing(fields["location"], snapshot["cutoff"], cache_directory=handler.server.source_directory,
                    world_snapshot=snapshot)
    if path == "/api/locations/analyst":
        question = fields.get("q", "").strip()
        if not 1 <= len(question) <= 420:
            raise StoreError(400, "Enter a question of at most 420 characters.")
        return handler.json(answer_location(data, question))
    return handler.json(data)


def source_health(handler):
    from location_sources import health_dashboard
    from source_cache import source_dashboard

    directory = handler.server.source_directory
    rows = source_dashboard(directory) + health_dashboard(directory)
    return handler.json({"format": "atlas.source-health.v3", "providers": rows})
