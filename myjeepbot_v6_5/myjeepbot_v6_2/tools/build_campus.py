"""Rebuild the offline path inventory from an Overpass JSON snapshot.

Run on a workstation with shapely installed. See docs/dashboard.md for the data license.
"""

import argparse
import gzip
import itertools
import json
from pathlib import Path

import networkx as nx
from shapely.geometry import LineString, Point, Polygon, box

WEST, SOUTH, EAST, NORTH = -117.248, 32.866, -117.219, 32.893
BBOX = f"({SOUTH},{WEST},{NORTH},{EAST})"
QUERY = f"""[out:json][timeout:90];(
  way["highway"]{BBOX};
  node["barrier"]{BBOX};
  node["highway"="crossing"]{BBOX};
  way["building"]{BBOX};
  way["natural"~"^(wood|scrub|water|grassland)$"]{BBOX};
  way["landuse"~"^(grass|forest|meadow)$"]{BBOX};
  way["leisure"~"^(pitch|park|garden)$"]{BBOX};
  wr["amenity"="university"]{BBOX};
);out geom;"""
CAMPUS_WAY = 25822522
OUTPUT = Path(__file__).resolve().parents[1] / "navigation" / "campus.json.gz"
ROADS = {
    "service",
    "residential",
    "living_street",
    "unclassified",
    "tertiary",
    "secondary",
    "primary",
    "motorway",
    "motorway_link",
    "primary_link",
    "secondary_link",
}
PATHS = {"footway", "path", "pedestrian", "cycleway"}
PLACES = {
    159385495: ("Geisel Library", "Library"),
    31819709: ("Price Center", "Student center"),
    31816297: ("Mandeville Center", "Arts"),
    31816858: ("Center Hall", "Classrooms"),
    31818824: ("Jacobs Hall", "Engineering"),
    38561158: ("Computer Science & Engineering", "CSE"),
    38561159: ("Atkinson Hall", "Calit2"),
    918376054: ("Franklin Antonio Hall", "Engineering"),
    31816488: ("RIMAC Arena", "Recreation"),
    31842034: ("Great Hall", "International House"),
    31842038: ("Galbraith Hall", "Revelle College"),
    42854054: ("WongAvery Library", "Library"),
    1072534876: ("Epstein Family Amphitheater", "Arts"),
    31819686: ("Canyonview Aquatic Center", "Recreation"),
    821246683: ("Tata Hall", "Sciences"),
    1423937817: ("Triton Welcome Center", "Visitor services"),
    139958506: ("Student Center", "Student services"),
    37970817: ("Revelle Plaza", "Plaza"),
    830832356: ("Warren Mall", "Walkway"),
    455157523: ("Library Walk", "Central walkway"),
    37983520: ("Ridge Walk", "West walkway"),
}


def point(p):
    return round(p["lon"], 7), round(p["lat"], 7)


def context_layer(tags):
    if tags.get("building") and tags["building"] != "no":
        return "buildings"
    if tags.get("natural") == "water":
        return "water"
    if tags.get("natural") in {"scrub", "wood"} or tags.get("landuse") == "forest":
        return "groves"
    if tags.get("landuse") in {"grass", "meadow"} or tags.get("leisure") in {
        "park",
        "pitch",
        "garden",
    }:
        return "lawns"
    if tags.get("highway") in ROADS:
        return "roads"
    if tags.get("area") == "yes" and tags.get("highway") == "pedestrian":
        return "plazas"
    return None


def candidate(tags):
    kind = tags.get("highway")
    return (
        kind in PATHS
        and tags.get("area") != "yes"
        and tags.get("indoor") != "yes"
        and tags.get("location") != "indoor"
        and tags.get("foot") not in {"private", "no"}
        and tags.get("access") not in {"private", "no", "customers", "emergency"}
        and tags.get("vehicle") != "no"
        and tags.get("motor_vehicle") != "no"
        and tags.get("surface") not in {"sand", "dirt", "ground", "unpaved", "gravel", "earth"}
        and (kind != "cycleway" or tags.get("foot") in {"designated", "yes"})
    )


