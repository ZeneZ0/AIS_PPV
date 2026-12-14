"""Reproducible, offline OSRM cache. All geometry is longitude, latitude."""

import hashlib
import json
import math
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, obj):
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
    )
    t.replace(p)


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def network(key):
    if not key.replace("-", "").replace("_", "").isalnum():
        raise ValueError("Недопустимый код сети")
    return ROOT / "networks" / key


def prepare(key):
    import networkx as nx
    import osmnx as ox
    import sumolib

    folder = network(key)
    cfg = read(folder / "config.json")
    src = folder / "source.osm"
    net = folder / "network.net.xml"
    graph = ox.graph_from_xml(src, simplify=False, retain_all=True)
    valid = {
        "residential",
        "service",
        "unclassified",
        "primary",
        "secondary",
        "tertiary",
        "trunk",
        "living_street",
    }
    graph.remove_edges_from(
        [
            (a, b, k)
            for a, b, k, d in graph.edges(keys=True, data=True)
            if d.get("highway") not in valid
            or d.get("access") in ("no", "private")
            or d.get("motor_vehicle") == "no"
        ]
    )
    component = max(nx.strongly_connected_components(graph), key=len)
    print("OSMnx:", len(graph), len(component))
    subprocess.run(
        [
            "netconvert",
            "--osm-files",
            str(src),
            "--keep-edges.by-vclass",
            "passenger",
            "--remove-edges.isolated",
            "--geometry.remove",
            "--junctions.join",
            "--output-file",
            str(net),
        ],
        check=True,
    )
    sn = sumolib.net.readNet(str(net))
    edges = [e for e in sn.getEdges() if e.allows("passenger") and e.getLength() > 14]
    sg = nx.DiGraph(
        (e.getID(), d.getID())
        for e in edges
        for d in e.getOutgoing()
        if d.allows("passenger")
    )
    scc = max(nx.strongly_connected_components(sg), key=len)
    ways = []
    stops = {}
    root = ET.parse(src).getroot()

    def tags(i):
        return {j.get("k"): j.get("v") for j in i.findall("tag")}

    nodes = {n.get("id"): n for n in root.findall("node")}

    def pos(i):
        return [float(nodes[i].get(k)) for k in ("lon", "lat")]

    lines = {
        m.get("ref")
        for r in root.findall("relation")
        if tags(r).get("route") == "bus"
        for m in r.findall("member")
        if m.get("type") == "node"
    }
    for w in root.findall("way"):
        t = tags(w)
        kind = t.get("highway") or (
            "building"
            if "building" in t
            else t.get("natural")
            or t.get("waterway")
            or t.get("landuse")
            or t.get("leisure")
        )
        if kind:
            ways.append(
                [kind, t.get("name", ""), [pos(n.get("ref")) for n in w.findall("nd")]]
            )
    for raw in cfg["stops"]:
        i = str(raw)
        tag = tags(nodes[i])
        point = pos(i)
        if tag.get("highway") != "bus_stop" or i not in lines:
            raise ValueError("Нет подтверждения парой признаков OSM: " + i)
        xy = sn.convertLonLat2XY(*point)
        d, edge = min(
            ((e.getClosestLanePosDist(xy)[2], e) for e in edges if e.getID() in scc),
            key=lambda x: x[0],
        )
        if d > 80:
            raise ValueError((i, d))
        name = tag["name"]
        if name == "Склады":
            name += " (запад)" if point[0] < 116.63 else " (север)"
        stops[i] = dict(
            name=name,
            point=point,
            edge=edge.getID(),
            offset=max(7, min(edge.getLength() - 3, edge.getClosestLanePosDist(xy)[1])),
            snap=round(d, 1),
        )

    def coord(a):
        return ",".join(map(str, stops[a]["point"]))

    matrix = {}
    with httpx.Client(
        base_url=os.environ["OSRM_URL"], trust_env=False, timeout=10
    ) as client:
        table = (
            client.get(
                "/table/v1/driving/"
                + ";".join(map(coord, stops))
                + "?annotations=distance,duration"
            )
            .raise_for_status()
            .json()
        )
        for i, a in enumerate(stops):
            matrix[a] = {}
            for j, b in enumerate(stops):
                if i == j:
                    matrix[a][b] = [0, 0, [stops[a]["point"]]]
                    continue
                if table["durations"][i][j] is None:
                    continue
                res = (
                    client.get(
                        "/route/v1/driving/"
                        + coord(a)
                        + ";"
                        + coord(b)
                        + "?geometries=geojson&overview=full"
                    )
                    .raise_for_status()
                    .json()
                )
                path = res["routes"][0]
                if (
                    max(p["distance"] for p in res["waypoints"]) > 80
                    or path["distance"] <= 0
                ):
                    raise ValueError((a, b))
                matrix[a][b] = [
                    path["distance"],
                    math.ceil(path["duration"]),
                    path["geometry"]["coordinates"],
                ]
    if len(stops) < 2 or any(len(row) != len(stops) for row in matrix.values()):
        raise ValueError("Выберите взаимно достижимые остановки")
    write(folder / "roads.json", ways)
    write(folder / "matrix.json", matrix)
    write(folder / "stops.json", stops)
    files = {
        p: digest(folder / p)
        for p in (
            "source.osm",
            "network.net.xml",
            "matrix.json",
            "stops.json",
            "config.json",
            "roads.json",
        )
    }
    write(folder / "manifest.json", files)
    print(key, len(stops), len(stops) ** 2, files)


def verify(key):
    p = network(key)
    files = read(p / "manifest.json")
    for f in (
        "source.osm",
        "network.net.xml",
        "matrix.json",
        "stops.json",
        "config.json",
        "roads.json",
    ):
        if digest(p / f) != files[f]:
            raise ValueError("Изменились файлы сети: " + f)
    return digest(p / "manifest.json")


@lru_cache(maxsize=6)
def matrix(key, checksum):
    if verify(key) != checksum:
        raise ValueError("Версия сети не совпадает с БД")
    return read(network(key) / "matrix.json")


if __name__ == "__main__":
    prepare(sys.argv[1])
