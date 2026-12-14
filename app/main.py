import logging
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Literal

import psycopg
from fastapi import Depends, FastAPI, Header, Request
from fastapi import HTTPException as H
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from . import auth, geo
from . import operations as ops
from . import roads as roadmodel
from .auth import admin, book, dispatch, driver, user
from .economy import PROFILES, validate
from .operations import find, plan, transact
from .research import router as research_router
from .store import J, account, audit, connect, import_geo


def clock(stop):
    while not stop.wait(10):
        try:
            with connect() as c:
                inf = ops.info(c)
                if not inf:
                    continue
                expired = c.execute(
                    "select 1 from shift where ends<=now() and active limit 1"
                ).fetchone()
                pending = c.execute(
                    "select 1 from request where status='pending' and ready_at<=now()+%s*interval '1 second' limit 1",
                    (inf["params"]["wait"],),
                ).fetchone()
                late = c.execute(
                    "select 1 from request where status='assigned' and ready_at<now()-%s*interval '1 second' limit 1",
                    (inf["params"]["wait"],),
                ).fetchone()
            if expired or pending or late:

                def update(c, i, t):
                    c.execute(
                        "update shift set active=false where ends<=now() and not exists(select 1 from plan p join route_event e on p.id=e.plan_id where p.vehicle_id=shift.vehicle_id and p.active)"
                    )
                    return plan(c, i, t)

                transact({"login": "scheduler"}, "Проверка очереди", update)
        except Exception:
            logging.exception("Очередь")


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    th = threading.Thread(target=clock, args=(stop,), daemon=True)
    th.start()
    yield
    stop.set()
    th.join(2)


app = FastAPI(title="АИС ППВ", version="1.0", lifespan=lifespan)
app.include_router(auth.router)


@app.exception_handler(psycopg.OperationalError)
async def unavailable(req, e):
    return JSONResponse(
        {
            "detail": "База данных недоступна. Повторите попытку после восстановления связи."
        },
        503,
    )


@app.exception_handler(H)
async def error(req: Request, e):
    if e.status_code >= 400:
        with connect() as c:
            token = auth.hash_token(req.headers.get("authorization", "").split(" ")[-1])
            actor = c.execute(
                "select login from session where token=%s", (token,)
            ).fetchone()
            audit(
                c,
                actor["login"] if actor else "guest",
                req.method + " " + req.url.path[:120],
                "",
                e.detail,
            )
    return JSONResponse({"detail": e.detail}, status_code=e.status_code)


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    return JSONResponse(
        {"detail": "Проверьте поле «" + str(e.errors()[0]["loc"][-1]) + "»"}, 422
    )


@app.exception_handler(psycopg.IntegrityError)
async def conflict(req, e):
    return JSONResponse(
        {"detail": "Запись уже существует или конфликтует с другими данными"}, 409
    )


@app.exception_handler(ValueError)
async def bad(req, e):
    return JSONResponse({"detail": str(e)}, 422)


@app.exception_handler(OSError)
async def missing(req, e):
    return JSONResponse(
        {"detail": "Проверьте доступность файлов сети или исследования"}, 503
    )


class Ride(BaseModel):
    origin: str
    destination: str
    owner: str | None = None
    seats: int = Field(ge=1, le=90)
    kind: Literal["now", "later", "regular"] = "now"
    ready: AwareDatetime | None = None
    count: int = Field(default=2, ge=2, le=30)
    interval: int = Field(default=1, ge=1, le=7)


@app.post("/api/requests", status_code=201)
def create(x: Ride, u=book, idempotency_key: uuid.UUID | None = Header(None)):
    return transact(
        u,
        "Создание заявки",
        lambda c, i, t: ops.create(c, i, t, u, x),
        str(idempotency_key) if idempotency_key else None,
    )


@app.post("/api/requests/{k}/cancel")
def cancel(k: int, u=book):
    return transact(u, f"Отмена №{k}", lambda c, i, t: ops.cancel(c, i, t, u, k))