def blocked(element):
    tags = element.get("tags", {})
    if tags.get("barrier") == "kerb":
        return tags.get("kerb") not in {"lowered", "flush"}
    return "barrier" in tags


def build(snapshot):
    ways = [e for e in snapshot["elements"] if e["type"] == "way"]
    boundary = next(w for w in ways if w["id"] == CAMPUS_WAY)
    campus = Polygon([point(p) for p in boundary["geometry"]]).intersection(
        box(WEST, SOUTH, EAST, NORTH)
    )
    excluded = {e["id"] for e in snapshot["elements"] if e["type"] == "node" and blocked(e)}
    crossings = {
        e["id"]
        for e in snapshot["elements"]
        if e["type"] == "node" and e.get("tags", {}).get("highway") == "crossing"
    }
    road_segments = set()
    for way in ways:
        if way.get("tags", {}).get("highway") in ROADS:
            crossings.update(way["nodes"])
            road_segments.update(frozenset(p) for p in zip(way["nodes"], way["nodes"][1:]))

    layers = {
        key: [] for key in ("buildings", "roads", "plazas", "lawns", "groves", "water", "paths")
    }
    nodes, places = {}, {}
    for way in ways:
        tags = way.get("tags", {})
        coords = [point(p) for p in way["geometry"]]
        layer = context_layer(tags)
        if layer and len(coords) >= 2:
            layers[layer].append(coords)
        if way["id"] in PLACES:
            places[way["id"]] = LineString(coords)
        if not candidate(tags):
            continue
        direction = tags.get("oneway:foot", tags.get("oneway", "no"))
        pairs = list(zip(way["nodes"], coords))
        if direction == "-1":
            pairs.reverse()
        for (a, p), (b, q) in itertools.pairwise(pairs):
            if a in excluded or b in excluded or p == q or not campus.covers(LineString((p, q))):
                continue
            if frozenset((a, b)) in road_segments:
                continue
            crossing = (
                a in crossings
                or b in crossings
                or "crossing" in tags
                or tags.get("footway") == "crossing"
            )
            nodes.setdefault(a, p)
            nodes.setdefault(b, q)
            layers["paths"].append(
                (a, b, way["id"], direction in {"yes", "1", "true", "-1"}, crossing)
            )

    # Choose landmark approaches on the connected path network instead of isolated stubs.
    graph = nx.Graph()
    graph.add_edges_from((a, b) for a, b, *_ in layers["paths"])
    usable = {n for comp in nx.connected_components(graph) if len(comp) >= 25 for n in comp}
    stops = []
    for key, (name, category) in PLACES.items():
        outline = places[key]
        center = outline.centroid
        # Find a path near the footprint. Do not add an edge into the building.
        nearby = [
            (outline.distance(Point(p)), center.distance(Point(p)), node)
            for node, p in nodes.items()
            if node in usable and center.distance(Point(p)) < 0.002
        ]
        close = [(dist + d * 0.15, idx) for dist, d, idx in nearby if dist < 0.00035]
        if close:
            stops.append(
                {
                    "id": str(key),
                    "name": name,
                    "category": category,
                    "node": min(close)[1],
                    "label": [round(center.x, 6), round(center.y, 6)],
                }
            )
    return {
        "revision": snapshot["osm3s"]["timestamp_osm_base"],
        "nodes": nodes,
        "layers": layers,
        "stops": stops,
        "boundary": list(campus.exterior.coords),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--print-query", action="store_true", help="Print the Overpass query and exit"
    )
    mode.add_argument("snapshot", nargs="?", type=Path, help="Overpass JSON snapshot")
    args = parser.parse_args()
    if args.print_query:
        print(QUERY)
        raise SystemExit
    source = json.loads(args.snapshot.read_bytes())
    if source.get("remark"):
        raise ValueError(source["remark"])
    data = build(source)
    OUTPUT.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    print(
        len(data["nodes"]),
        "nodes,",
        len(data["layers"]["paths"]),
        "segments,",
        len(data["stops"]),
        "stops",
    )
