"""Add regional Natural Earth coastlines from QGIS to the base V3 earth pack.

Usage: python3 build_island_detail.py base.json world_map.gpkg static/v3-earth.json
Requires GDAL Python bindings for rebuilding only. QGIS README_world_map.md
documents the dissolved and generalized Natural Earth 1:10m v4.1.0 geometry.
Keep contiguous land borders together and leave the original global layer intact.
"""
from hashlib import sha256
import json
from pathlib import Path
import argparse

SOURCE = "386bc75f4ac46c329cdc44caff01e2e27385d3d89ca3ded26495090def11f669"
CODES = frozenset("CUB JAM BHS HTI DOM PRI TTO JPN PHL LKA TWN ISL NZL MDG AUS".split())


def augment(data, path):
    from osgeo import ogr
    if sha256(path.read_bytes()).hexdigest() != SOURCE:
        raise ValueError("Unexpected QGIS world_map.gpkg revision")
    ogr.UseExceptions()
    db = ogr.Open(str(path), 0)
    layer = db.GetLayerByName("countries")
    originals = {item["code"]: item for item in data["layers"]["110"]}
    regional = {item["code"]: item for item in data["layers"]["50"]}
    found = set()
    for feature in layer:
        code = feature["ISO_A3"]
        if code not in CODES:
            continue
        rings = []
        for polygon in feature.GetGeometryRef():
            for ring in polygon:
                points = []
                for lng, lat, *_ in ring.GetPoints():
                    point = [round(lng, 4), round(lat, 4)]
                    if not points or point != points[-1]:
                        points.append(point)
                if len(points) >= 4 and points[0] == points[-1]:
                    rings.append(points)
        if not rings or code in found:
            raise ValueError(f"Invalid island data for {code}")
        regional[code] = originals[code] | {"rings": rings}
        found.add(code)
    if found != CODES:
        raise ValueError(f"Missing islands: {CODES - found}")
    data["layers"]["50"] = list(regional.values())
    data["regional_islands"] = {
        "source": "QGIS world_map.gpkg, Natural Earth v4.1.0 1:10m generalized",
        "sha256": SOURCE, "codes": sorted(found),
    }
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "geopackage", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = augment(json.loads(args.base.read_bytes()), args.geopackage)
    args.output.write_text(json.dumps(result, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
