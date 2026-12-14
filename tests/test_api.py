import datetime as dt
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.economy import DEFAULT
from app.main import app
from app.metrics import compute
from app.seed import seed
from app.store import connect
from app.worker import once

c = TestClient(app)
pytestmark = pytest.mark.skipif(
    not os.getenv("PPV_CHECK"), reason="Use python -m scripts.check"
)


@pytest.fixture(scope="module", autouse=True)
def setup(tmp_path_factory):
    import app.worker as wk

    with connect() as db:
        assert db.info.dbname == os.environ["PPV_CHECK"] and db.info.dbname.startswith(
            "ppv_check_"
        )
    wk.ROOT = tmp_path_factory.mktemp("runs")
    seed()


@pytest.fixture(scope="module")
def headers():
    return {
        name: {
            "Authorization": "Bearer "
            + c.post("/api/login", json={"login": name}).json()["token"]
        }
        for name in [
            "passenger",
            "passenger2",
            "driver",
            "driver2",
            "dispatcher",
            "admin",
        ]
    }


def state(h):
    return c.get("/api/state", headers=h).json()


def post(h, url, **x):
    return c.post("/api/" + url, headers=h, json=x)


def ride(h, n=1, **kwargs):
    return post(
        h, "requests", origin="2124712609", destination="11492443733", seats=n, **kwargs
    )


def test_permissions(headers):
    p = headers["passenger"]
    d = headers["driver"]
    a = headers["admin"]
    o = headers["dispatcher"]
    assert c.get("/api/state").status_code == 401
    for h in p, d, a:
        assert c.get("/api/report", headers=h).status_code == 403
    for h in p, d, o:
        assert c.get("/api/audit", headers=h).status_code == 403
    assert ride(a).status_code == 403 and ride(d).status_code == 403
    assert (
        c.post(
            "/api/register", json={"login": "newname", "password": "short"}
        ).status_code
        == 422
    )
    pwd = uuid.uuid4().hex
    assert post({}, "register", login="newname", password=pwd).status_code == 201
    assert post({}, "login", login="newname", password="wrong").status_code == 401
    session = post({}, "login", login="newname", password=pwd).json()
    h = {"Authorization": "Bearer " + session["token"]}
    assert (
        post(h, "logout").is_success
        and c.get("/api/state", headers=h).status_code == 401
    )
    assert post(a, "users", role="driver", login="newname").is_success
    with connect() as db:
        assert (
            db.execute("select hash from account where login='newname'").fetchone()[
                "hash"
            ]
            != pwd
        )
    assert any(
        r["result"] == "Недостаточно прав"
        for r in c.get("/api/audit", headers=a).json()
    )


def test_forms(headers):
    p = headers["passenger"]
    a = headers["admin"]
    assert ride(p, 0).status_code == 422
    assert (
        post(
            p, "requests", origin="2124712609", destination="2124712609", seats=1
        ).status_code
        == 422
    )
    assert ride(p, kind="later", ready="2024-01-01T10:00:00Z").status_code == 422
    url = "/api/stops/11492443733?active="
    assert c.patch(url + "false", headers=a).is_success and ride(p).status_code == 422
    assert c.patch(url + "true", headers=a).is_success
    when = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)).isoformat()
    for kind, n in [("regular", 3), ("later", 1)]:
        r = ride(p, kind=kind, count=3, ready=when).json()
        assert len(r["ids"]) == n and r["status"] == "pending"
        for k in r["ids"]:
            assert post(p, f"requests/{k}/cancel").is_success


def test_dispatch(headers):
    p, q, o, d = [
        headers[i] for i in ["passenger", "passenger2", "dispatcher", "driver"]
    ]
    h = dict(p, **{"Idempotency-Key": str(uuid.uuid4())})
    a = ride(h, 2).json()
    k = a["id"]
    assert a == ride(h, 2).json() and a["vehicle"] == 1
    assert (
        post(q, f"requests/{k}/cancel").status_code == 404 and not state(q)["requests"]
    )
    assert post(p, f"requests/{k}/confirm").is_success
    b = ride(q).json()
    assert a["vehicle"] == b["vehicle"]
    assert post(o, "plans/recalculate").is_success
    assert state(p)["requests"][0]["vehicle"] == 1
    vs = state(o)["vehicles"]
    v = vs[0]
    assert len(v["route"]) == 4 and len(v["path"]) > 4
    assert post(q, f"requests/{b['id']}/cancel").is_success
    assert state(o)["vehicles"][0]["version"] > v["version"]
    assert post(o, f"plans/{k}/assign?vehicle=9999").status_code == 409
    assert post(o, f"plans/{k}/assign?vehicle=1").is_success

    def event(action):
        v = state(d)["vehicles"][0]
        cmd = dict(action=action, version=v["version"], event_key=str(uuid.uuid4()))
        res = post(d, "vehicles/1/event", **cmd)
        assert res.is_success, res.text
        assert post(d, "vehicles/1/event", **cmd).json() == res.json()

    assert (
        post(
            headers["driver2"],
            "vehicles/1/event",
            action="arrive",
            version=0,
            event_key=str(uuid.uuid4()),
        ).status_code
        == 403
    )
    assert (
        post(
            d,
            "vehicles/1/event",
            action="arrive",
            version=0,
            event_key=str(uuid.uuid4()),
        ).status_code
        == 409
    )
    event("arrive")
    event("in")
    assert post(p, f"requests/{k}/cancel").status_code == 409
    url = "/api/vehicles/1/availability?available="
    assert c.patch(url + "false", headers=d).json()["incident"]
    assert state(p)["requests"][0]["status"] == "onboard"
    assert c.patch(url + "true", headers=d).is_success
    event("arrive")
    event("out")
    assert state(p)["requests"][0]["status"] == "completed"
    report = c.get("/api/report", headers=o).json()["values"]
    assert report["served"] == 2 and report["eta"] == 50 and report["cost"] > 0
    assert post(d, "vehicles/1/shift?start=false").is_success
    assert post(d, "vehicles/1/shift?start=true").is_success


