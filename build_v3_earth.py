"""Pack pinned public-domain Natural Earth country features for the offline globe."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

REVISION = "v5.1.2"
SOURCES = {
    110: "6866c877d39cba9c357620878839b336d569f8c662d3cfab4cb1dbe2d39c977f",
    50: "3e458fc036ad0a66411f2c1e6cac49c5d7bfb81cb1123bc513b22511a2b7fdeb",
    10: "239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255",
}
URBAN_DIGEST = "5136ffd816a9b28c0f295e6797b4c03eaa421be80d78b90f542db4a932dd4497"
FOCUS = {"PRT", "NLD", "ESP", "BEL", "DEU", "FRA", "GBR"}
MAINLAND = {"PRT", "NLD"}
METROS = [(-9.1393, 38.7223), (-8.6109, 41.1496), (-7.9308, 37.0194),
          (4.4792, 51.9225), (4.9041, 52.3676), (5.4697, 51.4416)]


def polygons(geometry):
    return geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]


def rounded(ring):
    return [[round(x, 4), round(y, 4)] for x, y in ring]


def simplify(ring, tolerance=.001):
    if len(ring) < 5:
        return ring
    x, y = ring[0]
    dx, dy = ring[-1][0] - x, ring[-1][1] - y
    squared = dx * dx + dy * dy
    furthest, distance = 0, 0
    for index, (longitude, latitude) in enumerate(ring[1:-1], 1):
        along = ((longitude - x) * dx + (latitude - y) * dy) / squared if squared else 0
        along = max(0, min(1, along))
        offset = (longitude - x - along * dx) ** 2 + (latitude - y - along * dy) ** 2
        if offset > distance:
            furthest, distance = index, offset
    if distance <= tolerance * tolerance:
        return [ring[0], ring[-1]]
    return simplify(ring[:furthest + 1], tolerance)[:-1] + simplify(ring[furthest:], tolerance)


def pack(features):
    result = []
    for feature in features:
        props = feature["properties"]
        geometry = feature["geometry"]
        if not geometry:
            continue
        rings = [rounded(ring) for polygon in polygons(geometry) for ring in polygon]
        result.append({
            "code": props["ADM0_A3"],
            "name": props["NAME_LONG"],
            "label": [round(props["LABEL_X"], 3), round(props["LABEL_Y"], 3)],
            "rank": props["LABELRANK"],
            "tone": props["MAPCOLOR7"],
            "rings": rings,
        })
    return result


def load(directory, filename, expected):
    payload = (directory / filename).read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"Input does not match Natural Earth {REVISION}: {filename}")
    return json.loads(payload)["features"]


def metro_shapes(features):
    result = []
    for feature in features:
        if feature["properties"]["area_sqkm"] < 1 or not feature["geometry"]:
            continue
        for shape in polygons(feature["geometry"]):
            points = shape[0]
            low_x, high_x = min(x for x, _ in points), max(x for x, _ in points)
            low_y, high_y = min(y for _, y in points), max(y for _, y in points)
            for longitude, latitude in METROS:
                if low_x <= longitude + .7 and high_x >= longitude - .7 and low_y <= latitude + .5 and high_y >= latitude - .5:
                    result.append([rounded(reduced if len(reduced) >= 4 else ring)
                                   for ring in shape for reduced in [simplify(ring)]])
                    break
    return result


def assemble(directory):
    layers = {}
    for scale, expected in SOURCES.items():
        features = load(directory, f"ne_{scale}m_admin_0_countries.geojson", expected)
        selected = FOCUS if scale == 50 else MAINLAND if scale == 10 else None
        if selected:
            features = [row for row in features if row["properties"]["ADM0_A3"] in selected]
        layers[str(scale)] = pack(features)
    urban = metro_shapes(load(directory, "ne_10m_urban_areas.geojson", URBAN_DIGEST))
    return {"dataset": "Natural Earth admin-0 countries and urban areas", "version": REVISION,
            "layers": layers, "urban": urban}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    content = assemble(args.source_directory)
    args.output.write_text(json.dumps(content, separators=(",", ":"), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
