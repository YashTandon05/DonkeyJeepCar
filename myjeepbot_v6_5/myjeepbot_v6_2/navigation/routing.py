"""Candidate pedestrian routes only. This module has no connection to the vehicle."""

import gzip
import itertools
import json
import math
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any

import networkx as nx

Point = tuple[float, float]


# OSM IDs are positive. These temporary nodes exist only for one preview.
START_NODE = -1
PIN_NODE = -2
# Local ellipsoid scale at UCSD in longitude, latitude order.
METRES_PER_DEGREE = (93580, 110910)


def displacement(a: Point, b: Point) -> Point:
    east, north = METRES_PER_DEGREE
    return (b[0] - a[0]) * east, (b[1] - a[1]) * north


def distance(a: Point, b: Point) -> float:
    return math.hypot(*displacement(a, b))


class MatchFailure(Enum):
    OFF_NETWORK = "off_network"
    AMBIGUOUS_START = "ambiguous_start"


@dataclass(frozen=True)
class Match:
    a: int
    b: int
    point: Point
    offset: float


def projection(p: Point, a: Point, b: Point) -> Point:
    dx, dy = displacement(a, b)
    px, py = displacement(a, p)
    dot = px * dx + py * dy
    t = min(1.0, max(0.0, dot / (dx * dx + dy * dy)))
    return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])


class Campus:
    def __init__(self, data: dict[str, Any]):
        self.data = data
        self.points = {int(k): tuple(v) for k, v in data["nodes"].items()}
        self.stops = {s["id"]: s["node"] for s in data["stops"]}
        self.graph: nx.DiGraph[int] = nx.DiGraph()
        for a, b, way, oneway, crossing in data["layers"]["paths"]:
            attrs = {
                "length": distance(self.points[a], self.points[b]),
                "way": way,
                "crossing": crossing,
            }
            self.graph.add_edge(a, b, **attrs)
            if not oneway:
                self.graph.add_edge(b, a, **attrs)

    def match(self, point: Point, limit: float, *, start: bool = False) -> Match | MatchFailure:
        nearby = []
        for a, b, *_ in self.data["layers"]["paths"]:
            q = projection(point, self.points[a], self.points[b])
            offset = distance(point, q)
            if offset <= limit:
                nearby.append(Match(a, b, q, offset))
        if not nearby:
            return MatchFailure.OFF_NETWORK
        best = min(nearby, key=lambda m: m.offset)
        # Treat a common junction as one choice, but never choose between parallel paths.
        if start and any(
            m.offset - best.offset < 0.75 and distance(m.point, best.point) > 1.5 for m in nearby
        ):
            return MatchFailure.AMBIGUOUS_START
        return best

    def endpoint(self, match: Match, virtual_id: int) -> int:
        # Reuse a junction even if the segment used to locate it is filtered out.
        for node in (match.a, match.b):
            if distance(match.point, self.points[node]) < 0.001:
                return node
        return virtual_id

    def preview(
        self, origin: Point, stop_id: str | None, pin: Point | None, avoid_crossings: bool = False
    ) -> dict[str, Any]:
        start = self.match(origin, 8, start=True)
        if isinstance(start, MatchFailure):
            return {"status": start.value}
        if pin is not None:
            end = self.match(pin, 15)
            if isinstance(end, MatchFailure):
                return {"status": end.value}
            target = self.endpoint(end, PIN_NODE)
            goal = end.point
        else:
            assert stop_id is not None
            target = self.stops[stop_id]
            goal = self.points[target]
            end = None
        offsets = {
            "start_offset_m": round(start.offset, 1),
            "stop_offset_m": round(end.offset, 1) if end else 0,
        }
        if distance(start.point, goal) < 0.1:
            return {
                "status": "already_there",
                "distance_m": 0,
                **offsets,
                "geometry": {"type": "Point", "coordinates": goal},
            }

        # Add partial edges on a private copy, leaving the shared graph immutable.
        graph = self.graph.copy()
        if avoid_crossings:
            graph.remove_edges_from(
                (a, b) for a, b, attr in self.graph.edges(data=True) if attr["crossing"]
            )
        source = self.endpoint(start, START_NODE)
        points = {**self.points, START_NODE: start.point, PIN_NODE: goal}

        def partial_edge(u: int, v: int, segment: dict[str, Any]) -> None:
            attrs = {**segment, "length": distance(points[u], points[v])}
            graph.add_edge(u, v, **attrs)

        if source == START_NODE:
            for a, b in [(start.a, start.b), (start.b, start.a)]:
                if graph.has_edge(a, b):
                    partial_edge(source, b, graph[a][b])
        if end and target == PIN_NODE:
            for a, b in [(end.a, end.b), (end.b, end.a)]:
                if not graph.has_edge(a, b):
                    continue
                partial_edge(a, target, graph[a][b])
                if (
                    source == START_NODE
                    and {a, b} == {start.a, start.b}
                    and distance(points[a], start.point) < distance(points[a], goal)
                ):
                    partial_edge(source, target, graph[a][b])

        try:
            length, path = nx.bidirectional_dijkstra(graph, source, target, weight="length")
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return {"status": "no_route"}
        coords = [points[node] for node in path]
        edges = [graph[a][b] for a, b in itertools.pairwise(path)]
        return {
            "status": "preview",
            "distance_m": round(length, 1),
            "geometry": {"type": "LineString", "coordinates": coords},
            "crossings": [
                p
                for i, (p, e) in enumerate(zip(coords, edges))
                if e["crossing"] and (i == 0 or not edges[i - 1]["crossing"])
            ],
            "way_ids": [e["way"] for e in edges],
            **offsets,
        }


@lru_cache(maxsize=1)
def campus() -> Campus:
    path = Path(__file__).with_name("campus.json.gz")
    return Campus(json.loads(gzip.decompress(path.read_bytes())))
