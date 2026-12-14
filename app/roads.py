"""Directed SUMO edge graph. A graph arc represents an allowed turn."""

import math
import xml.etree.ElementTree as ET
from datetime import date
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
    "Автобус": (10, 3.2, 2.5, 9),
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


ALPHA = {
    "asphalt": 1,
    "paved": 1,
    "concrete": 0.95,
    "paving_stones": 0.8,
    "cobblestone": 0.8,
    "gravel": 0.65,
    "fine_gravel": 0.6,
    "compacted": 0.55,
    "dirt": 0.45,
    "ground": 0.45,
    "unpaved": 0.45,
    "earth": 0.45,
    "sand": 0.35,
}


def group(tags):
    surface = tags.get("surface")
    if surface not in ALPHA:
        return "unknown"
    return "hard" if ALPHA[surface] >= 0.8 else "loose"


def factors(tags, p):
    if not p.get("surface"):
        return 1, 1
    kind = group(tags)
    if kind == "unknown":
        return p.get("unknownSpeed", 1), 1
    return p.get(
        {
            "unpaved": "ground",
            "earth": "ground",
            "dirt": "ground",
            "cobblestone": "paving_stones",
        }.get(tags["surface"], tags["surface"]),
        ALPHA[tags["surface"]],
    ), p.get("roughCost", 1.15) if kind == "loose" else 1


def build(graph, profile, blocked, params=None):
    g = nx.DiGraph()
    for k, d in graph.nodes(data=True):
        if k not in blocked and allowed(d["tags"], profile):
            alpha, beta = factors(d["tags"], params or {})
            g.add_node(k, **dict(d, speed=d["speed"] * alpha, beta=beta))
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
    metres = seconds = weighted = 0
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
        weighted += length * d["beta"] + junction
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
                group=group(tags),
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
    return [round(metres, 2), math.ceil(seconds), coords, segments, weighted]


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
        main = set(nx.shortest_path(g, x, y, weight="sec"))
        p = nx.shortest_path(
            g, x, y, weight=lambda a, b, d: d["sec"] * (2 if b in main else 1)
        )
        if tuple(p) not in seen:
            seen.add(tuple(p))
            yield p
        # A high-cost detour can survive the overlap penalty. Try a bounded
        # set of single-edge exclusions, never invent a second route.
        if len(seen) == 1:
            for a, b in list(zip(p, p[1:]))[:8]:
                if g.out_degree(a) < 2:
                    continue
                try:
                    other = nx.shortest_path(
                        g,
                        x,
                        y,
                        weight=lambda u, v, d: None if (u, v) == (a, b) else d["sec"],
                    )
                except nx.NetworkXNoPath:
                    continue
                yield other
                break


@lru_cache(maxsize=12)
def graph_for(key, checksum, profile, blocked, coeff):
    g, stops, xy = network(key, checksum)
    return build(g, profile, blocked, dict(coeff)), stops, xy


@lru_cache(maxsize=8192)
def alternative(config, a, b):
    g, s, xy = graph_for(*config)
    if a not in s or b not in s or a == b:
        return []
    x, y = s[a]["edge"], s[b]["edge"]
    if x == y and s[a]["offset"] >= s[b]["offset"]:
        if x not in g:
            return []
        # A distinct sink forces a legal return via incoming turns.
        loop = g.copy()
        for k, d in g.pred[x].items():
            loop.add_edge(k, "sink", **d)
        return [describe(g, s, xy, a, b, p[:-1] + [x]) for p in paths(loop, x, "sink")]
    return [describe(g, s, xy, a, b, p) for p in paths(g, x, y)]


def config(info, v):
    p = info["params"]
    return (
        info["network"],
        info["hash"],
        PROFILES.get(v.get("kind"), PROFILES["Легковой"]),
        (p["closure"],)
        if p.get("closure") and p["validUntil"] >= date.today().isoformat()
        else (),
        tuple(
            (k, p[k])
            for k in (*ALPHA, "surface", "unknownSpeed", "roughCost")
            if k in p
        ),
    )


def weighted(leg):
    return leg[4] if len(leg) > 4 else leg[0]


def cover(leg):
    return " · ".join(
        f"{label} {sum(seg['metres'] for seg in leg[3] if seg['group'] == name):.0f} м"
        for name, label in (
            ("hard", "Твёрдое"),
            ("loose", "Рыхлое"),
            ("unknown", "Нет данных"),
        )
    )


def charge(leg, v):
    return weighted(leg) * float(v["km"]) / 1000 + leg[1] * float(v["hour"]) / 3600


def choices(info, v, a, b):
    legs = alternative(config(info, v), a, b)
    # Keep the direct baseline tied to the fastest admissible path.
    return sorted(legs, key=lambda l: (charge(l, v), l[1]))


class Matrix:
    def __init__(self, info):
        self.info = info
        self.cache = {}

    def leg(self, v, a, b, fast=False):
        if a == b:
            return [0, 0, [], []]
        key = (v.get("kind"), v["km"], v["hour"], a, b, fast)
        if key not in self.cache:
            legs = choices(self.info, v, a, b)
            self.cache[key] = (
                (min(legs, key=lambda l: l[1]) if fast else legs[0]) if legs else None
            )
        return self.cache[key]


def leg(m, v, a, b, fast=False):
    if isinstance(m, Matrix):
        return m.leg(v, a, b, fast)
    return m.get(a, {}).get(b)
