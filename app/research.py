import hashlib
import io
import itertools
import json
import math
import time
import zipfile
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Response
from fastapi import HTTPException as H
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from scipy.stats import t as student

from . import geo, routing
from . import roads as roadmodel
from .auth import dispatch
from .economy import PROFILES, validate
from .metrics import UNITS, compute
from .operations import fleet, info, stops
from .store import J, audit, connect

router = APIRouter(prefix="/api", tags=["Исследования"])


class Study(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    methods: list[Literal["fixed", "solo", "pool", "dynamic"]] = Field(
        min_length=1, max_length=4
    )
    profiles: list[Literal["balanced", "social", "economy"]] = ["balanced"]
    fleets: list[Literal["mixed", "own", "external", "business"]] = ["mixed"]
    counts: list[int] = [2]
    rates: list[int] = [60]
    drivers: int = Field(default=4, ge=1, le=12)
    people: int = Field(default=12, ge=1, le=150)
    distribution: Literal["uniform", "peak"] = "uniform"
    seed: int = Field(default=42, ge=1, le=2000000000)
    repeat: int = Field(default=1, ge=1, le=20)
    minutes: int = Field(default=15, ge=5, le=180)
    params: dict[str, float] = {}
    multiplier: float = Field(default=1, gt=0, le=100)
    kinds: list[str] = []


def enqueue(c, manifest, actor):
    content = json.dumps(manifest, sort_keys=True).encode()
    eid = c.execute(
        "insert into experiment(network_id,input_hash,params,state) values(%s,%s,%s,'queued') returning id",
        (manifest["network"], hashlib.sha256(content).hexdigest(), J(manifest)),
    ).fetchone()["id"]
    for cfg in manifest["cases"]:
        sid = c.execute(
            "insert into scenario(experiment_id,parameters) values(%s,%s) returning id",
            (eid, J(cfg)),
        ).fetchone()["id"]
        for seed in manifest["seeds"]:
            c.execute(
                "insert into run(scenario_id,seed,state) values(%s,%s,'queued')",
                (sid, seed),
            )
    audit(c, actor, "Поставлена серия SUMO", eid)
    return dict(id=eid)


@router.post("/experiments", status_code=202)
def study(x: Study, u=dispatch):
    with connect() as c:
        c.execute("set transaction isolation level repeatable read")
        i = info(c)
        key = i["network"]
        vs = fleet(c, key)
        p = i["params"].copy()
        for k, v in x.params.items():
            if (
                k
                not in (
                    "wait",
                    "extra",
                    "rho",
                    "batch",
                    "tco",
                    "fare",
                    "support",
                    "municipal",
                    "surface",
                )
                or (k == "surface" and v not in (0, 1))
                or v < 0
                or v > 1e8
            ):
                raise H(422, "Недопустимый параметр")
            p[k] = int(v) if k in ("wait", "extra", "batch") else v
        validate(p)
        if p["wait"] <= 0:
            raise H(422, "Укажите ожидание больше нуля")
        factors = [x.methods, x.profiles, x.fleets, x.counts, x.rates]
        if (
            any(not a or len(set(a)) != len(a) for a in factors)
            or math.prod(map(len, factors)) * x.repeat > 80
        ):
            raise H(422, "Выберите неповторяющиеся уровни факторов, до 80 прогонов")
        if not all(1 <= n <= 12 for n in x.counts) or not all(
            1 <= n <= 600 for n in x.rates
        ):
            raise H(422, "От 1 до 12 машин и от 1 до 600 заявок в час")
        ss = stops(c, key)
        ids = [
            k
            for k in geo.read(geo.network(key) / "config.json")["stops"]
            if ss[str(k)]["active"] and ss[str(k)]["verified"]
        ][:5]
        if len(ids) < 2:
            raise H(422, "Мало активных остановок")
        cases = []
        for method, profile, typ, count, rate in itertools.product(*factors):
            allowed = {
                "own": ["Собственный"],
                "external": ["Привлечённый"],
                "mixed": ["Собственный", "Привлечённый", "Муниципальный"],
                "business": [
                    "Корпоративный",
                    "Собственный",
                    "Привлечённый",
                    "Муниципальный",
                ],
            }[typ]
            candidates = sorted(
                [
                    v
                    for v in vs
                    if v["ownership"] in allowed
                    and (not x.kinds or v["kind"] in x.kinds)
                ],
                key=lambda v: allowed.index(v["ownership"]),
            )
            if not candidates:
                raise H(422, "Нет ТС выбранного типа и принадлежности")
            template = [
                dict(
                    kind=v["kind"],
                    capacity=v["capacity"],
                    ownership=v["ownership"],
                    **{k: v[k] * x.multiplier for k in ("km", "hour", "fee")},
                )
                for v in candidates
            ]
            cases.append(
                dict(
                    method=method,
                    profile=profile,
                    composition=typ,
                    count=count,
                    intensity=rate,
                    people=x.people,
                    minutes=x.minutes,
                    distribution=x.distribution,
                    drivers=x.drivers,
                    fleet=template,
                    hash=i["hash"],
                    closed=list(roadmodel.config(i, {})[3]),
                    network=key,
                    corridor=list(map(str, ids)),
                    params=dict(p, weights=PROFILES[profile]),
                )
            )
        return enqueue(
            c,
            dict(
                cases=cases,
                network=key,
                seeds=list(range(x.seed, x.seed + x.repeat)),
                algorithm="darp-1",
                source="synthetic",
            ),
            u["login"],
        )


@router.get("/experiments")
def listing(u=dispatch):
    with connect() as c:
        return c.execute(
            "select id,state,created,input_hash,error from experiment order by id desc limit 100"
        ).fetchall()


@router.post("/experiments/{eid}/repeat", status_code=202)
def repeat(eid: int, u=dispatch):
    with connect() as c:
        row = c.execute("select params from experiment where id=%s", (eid,)).fetchone()
        if not row:
            raise H(404, "Серия не найдена")
        return enqueue(c, row["params"], u["login"])


@router.post("/experiments/{eid}/cancel")
def cancel(eid: int, u=dispatch):
    with connect() as c:
        if not c.execute(
            "update experiment set state=case when state='queued' then 'cancelled' else 'cancel' end where id=%s and state in ('queued','running') returning id",
            (eid,),
        ).fetchone():
            raise H(409, "Серия уже завершена")
        audit(c, u["login"], "Отмена серии", eid)
    return {"ok": True}


def frame(c, eid):
    rows = c.execute(
        """select s.id,s.parameters,r.seed,r.state,a.id attempt, (select jsonb_object_agg(code,value) from metric m where m.attempt_id=a.id) metrics
 from scenario s join run r on r.scenario_id=s.id left join attempt a on a.run_id=r.id where s.experiment_id=%s order by s.id,r.seed""",
        (eid,),
    ).fetchall()
    if not rows:
        raise H(404, "Серия не найдена")
    return [
        dict(
            id=r["id"],
            seed=r["seed"],
            state=r["state"],
            attempt=r["attempt"],
            **{
                k: r["parameters"][k]
                for k in [
                    "method",
                    "profile",
                    "composition",
                    "count",
                    "intensity",
                    "minutes",
                    "drivers",
                ]
            },
            **(r["metrics"] or {}),
        )
        for r in rows
    ]


def aggregate(rows):
    df = pd.DataFrame([r for r in rows if r["state"] == "done"])
    if df.empty:
        return [], []
    groups = df.groupby("id")
    means = groups[list(UNITS)].mean(numeric_only=False).reset_index()
    pairs = []
    for left, right in itertools.combinations(groups.groups, 2):
        a, b = [groups.get_group(g).set_index("seed") for g in (left, right)]
        if a.iloc[0]["intensity"] != b.iloc[0]["intensity"]:
            continue
        for key in ("cost", "rate", "wait", "F"):
            if key == "F" and a.iloc[0]["profile"] != b.iloc[0]["profile"]:
                continue
            dif = (a[key].astype(float) - b[key].astype(float)).dropna()
            n = len(dif)
            if not n:
                continue
            mean = float(dif.mean())
            margin = (
                float(student.ppf(0.975, n - 1) * dif.std() / n**0.5)
                if n >= 5
                else None
            )
            pairs.append(
                dict(
                    left=int(left),
                    right=int(right),
                    code=key,
                    mean=mean,
                    n=n,
                    margin=margin,
                )
            )
    return json.loads(means.to_json(orient="records")), pairs


@router.get("/experiments/{eid}")
def detail(eid: int, u=dispatch):
    with connect() as c:
        rows = frame(c, eid)
        exp = c.execute("select * from experiment where id=%s", (eid,)).fetchone()
    means, pairs = aggregate(rows)
    return dict(rows=rows, means=means, pairs=pairs, experiment=exp, units=UNITS)


@router.get("/experiments/{eid}/files")
def files(eid: int, u=dispatch):
    base = geo.ROOT / "data" / "experiments"
    result = io.BytesIO()
    with connect() as c, zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as z:
        frame(c, eid)
        param = c.execute(
            "select params from experiment where id=%s", (eid,)
        ).fetchone()["params"]
        z.writestr("manifest.json", json.dumps(param, ensure_ascii=False))
        hashes = {}
        for a in c.execute(
            "select ar.* from artifact ar join attempt a on ar.attempt_id=a.id join run r on r.id=a.run_id join scenario s on s.id=r.scenario_id where s.experiment_id=%s",
            (eid,),
        ):
            path = base / a["path"]
            if (
                not path.resolve().is_relative_to(base.resolve())
                or geo.digest(path) != a["sha256"]
            ):
                raise H(409, "Не совпадает хеш артефакта")
            hashes[a["path"]] = a["sha256"]
            z.write(path, a["path"])
        z.writestr("sha256.json", json.dumps(hashes))
    return Response(result.getvalue(), media_type="application/zip")


@router.get("/experiments/{eid}/csv")
def export(eid: int, u=dispatch):
    with connect() as c:
        rows = frame(c, eid)
    df = pd.DataFrame(rows).rename(
        columns={
            **{k: f"{k} [{v}]" for k, v in UNITS.items()},
            "minutes": "Горизонт [мин]",
            "intensity": "Поток [заявок/ч]",
        }
    )
    return Response(
        df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
        media_type="text/csv",
    )


@router.post("/benchmark")
def benchmark(u=dispatch):
    with connect() as c:
        i = info(c)
        ss = stops(c, i["network"])
        vs = fleet(c, i["network"])[:3]
    ids = [k for k, r in ss.items() if r["active"] and r["verified"]]
    if len(ids) < 3 or not vs:
        raise H(409, "Нужны три остановки и транспорт")
    m = roadmodel.Matrix(i)
    p = i["params"]
    vs = [
        dict(
            v,
            route=[],
            pos=ids[j],
            driver="sim",
            load=0,
            activated=False,
            fixed=0,
            available=True,
            start=0,
            end=7200,
        )
        for j, v in enumerate(vs)
    ]
    rs = {
        k: dict(
            status="pending",
            ready=k * 4,
            origin=ids[k % 2],
            destination=ids[2],
            seats=1 + k % 2,
        )
        for k in range(3)
    }
    answers = []
    start = time.perf_counter()
    for k in rs:
        routing.insert(vs, rs, k, m, p, 0)
    answers.append(
        dict(
            routing.evaluate(vs, rs, m, p, 0)[0],
            ms=(time.perf_counter() - start) * 1000,
        )
    )
    for exact in (False, True):
        answers.append(routing.optimise(vs, rs, m, p, 0, exact=exact)[1])
    return dict(requests=rs, results=answers)


@router.get("/report")
def report(
    start: AwareDatetime | None = None, end: AwareDatetime | None = None, u=dispatch
):
    if start and end and end <= start:
        raise H(422, "Неверный период")
    with connect() as c:
        c.execute("set transaction isolation level repeatable read")
        p = info(c)["params"]
        rows = c.execute(
            """select status,seats,extract(epoch from ready_at) ::float ready, extract(epoch from picked_at)::float picked,extract(epoch from finished_at)::float finished,direct,(decision->>'ms')::float ms from request where ready_at>=coalesce(%s,'-infinity'::timestamptz) and ready_at<coalesce(%s,'infinity'::timestamptz)""",
            (start, end),
        ).fetchall()
        stats = {}
        for e in c.execute(
            """select * from trip_event where kind='arrive' and time>=coalesce(%s,'-infinity'::timestamptz) and time<coalesce(%s,'infinity'::timestamptz)""",
            (start, end),
        ):
            k = e["vehicle_id"]
            a = e["stats"]
            d = stats.setdefault(
                k, dict(id=k, metres=0, empty=0, pkm=0, skm=0, cost=0, emptyCost=0)
            )
            for key in ("metres", "cost", "emptyCost"):
                d[key] += a[key]
            d["pkm"] += a["metres"] * a["load"]
            d["skm"] += a["metres"] * a["capacity"]
            if not a["load"]:
                d["empty"] += a["metres"]
        return dict(
            values=compute(
                rows, list(stats.values()), p, sum(r["ms"] or 0 for r in rows)
            ),
            units=UNITS,
            vehicles=list(stats.values()),
        )


@router.get("/attempts/{aid}/trace")
def trace(aid: int, u=dispatch):
    with connect() as c:
        rows = c.execute(
            "select ar.* from artifact ar join attempt a on a.id=ar.attempt_id where a.id=%s and a.state='done'",
            (aid,),
        ).fetchall()
    if not rows:
        raise H(404, "Прогон не завершён")
    base = geo.ROOT / "data" / "experiments"
    result = {}
    for row in rows:
        p = base / row["path"]
        if p.stem not in ("movement", "costs", "input", "trips"):
            continue
        if (
            not p.resolve().is_relative_to(base.resolve())
            or geo.digest(p) != row["sha256"]
        ):
            raise H(409, "Нарушена целостность артефакта")
        result[p.stem] = geo.read(p)
    return result