@app.post("/api/requests/{k}/confirm")
def confirm(k: int, u=book):
    def work(c, i, t):
        r = c.execute(
            "update request set confirmed=true where id=%s and status='assigned' and (owner=%s or %s) returning vehicle",
            (k, u["login"], u["role"] == "dispatcher"),
        ).fetchone()
        if not r:
            raise H(409, "Назначение недоступно")
        c.execute(
            "insert into trip_event(request_id,vehicle_id,kind) values(%s,%s,'confirmed')",
            (k, r["vehicle"]),
        )

    return transact(u, f"Подтверждение №{k}", work)


@app.get("/api/requests/{k}/decision")
def explanation(k: int, u=dispatch):
    with connect() as c:
        r = c.execute("select decision from request where id=%s", (k,)).fetchone()
        if not r:
            raise H(404, "Заявка не найдена")
        return dict(
            decision=r["decision"],
            history=c.execute(
                "select time,kind,vehicle_id from trip_event where request_id=%s order by id desc",
                (k,),
            ).fetchall(),
        )


@app.post("/api/plans/recalculate")
def recalc(u=dispatch):
    return transact(u, "Пересчёт", lambda c, i, t: plan(c, i, t, global_search=True))


@app.post("/api/plans/{k}/assign")
def manual(k: int, vehicle: int, u=dispatch):
    return transact(
        u,
        f"Назначение №{k} на ТС {vehicle}",
        lambda c, i, t: plan(c, i, t, manual=(k, vehicle)),
    )


class Event(BaseModel):
    action: Literal["arrive", "in", "out"]
    version: int
    event_key: uuid.UUID


@app.post("/api/vehicles/{vid}/event")
def drive(vid: int, x: Event, u=driver):
    return transact(
        u,
        f"ТС {vid} · {x.action}",
        lambda c, i, t: ops.drive(c, i, t, u, vid, x),
        str(x.event_key),
    )


@app.patch("/api/vehicles/{vid}/availability")
def availability(
    vid: int, available: bool, u=auth.roles("driver", "dispatcher", "admin")
):
    def update(c, i, t):
        v = find(ops.fleet(c, i["network"]), vid)
        if u["role"] == "driver" and v["driver"] != u["login"]:
            raise H(403, "Чужая смена")
        c.execute("update vehicle set available=%s where id=%s", (available, vid))
        if not available and v["load"]:
            c.execute(
                "update request set reason='Аварийная остановка. Нужен диспетчер' where vehicle=%s and status in ('assigned','onboard')",
                (vid,),
            )
            return dict(incident=True)
        if available:
            c.execute(
                "update request set reason='' where vehicle=%s and status in ('assigned','onboard')",
                (vid,),
            )
        return plan(c, i, t, failed=vid if not available else None, global_search=True)

    return transact(u, f"Доступность ТС {vid} · {available}", update)


@app.post("/api/vehicles/{vid}/shift")
def shift(vid: int, start: bool, hours: int = 8, u=auth.roles("driver")):
    def update(c, i, t):
        v = find(ops.fleet(c, i["network"]), vid)
        if start:
            if v["driver"] or not 1 <= hours <= 24:
                raise H(409, "Недоступная смена")
            c.execute(
                "insert into shift(vehicle_id,driver,starts,ends) values(%s,%s,now(),now()+%s*interval '1 hour')",
                (vid, u["login"], hours),
            )
        else:
            if v["driver"] != u["login"] or v["route"]:
                raise H(409, "Нельзя закрыть смену с заданиями")
            c.execute("update shift set active=false where vehicle_id=%s", (vid,))
        return plan(c, i, t)

    return transact(u, f"Смена ТС {vid}", update)


