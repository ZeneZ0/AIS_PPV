"""Directed SUMO edge graph. A graph arc represents an allowed turn."""

import math
import xml.etree.ElementTree as ET
from functools import lru_cache
import networkx as nx
from pyproj import Transformer
from shapely.geometry import LineString
from shapely.ops import substring
from . import geo

# Illustrative dimensions in tonnes and metres, not measurements of the fleet.
PROFILES = {
    "Легковой": (1.8, 1.6, 1.8, 4.5),
    "Минивэн": (2.6, 2, 1.95, 5),
    "Микроавтобус": (4.5, 2.8, 2.2, 7),
}
LIMITS = ("maxweight", "maxheight", "maxwidth", "maxlength")


def number(x):
    try:
        v = float(x)
        return v if math.isfinite(v) and v > 0 else math.inf
    except (TypeError, ValueError):
        return math.inf


def allowed(tags, profile):
    return not (
        any(
            tags.get(k) in {"no", "private", "agricultural", "forestry"}
            for k in ("access", "vehicle", "motor_vehicle", "motorcar")
        )
        or any(v > number(tags.get(k)) for v, k in zip(profile, LIMITS))
    )


@lru_cache(maxsize=3)
def network(key, checksum):
    folder = geo.network(key)
    if geo.verify(key) != checksum:
        raise ValueError("Версия сети не совпадает с БД")
    osm = ET.parse(folder / "source.osm")
    ways = {
        w.get("id"): {t.get("k"): t.get("v") for t in w.findall("tag")}
        for w in osm.findall("way")
    }
    net = ET.parse(folder / "network.net.xml")
    loc = net.find("location")
    ox, oy = map(float, loc.get("netOffset").split(","))
    convert = Transformer.from_crs(
        loc.get("projParameter"), "EPSG:4326", always_xy=True
    )
    graph = nx.DiGraph()
    lanes = {l.get("id"): float(l.get("length")) for l in net.iter("lane")}
    for e in net.findall("edge"):
        k = e.get("id")
        if k.startswith(":"):
            continue
        lane = next(
            (
                l
                for l in e.findall("lane")
                if "passenger" not in l.get("disallow", "").split()
                and "all" not in l.get("disallow", "").split()
                and ("allow" not in l.attrib or "passenger" in l.get("allow").split())
            ),
            None,
        )
        if lane is None:
            continue
        tags = ways.get(k.lstrip("-").split("#")[0], {})
        points = [tuple(map(float, p.split(","))) for p in lane.get("shape").split()]
        graph.add_node(
            k,
            length=float(lane.get("length")),
            speed=min(
                13.89, float(lane.get("speed")), number(tags.get("maxspeed")) / 3.6
            ),
            tags=tags,
            line=LineString(points),
        )
    for c in net.findall("connection"):
        a, b = c.get("from"), c.get("to")
        if a in graph and b in graph:
            graph.add_edge(
                a, b, junction=lanes.get(c.get("via"), 0), signal=bool(c.get("tl"))
            )
    return (
        graph,
        geo.read(folder / "stops.json"),
        lambda x, y: convert.transform(x - ox, y - oy),
    )


def build(graph, profile, blocked):
    g = nx.DiGraph()
    for k, d in graph.nodes(data=True):
        if k not in blocked and allowed(d["tags"], profile):
            g.add_node(k, **d)
    for a, b, d in graph.edges(data=True):
        if a in g and b in g:
            node = g.nodes[b]
            dist = node["length"] + d["junction"]
            sec = (
                node["length"] / node["speed"]
                + d["junction"] / 8
                + (12 if d["signal"] else 0)
            )
            g.add_edge(
                a, b, dist=dist, sec=sec, signal=d["signal"], junction=d["junction"]
            )
    return g


def describe(g, stops, xy, a, b, path):
    first, last = stops[a], stops[b]
    metres = seconds = 0
    coords = []
    segments = []
    for i, k in enumerate(path):
        d = g.nodes[k]
        tags = d["tags"]
        turn = g[path[i - 1]][k] if i else {}
        lo = 0 if i else first["offset"]
        hi = d["length"] if i < len(path) - 1 else last["offset"]
        length = hi - lo
        if length < 0:
            raise ValueError("Неверное направление привязки")
        junction = turn.get("junction", 0)
        metres += length + junction
        seconds += (
            length / d["speed"] + junction / 8 + (12 if turn.get("signal") else 0)
        )
        shape = substring(
            d["line"], lo / d["length"], hi / d["length"], normalized=True
        )
        pts = [[round(v, 7) for v in xy(x, y)] for x, y in shape.coords]
        coords.extend(pts)
        segments.append(
            dict(
                edge=k,
                points=pts,
                metres=round(length + junction, 2),
                surface=tags.get("surface", "unknown"),
                speed=round(d["speed"] * 3.6, 1),
                signal=bool(turn.get("signal")),
                limits={
                    t: tags[t]
                    for t in (*LIMITS, "maxspeed", "oneway", "access", "motor_vehicle")
                    if t in tags
                },
            )
        )
    return [round(metres, 2), math.ceil(seconds), coords, segments]


def paths(g, x, y):
    seen = set()
    for weight in ("sec", "dist"):
        try:
            p = nx.shortest_path(g, x, y, weight=weight)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return
        if tuple(p) not in seen:
            seen.add(tuple(p))
            yield p
    if len(seen) < 3:
        main = set(next(iter(seen)))
        p = nx.shortest_path(
            g, x, y, weight=lambda a, b, d: d["sec"] * (2 if b in main else 1)
        )
        if tuple(p) not in seen:
            yield p
