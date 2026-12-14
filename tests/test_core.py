import pytest

from app.economy import DEFAULT, cost, objective, validate
from app.geo import matrix, verify
from app.routing import Invalid, evaluate, insert, optimise, simulate


def case():
    m = matrix("baley", verify("baley"))
    a, b = list(m)[:2]
    v = dict(
        id=1,
        driver="test",
        capacity=4,
        available=True,
        pos=a,
        load=0,
        km=15,
        hour=200,
        fee=50,
        end=10000,
        route=[],
    )
    r = dict(origin=a, destination=b, ready=0, status="pending", seats=2)
    return [v], {1: r, 2: r.copy()}, m, DEFAULT.copy()


def test_score():
    assert cost(dict(km=10, hour=40, fee=5), 2000, 1800, True) == 45
    assert objective(DEFAULT, 20, 2000, 300, 200, 0) == pytest.approx(1)
    for w in [[1, 1, 1, 1, 1], [-1, 2, 0, 0, 0]]:
        with pytest.raises(ValueError):
            validate(dict(DEFAULT, weights=w))


def test_pair():
    vs, rs, m, p = case()
    for k in rs:
        assert insert(vs, rs, k, m, p, 0)["vehicle"] == 1
    score1, parts = evaluate(vs, rs, m, p, 0)
    assert score1["eta"] == 1 and score1["U"] == 0
    assert optimise(vs, rs, m, p, 0, True)[1]["F"] <= score1["F"]
    rs[2]["seats"] = 3
    with pytest.raises(Invalid):
        evaluate(vs, rs, m, p, 0)


def test_limits():
    vs, rs, m, p = case()
    assert insert(vs, rs, 1, m, p, 901)["vehicle"] is None
    assert not insert(vs, rs, 1, {}, p, 0)["vehicle"]
    vs[0]["end"] = 1
    assert not insert(vs, rs, 1, m, p, 0)["vehicle"]


def test_gis_and_versions():
    for key, n in [("baley", 21), ("baley5", 5)]:
        m = matrix(key, verify(key))
        assert len(m) == n and all(len(row) == n for row in m.values())
        a, b = list(m)[:2]
        assert m[a][b][0] > 300 and m[a][b][1] > 0 and len(m[a][b][2]) > 2
        assert m[a][b] != m[b][a]


def test_arrived_and_onboard():
    vs, rs, m, p = case()
    v = vs[0]
    v.update(load=2, route=[(1, "out")], fixed=1)
    rs[1].update(status="onboard", picked=0, vehicle=1)
    insert(vs, rs, 2, m, p, 0)
    assert v["route"][0] == (1, "out")
    with pytest.raises(Invalid):
        simulate(v, [(2, "in"), (1, "out"), (2, "out")], rs, m, p, 0)
    with pytest.raises(Invalid):
        simulate(v, v["route"], rs, m, p, 800)


def test_heavy():
    vs, rs, m, p = case()
    heavy = dict(vs[0], id=2, capacity=15, fee=500)
    vs.append(heavy)
    assert insert(vs, rs, 1, m, p, 0)["vehicle"] == 1
    rs[2]["seats"] = 10
    assert insert(vs, rs, 2, m, p, 0)["vehicle"] == 2


def test_deadline_and_disconnected():
    vs, rs, m, p = case()
    rs[1]["ready"] = 30
    d = insert(vs, rs, 1, m, p, 0)
    assert d["options"][0]["wait"] == 0
    assert evaluate(vs, rs, m, p, 0)[1][1]["events"][0]["eta"] == 30
    with pytest.raises(Invalid):
        evaluate(vs, rs, {}, p, 0)