@app.post("/api/vehicles/{vid}/gps")
def gps(vid: int, lon: float, lat: float, u=auth.roles("driver")):
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        raise H(422, "Неверные координаты")
    with connect() as c:
        if not c.execute(
            "update vehicle set gps=ST_SetSRID(ST_Point(%s,%s),4326),gps_at=now() where id=%s and exists(select 1 from shift where driver=%s and vehicle_id=%s and active and ends>now()) returning id",
            (lon, lat, vid, u["login"], vid),
        ).fetchone():
            raise H(403, "Чужая смена")
    return {"ok": True}


class Vehicle(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["Легковой", "Минивэн", "Микроавтобус", "Автобус"]
    ownership: Literal["Собственный", "Муниципальный", "Привлечённый", "Корпоративный"]
    carrier: str = Field(min_length=1, max_length=80)
    capacity: int = Field(ge=1, le=90)
    km: float = Field(ge=0, le=100000)
    hour: float = Field(ge=0, le=100000)
    fee: float = Field(ge=0, le=100000)
    pos: str
    id: int | None = None


@app.post("/api/vehicles")
def edit(x: Vehicle, u=admin):
    def update(c, i, t):
        if x.pos not in ops.stops(c, i["network"]):
            raise H(422, "Неизвестная позиция")
        ca = c.execute(
            "insert into carrier(name,ownership) values(%s,%s) on conflict(name,ownership) do update set name=excluded.name returning id",
            (x.carrier, x.ownership),
        ).fetchone()["id"]
        args = (
            x.name,
            x.kind,
            x.capacity,
            x.km,
            x.hour,
            x.fee,
            ca,
            i["network"] + ":" + x.pos,
        )
        if x.id:
            if find(ops.fleet(c, i["network"]), x.id)["route"]:
                raise H(409, "На машине есть задания")
            c.execute(
                "update vehicle set name=%s,kind=%s,capacity=%s,km=%s,hour=%s,fee=%s,carrier_id=%s,pos=%s,updated=now(),gps=null,gps_at=null where id=%s",
                (*args, x.id),
            )
        else:
            c.execute(
                "insert into vehicle(name,kind,capacity,km,hour,fee,carrier_id,pos,available) values(%s,%s,%s,%s,%s,%s,%s,%s,true)",
                args,
            )
        return plan(c, i, t)

    return transact(u, "Карточка ТС " + x.name, update)


@app.delete("/api/vehicles/{vid}")
def archive(vid: int, u=admin):
    def update(c, i, t):
        v = find(ops.fleet(c, i["network"]), vid)
        if v["route"] or v["driver"]:
            raise H(409, "Сначала завершите задания и смену")
        c.execute("update vehicle set archived=true where id=%s", (vid,))

    return transact(u, f"Архив ТС {vid}", update)


class Params(BaseModel):
    surface: int = Field(default=0, ge=0, le=1)
    roughCost: float = Field(default=1.15, ge=1, le=5)
    unknownSpeed: float = Field(default=1, gt=0, le=1)
    closure: str = Field(default="", max_length=64)
    sourceNote: str = Field(default="", max_length=200)
    validUntil: str = Field(default="", max_length=16)
    asphalt: float = Field(default=1, gt=0, le=1)
    concrete: float = Field(default=0.95, gt=0, le=1)
    paving_stones: float = Field(default=0.8, gt=0, le=1)
    gravel: float = Field(default=0.65, gt=0, le=1)
    fine_gravel: float = Field(default=0.6, gt=0, le=1)
    compacted: float = Field(default=0.55, gt=0, le=1)
    ground: float = Field(default=0.45, gt=0, le=1)
    sand: float = Field(default=0.35, gt=0, le=1)

    model_config = ConfigDict(allow_inf_nan=False)
    weights: list[float]
    refs: list[float]
    wait: int = Field(gt=0, le=7200)
    extra: int = Field(ge=0, le=7200)
    rho: float = Field(ge=0, le=10)
    batch: int
    fare: float = Field(ge=0)
    support: float = Field(ge=0)
    municipal: float = Field(ge=0)
    tco: float = Field(ge=0)


@app.put("/api/settings")
def settings(x: Params, u=admin):
    def update(c, i, t):
        p = x.model_dump()
        validate(p)
        if p.get("closure") != i["params"].get("closure", "") or any(
            p.get(k) != i["params"].get(k)
            for k in (
                "surface",
                *roadmodel.ALPHA,
                "unknownSpeed",
                "roughCost",
                "validUntil",
            )
        ):
            if c.execute(
                "select 1 from request where status='onboard' limit 1"
            ).fetchone():
                raise H(409, "Измените дорожные параметры после высадки пассажиров")
        if p["closure"]:
            from datetime import date

            if (
                p["closure"] not in roadmodel.network(i["network"], i["hash"])[0]
                or not p["sourceNote"].strip()
                or not p["validUntil"]
                or date.fromisoformat(p["validUntil"]) < date.today()
            ):
                raise H(422, "Проверьте код участка, источник и срок запрета")
        if p["closure"] or i["params"].get("closure"):
            audit(
                c,
                u["login"],
                "Ограничение проезда",
                p["closure"] + " " + p["sourceNote"] + " " + p["validUntil"],
            )
        i["params"] = p
        c.execute("update settings set params=%s", (J(p),))
        return plan(c, i, t)

    return transact(u, "Настройки расчёта", update)


@app.patch("/api/stops/{osm}")
def stop(osm: str, active: bool, u=admin):
    def update(c, i, t):
        k = i["network"] + ":" + osm
        if c.execute(
            "select 1 from request where status in ('assigned','pending','onboard') and %s in (origin,destination)",
            (k,),
        ).fetchone():
            raise H(409, "Есть незавершённые заявки")
        if not c.execute(
            "update stop set active=%s where id=%s and verified returning id",
            (active, k),
        ).fetchone():
            raise H(404, "Нет проверенной остановки")

    return transact(u, f"Остановка {osm} · {active}", update)


@app.post("/api/networks/{key}")
def activate(key: str, u=admin):
    def update(c, i, t):
        import_geo(c, key)
        if ops.requests(c, i["network"]) or any(
            v["driver"] for v in ops.fleet(c, i["network"])
        ):
            raise H(409, "Завершите заявки и смены")
        c.execute("update settings set network=%s", (key,))

    return transact(u, "Смена сети " + key, update)


class UserEdit(auth.Login):
    role: Literal["driver", "passenger", "dispatcher", "admin"]
    active: bool = True


@app.post("/api/users")
def users(x: UserEdit, u=admin):
    def update(c, i, t):
        if x.login == u["login"]:
            raise H(409, "Нельзя изменить свою роль")
        if c.execute("select 1 from account where login=%s", (x.login,)).fetchone():
            if c.execute(
                "select 1 from shift where active and driver=%s union select 1 from request where owner=%s and status in ('assigned','pending','onboard')",
                (x.login, x.login),
            ).fetchone():
                raise H(409, "Есть смена или активные заявки")
            c.execute(
                "update account set role=%s,active=%s where login=%s",
                (x.role, x.active, x.login),
            )
            c.execute("delete from session where login=%s", (x.login,))
        else:
            if len(x.password) < 10:
                raise H(422, "Минимум 10 символов")
            account(c, x.login, x.role, x.password)

    return transact(u, f"Пользователь {x.login} · {x.role} · {x.active}", update)


@app.get("/api/audit")
def log(u=admin):
    with connect() as c:
        return c.execute("select * from audit order by id desc limit 500").fetchall()


@app.get("/api/roads/{key}")
def roads(key: str, u=Depends(user)):
    return FileResponse(geo.network(key) / "roads.json")


@app.get("/api/path")
def path(a: str, b: str, u=Depends(user)):
    with connect() as c:
        i = ops.info(c)
    leg = roadmodel.Matrix(i).leg(dict(km=15, hour=250), a, b)
    if not leg:
        raise H(422, "Нет доступного пути")
    return leg[:3]


@app.get("/api/alternatives")
def alternatives(a: str, b: str, vehicle: int = 0, u=Depends(user)):
    with connect() as c:
        i = ops.info(c)
        v = (
            ops.find(ops.fleet(c, i["network"]), vehicle)
            if vehicle and u["role"] == "dispatcher"
            else dict(km=15, hour=250)
        )
    legs = roadmodel.choices(i, v, a, b)
    if not legs:
        raise H(422, "Нет допустимого пути")
    return [
        dict(
            metres=l[0],
            seconds=l[1],
            points=l[2],
            segments=l[3],
            cover=roadmodel.cover(l),
            cost=round(roadmodel.charge(l, v), 2),
            fast=l[1] == min(x[1] for x in legs),
            short=l[0] == min(x[0] for x in legs),
        )
        for l in legs
    ]


@app.get("/api/state")
def state(u=Depends(user)):
    role = u["role"]
    login = u["login"]
    with connect() as c:
        c.execute("set transaction isolation level repeatable read")
        i = ops.info(c)
        key = i["network"]
        vs = ops.fleet(c, key)
        rs = ops.requests(c, key, True)
        ss = ops.stops(c, key)
        m = roadmodel.Matrix(i)
        if role == "passenger":
            rs = {k: r for k, r in rs.items() if r["owner"] == login}
            vs = [
                v
                for v in vs
                if any(
                    r["vehicle"] == v["id"] and r["status"] in ("assigned", "onboard")
                    for r in rs.values()
                )
            ]
        if role == "driver":
            vs = [v for v in vs if not v["driver"] or v["driver"] == login]
            rs = {
                k: r
                for k, r in rs.items()
                if any(v["driver"] == login and v["id"] == r["vehicle"] for v in vs)
                and r["status"] in ("assigned", "onboard")
            }
        etas = {
            (e["request_id"], e["kind"]): e["eta"]
            for e in c.execute(
                "select e.* from route_event e join plan p on p.id=e.plan_id where p.active"
            )
        }
        for r in rs.values():
            r.update(eta=etas.get((r["id"], "in")), arrival=etas.get((r["id"], "out")))
            if role == "driver":
                r.pop("owner")
        for v in vs:
            pos = v["pos"]
            events = []
            coords = []
            for k, kind in v["route"]:
                if k not in rs:
                    continue
                r = rs[k]
                dest = r["origin" if kind == "in" else "destination"]
                events.append(
                    dict(
                        id=k,
                        kind=kind,
                        stop=dest,
                        eta=etas.get((k, kind)),
                        seats=r["seats"],
                    )
                )
                if role != "passenger":
                    coords.extend((m.leg(v, pos, dest) or [0, 0, []])[2])
                pos = dest
            v.update(route=events, path=coords)
            if role in ("passenger", "driver"):
                for k in ("fee", "km", "hour", "carrier"):
                    v.pop(k)
                if role == "passenger":
                    v.pop("driver")
        data = dict(
            city=i["name"],
            timezone=i["timezone"],
            network=key,
            stops=ss,
            vehicles=vs,
            requests=list(rs.values())[::-1],
            role=role,
            login=login,
        )
        if role in ("admin", "dispatcher"):
            data.update(
                params=i["params"],
                profiles=PROFILES,
                users=c.execute(
                    "select login,role,active from account where %s or role='passenger' order by login",
                    (role == "admin",),
                ).fetchall(),
            )
        if role == "admin":
            data.update(
                hash=i["hash"],
                source=c.execute(
                    "select source from network_version where id=%s", (key,)
                ).fetchone()["source"],
                networks=[
                    p.parent.name
                    for p in (geo.ROOT / "networks").glob("*/manifest.json")
                ],
            )
        return data


app.include_router(research_router)
app.mount("/", StaticFiles(directory=geo.ROOT / "static", html=True))