def test_sizes_and_failure(headers):
    p = headers["passenger"]
    o = headers["dispatcher"]
    r = ride(p, 12).json()
    assert r["vehicle"] == 2
    assert post(o, f"plans/{r['id']}/assign?vehicle=1").status_code == 409
    url = "/api/vehicles/2/availability?available="
    assert c.patch(url + "false", headers=o).is_success
    assert state(p)["requests"][0]["vehicle"] == 4
    assert post(p, f"requests/{r['id']}/cancel").is_success
    assert c.patch(url + "true", headers=o).is_success
    r = ride(p, 89).json()
    assert r["status"] == "pending"
    assert post(p, f"requests/{r['id']}/cancel").is_success


def test_race(headers):
    p = headers["passenger"]
    r = ride(p).json()
    with ThreadPoolExecutor(2) as pool:
        result = list(
            pool.map(
                lambda i: post(p, f"requests/{r['id']}/cancel").status_code, range(2)
            )
        )
    assert sorted(result) == [200, 409]


def test_research(headers, monkeypatch):
    o = headers["dispatcher"]
    p = headers["passenger"]
    before = state(p)
    eid = post(o, "experiments", methods=["pool", "solo"], minutes=6, people=5).json()[
        "id"
    ]
    url = f"experiments/{eid}"
    assert once()
    result = c.get("/api/" + url, headers=o).json()
    assert result["experiment"]["state"] == "done", result
    assert len(result["means"]) == 2 and result["pairs"]
    assert c.get("/api/" + url + "/csv", headers=o).content.startswith(b"\xef\xbb\xbf")
    assert post(o, url + "/repeat").is_success and once()
    repeated = c.get("/api/experiments/" + str(eid + 1), headers=o).json()
    for a, b in zip(result["rows"], repeated["rows"]):
        for key in ("served", "F", "people", "cost", "eta"):
            assert a[key] == b[key]
    assert state(p) == before
    i = post(o, url + "/repeat").json()["id"]
    assert post(o, f"experiments/{i}/cancel").is_success and not once()
    monkeypatch.setenv("SUMO_BINARY", "missing-sumo")
    j = post(o, url + "/repeat").json()["id"]
    assert once()
    assert (
        c.get("/api/experiments/" + str(j), headers=o).json()["experiment"]["state"]
        == "error"
    )


def test_finance():
    rows = [
        dict(status="completed", seats=2, ready=0, picked=60, finished=220, direct=100),
        dict(status="cancelled", seats=3),
        dict(status="missed", seats=2),
    ]
    r = compute(
        rows,
        [dict(metres=3000, empty=1000, pkm=4000, skm=12000, cost=200, emptyCost=50)],
        dict(DEFAULT, support=40, tco=500),
    )
    assert (
        r["rate"] == 50
        and r["wait"] == 1
        and r["extra"] == 1
        and r["eta"] == pytest.approx(100 / 3)
    )
    assert (
        r["cost"] == 200 and r["gap"] == 80 and r["tco"] == 500 and r["violations"] == 1
    )
    assert compute([], [], DEFAULT)["eta"] is None


def test_settings_and_fleet(headers):
    a = headers["admin"]
    x = state(a)
    assert (
        c.put(
            "/api/settings", headers=a, json=dict(x["params"], weights=[1, 1, 1, 1, 1])
        ).status_code
        == 422
    )
    assert c.put("/api/settings", headers=a, json=x["params"]).is_success
    v = x["vehicles"][0].copy()
    v.update(id=None, name="Тест")
    assert post(a, "vehicles", **v).is_success
    created = state(a)["vehicles"][-1]
    assert post(a, "vehicles", **dict(created, capacity=12)).is_success
    assert c.delete("/api/vehicles/" + str(created["id"]), headers=a).is_success
    assert c.get("/api/state", headers=a).status_code == 200


def test_second_network(headers):
    a = headers["admin"]
    for i in range(1, 5):
        h = c.post(
            "/api/login", json={"login": "driver" + (str(i) if i > 1 else "")}
        ).json()
        assert c.post(
            f"/api/vehicles/{i}/shift?start=false",
            headers={"Authorization": "Bearer " + h["token"]},
        ).is_success
    assert post(a, "networks/baley5").is_success and len(state(a)["stops"]) == 5
    assert post(a, "networks/baley").is_success and len(state(a)["stops"]) == 21


def test_paths_and_dispatcher_booking(headers):
    h = headers["dispatcher"]
    args = dict(a="2124712609", b="11492443732")
    paths = c.get("/api/alternatives", params=args, headers=h).json()
    assert len(paths) > 1 and paths[0]["cost"] <= paths[1]["cost"]
    assert (
        c.get(
            "/api/alternatives", params=dict(args, b="invalid"), headers=h
        ).status_code
        == 422
    )
    assert ride(h, owner="driver").status_code == 422
    r = ride(h, owner="passenger")
    assert r.status_code == 201
    assert post(h, f"requests/{r.json()['id']}/cancel").is_success


def test_interrupted_series(headers):
    h = headers["dispatcher"]
    eid = post(h, "experiments", methods=["pool"], minutes=6, people=5).json()["id"]
    with connect() as db:
        db.execute("update experiment set state='running' where id=%s", (eid,))
    assert not once()
    assert (
        c.get(f"/api/experiments/{eid}", headers=h).json()["experiment"]["state"]
        == "error"
    )
