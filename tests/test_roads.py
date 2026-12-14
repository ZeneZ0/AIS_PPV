import networkx as nx
import pytest
from shapely.geometry import LineString

from app import geo, roads

CAR = roads.PROFILES["Легковой"]


def sample(**tags):
    g = nx.DiGraph()
    for k in "abcd":
        g.add_node(
            k,
            length=100,
            speed=10,
            line=LineString([(0, 0), (100, 0)]),
            tags=tags if k == "b" else {},
        )
    for a, b in ("ab", "bc", "ad", "dc"):
        g.add_edge(a, b, junction=0, signal=False)
    return g


def test_direction_entry_turn():
    g = sample()
    assert not list(roads.paths(roads.build(g, CAR, ()), "c", "a"))
    g.remove_edge("b", "c")
    assert list(roads.paths(roads.build(g, CAR, ()), "a", "c")) == [["a", "d", "c"]]
    h = roads.build(sample(motor_vehicle="no"), CAR, ["d"])
    assert not list(roads.paths(h, "a", "c"))


@pytest.mark.parametrize("limit,value", list(zip(roads.LIMITS, [3, 2, 2, 6])))
def test_envelope(limit, value):
    tags = {limit: str(value)}
    assert roads.allowed(tags, CAR)
    assert not roads.allowed(tags, roads.PROFILES["Микроавтобус"])


def test_distinct_and_closure():
    g = sample()
    assert len({tuple(p) for p in roads.paths(roads.build(g, CAR, ()), "a", "c")}) == 2
    assert list(roads.paths(roads.build(g, CAR, ["d"]), "a", "c")) == [["a", "b", "c"]]


def test_surface():
    def leg(on):
        g = roads.build(
            sample(surface="ground"),
            CAR,
            [],
            dict(surface=on, ground=0.5, roughCost=1.2),
        )
        return roads.describe(
            g,
            {"a": dict(offset=50), "c": dict(offset=50)},
            lambda x, y: (x, y),
            "a",
            "c",
            ["a", "b", "c"],
        )

    a, b = leg(0), leg(1)
    assert a[:2] == [200, 20] and b[:2] == [200, 30]
    assert b[4] == 220 and a[4] == 200
    assert roads.factors({}, dict(surface=1, unknownSpeed=0.8)) == (0.8, 1)


def test_balei():
    i = dict(network="baley", hash=geo.verify("baley"), params={})
    v = dict(km=15, hour=250)
    a, b = "11492443746", "11492443748"
    assert roads.choices(i, v, a, b)[0][0] > roads.choices(i, v, b, a)[0][0]
    a, b = "2124712609", "11492443732"
    l = roads.choices(i, v, a, b)[0]
    assert l[0] == pytest.approx(959.33, abs=0.1)
    assert all(
        x["speed"] <= min(50, roads.number(x["limits"].get("maxspeed")) + 0.05)
        for x in l[3]
    )
    i["params"] = dict(closure=l[3][0]["edge"], validUntil="2099-12-31")
    assert not roads.choices(i, v, a, b)


def test_osm_turns_and_caps():
    import xml.etree.ElementTree as ET

    graph, _, _ = roads.network("baley", geo.verify("baley"))
    relations = ET.parse(geo.network("baley") / "source.osm").findall("relation")
    pairs = set()
    for rel in relations:
        if rel.find('tag[@k="restriction"]') is None:
            continue
        ways = {m.get("role"): m.get("ref") for m in rel.findall("member")}
        pairs.add((ways["from"], ways["to"]))

    def way(k):
        return k.lstrip("-").split("#")[0]

    assert len(pairs) == 6
    assert not pairs.intersection((way(a), way(b)) for a, b in graph.edges)
    for _, d in graph.nodes(data=True):
        assert d["speed"] <= roads.number(d["tags"].get("maxspeed")) / 3.6


def test_missing_database(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1:1/unreachable")
    assert TestClient(app).get("/api/public").status_code == 503
