"""One optimistic state revision per transaction, immutable route versions."""

import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException as H
from fastapi.encoders import jsonable_encoder

from . import roads as roadmodel
from .economy import cost
from .routing import Invalid, evaluate, insert, optimise, simulate, strip
from .store import J, audit, connect


def stamp(n):
    return datetime.fromtimestamp(n, timezone.utc)


def find(vs, i):
    for v in vs:
        if v["id"] == i:
            return v
    raise H(404, "Машина не найдена")


def info(c):
    return c.execute(
        "select s.*,n.hash,t.name,t.timezone from settings s join network_version n on s.network=n.id join territory t on t.id=n.territory_id"
    ).fetchone()


def stops(c, key):
    return {
        r.pop("osm"): r
        for r in c.execute(
            "select osm,name,active,verified,st_x(geom) lon,st_y(geom) lat from stop where network_id=%s order by osm::bigint",
            (key,),
        )
    }


def fleet(c, key):
    rows = c.execute(
        """select v.id,v.name,v.kind,v.capacity,v.available,v.load,v.version,v.km::float,v.hour::float,v.fee::float,v.arrived,v.updated,
 v.gps_at,st_x(v.gps) lon,st_y(v.gps) lat,ca.name carrier,ca.ownership,st.osm pos,sh.driver,extract(epoch from sh.starts)::bigint as start,coalesce(extract(epoch from sh.ends)::bigint,0) as endtime,
 exists(select 1 from trip_event te where te.vehicle_id=v.id and te.kind='arrive' and te.time>=sh.starts) activated
 from vehicle v join stop st on st.id=v.pos join carrier ca on ca.id=v.carrier_id left join shift sh on sh.vehicle_id=v.id and sh.active where not v.archived and st.network_id=%s order by v.id""",
        (key,),
    ).fetchall()
    events = c.execute(
        "select p.vehicle_id, e.* from plan p join route_event e on p.id=e.plan_id where p.active order by e.seq"
    ).fetchall()
    for v in rows:
        v.update(
            start=v["start"] or 0,
            end=v.pop("endtime"),
            fixed=int(v["arrived"]),
            route=[
                (e["request_id"], e["kind"])
                for e in events
                if e["vehicle_id"] == v["id"]
            ],
        )
    return rows


def requests(c, key, history=False):
    where = "" if history else " and r.status in ('assigned','pending','onboard')"
    rows = c.execute(
        """select r.id,r.owner,a.osm origin,b.osm destination,r.seats,r.created,r.ready_at,extract(epoch from r.ready_at)::bigint ready,r.status,r.vehicle,extract(epoch from r.picked_at)::bigint picked,r.finished_at,r.reason,r.confirmed,r.direct,r.series from request r join stop a on r.origin=a.id join stop b on r.destination=b.id where a.network_id=%s"""
        + where
        + " order by r.id",
        (key,),
    )
    return {r["id"]: r for r in rows}


def save_plan(c, v, ev, m, inf):
    points = []
    pos = v["pos"]
    for e in ev:
        points += m.leg(v, pos, e["stop"])[2]
        pos = e["stop"]
    geom = (
        json.dumps(dict(type="LineString", coordinates=points))
        if len(points) > 1
        else None
    )
    c.execute("update plan set active=false where vehicle_id=%s and active", (v["id"],))
    ver = c.execute(
        "update vehicle set version=version+1 where id=%s returning version", (v["id"],)
    ).fetchone()["version"]
    pid = c.execute(
        "insert into plan(vehicle_id,version,network_id,parameters,geom) values (%s,%s,%s,%s,ST_GeomFromGeoJSON(%s::text)) returning id",
        (v["id"], ver, inf["network"], J(inf["params"]), geom),
    ).fetchone()["id"]
    for seq, e in enumerate(ev):
        c.execute(
            "insert into route_event values(%s,%s,%s,%s,%s,%s)",
            (pid, e["id"], seq, e["kind"], stamp(e["eta"]), e["load"]),
        )


def plan(c, inf, now, global_search=False, manual=None, drop=None, failed=None):
    key = inf["network"]
    p = inf["params"]
    m = roadmodel.Matrix(inf)
    vs = fleet(c, key)
    original = {v["id"]: v["route"][:] for v in vs}
    rs = requests(c, key)
    decisions = {}
    # An emergency stops the affected service without transferring onboard riders.
    blocked = {v["id"] for v in vs if not v["available"] and v["load"]}
    vs = [v for v in vs if v["id"] not in blocked]
    rs = {k: r for k, r in rs.items() if r["vehicle"] not in blocked}
    overdue = {
        k
        for k, r in rs.items()
        if r["status"] == "assigned" and now > r["ready"] + p["wait"]
    }
    for k in overdue:
        c.execute(
            "update request set status='missed',reason='Истекло окно посадки',finished_at=now() where id=%s",
            (k,),
        )
        c.execute(
            "insert into trip_event(request_id,vehicle_id,kind) values (%s,%s,'missed')",
            (k, rs[k]["vehicle"]),
        )
        del rs[k]
    if overdue:
        for v in vs:
            if v["fixed"] and v["route"][0][0] in overdue:
                v.update(arrived=False, fixed=0)
                c.execute("update vehicle set arrived=false where id=%s", (v["id"],))
        vs = strip(vs, overdue)
    if drop:
        for v in vs:
            if v["arrived"] and v["route"] and v["route"][0][0] == drop:
                c.execute("update vehicle set arrived=false where id=%s", (v["id"],))
                v.update(fixed=0, arrived=False)
        vs = strip(vs, {drop})
    if failed:
        v = find(vs, failed)
        for k, kind in v["route"]:
            if kind == "in":
                if rs[k]["confirmed"]:
                    rs[k]["recover"] = True
                rs[k].update(status="pending", vehicle=None, confirmed=False)
        v.update(route=[], arrived=False, fixed=0)
        c.execute("update vehicle set arrived=false where id=%s", (failed,))
    for k in list(rs):
        r = rs[k]
        if r["status"] == "pending":
            if now > r["ready"] + p["wait"]:
                c.execute(
                    "update request set status='missed',reason='Истекло ожидание' where id=%s",
                    (k,),
                )
                del rs[k]
            elif r["ready"] > now + p["wait"] or (
                not manual
                and now
                < min(
                    r["ready"] + p["wait"], int(r["created"].timestamp()) + p["batch"]
                )
            ):
                del rs[k]
    result = {}
    try:
        if manual:
            k, vid = manual
            r = rs.get(k)
            if (
                not r
                or r["status"] not in ("assigned", "pending")
                or r["ready"] > now + p["wait"]
            ):
                raise H(409, "Заявка вне окна назначения")
            if any(v["fixed"] and v["route"][0][0] == k for v in vs):
                raise H(409, "Машина уже на остановке")
            vs = strip(vs, {k})
            decisions[k] = insert(vs, rs, k, m, p, now, target=vid)
            if vid <= 0 or not decisions[k]["vehicle"]:
                raise H(
                    409,
                    "Недопустимый маршрут. "
                    + next(
                        (a["reason"] for a in decisions[k]["options"] if "reason" in a),
                        "Проверьте смену",
                    ),
                )
            c.execute("update request set confirmed=true where id=%s", (k,))
        else:
            for k, r in sorted(
                rs.items(), key=lambda z: (not z[1].get("recover"), z[1]["ready"])
            ):
                if r["status"] == "pending":
                    decisions[k] = insert(vs, rs, k, m, p, now)
            if global_search and rs:
                vs, result = optimise(vs, rs, m, p, now)
        metrics, parts = evaluate(
            vs,
            rs,
            m,
            p,
            now,
            [k for k, r in rs.items() if r["confirmed"] or r["status"] == "onboard"],
        )
    except Invalid as exc:
        raise H(409, "План не опубликован. " + str(exc))
    owners = {k: v["id"] for v in vs for k, _ in v["route"]}
    for k, r in rs.items():
        if r["status"] == "onboard":
            continue
        vid = owners.get(k)
        if vid:
            vehicle = find(vs, vid)
            direct = m.leg(vehicle, r["origin"], r["destination"], True)
            c.execute("update request set direct=%s where id=%s", (direct[1], k))
        status = "assigned" if vid else "pending"
        why = (
            ""
            if vid
            else (
                "Сбой ТС, требуется диспетчер"
                if r.get("recover")
                else "Нет допустимого варианта"
            )
        )
        d = decisions.get(k)
        if (d and d["vehicle"] != vid) or (not d and vid != r["vehicle"]):
            d = dict(
                vehicle=vid,
                reason="После глобального пересчёта",
                options=[dict(vehicle=vid, chosen=True, **metrics)],
                **result,
            )
        if vid != r["vehicle"] or status != r["status"] or d:
            c.execute(
                "update request set status=%s,vehicle=%s,reason=%s,decision=coalesce(%s,decision),confirmed=%s or (confirmed and %s) where id=%s",
                (
                    status,
                    vid,
                    why,
                    J(d) if d else None,
                    bool(vid and r.get("recover")),
                    bool(vid),
                    k,
                ),
            )
            if status != r["status"] or vid != r["vehicle"] or r.get("recover"):
                c.execute(
                    "insert into trip_event(request_id,vehicle_id,kind) values (%s,%s,%s)",
                    (k, vid, status),
                )
    for v in vs:
        if original[v["id"]] != v["route"]:
            save_plan(c, v, parts[v["id"]]["events"], m, inf)
    return dict(metrics=metrics, search=result)


def create(c, inf, now, user, x):
    key = inf["network"]
    ss = stops(c, key)
    a = x.origin
    b = x.destination
    if a == b or any(
        i not in ss or not ss[i]["active"] or not ss[i]["verified"] for i in (a, b)
    ):
        raise H(422, "Выберите разные проверенные остановки")
    direct = roadmodel.Matrix(inf).leg(dict(km=15, hour=250), a, b, True)
    if not direct:
        raise H(422, "Остановки недостижимы")
    owner = x.owner if user["role"] == "dispatcher" else user["login"]
    if not c.execute(
        "select 1 from account where login=%s and active and role='passenger'", (owner,)
    ).fetchone():
        raise H(422, "Нужен действующий пассажир")
    ready = now if x.kind == "now" else int(x.ready.timestamp()) if x.ready else 0
    if ready < now or ready > now + 86400 * 90:
        raise H(422, "Укажите время в пределах следующих 90 дней")
    ids = []
    series = uuid.uuid4() if x.kind == "regular" else None
    for n in range(x.count if series else 1):
        k = c.execute(
            """insert into request(owner,origin,destination,seats,ready_at,status,series,direct,reason) values(%s,%s,%s,%s,%s,'pending',%s,%s,'В очереди на расчёт') returning id""",
            (
                owner,
                key + ":" + a,
                key + ":" + b,
                x.seats,
                stamp(ready + n * 86400 * x.interval),
                series,
                direct[1],
            ),
        ).fetchone()["id"]
        ids.append(k)
        c.execute("insert into trip_event(request_id,kind) values(%s,'created')", (k,))
    plan(c, inf, now)
    return dict(
        ids=ids,
        **c.execute(
            "select id,status,vehicle,reason from request where id=%s", (ids[0],)
        ).fetchone(),
    )


def cancel(c, inf, now, u, k):
    r = c.execute("select * from request where id=%s for update", (k,)).fetchone()
    if not r or u["role"] == "passenger" and r["owner"] != u["login"]:
        raise H(404, "Заявка не найдена")
    if r["status"] not in ("pending", "assigned"):
        raise H(409, "Отменить можно только до посадки")
    if (
        r["vehicle"]
        and c.execute(
            "select 1 from vehicle where id=%s and load>0 and not available",
            (r["vehicle"],),
        ).fetchone()
    ):
        raise H(409, "Аварийная остановка. Свяжитесь с диспетчером")
    status = "cancelled" if u["role"] == "passenger" else "rejected"
    c.execute(
        "update request set status=%s,reason=%s,finished_at=now() where id=%s",
        (
            status,
            "Отмена пассажиром" if status == "cancelled" else "Снята диспетчером",
            k,
        ),
    )
    c.execute("insert into trip_event(request_id,kind) values (%s,%s)", (k, status))
    plan(c, inf, now, drop=k)
    return dict(status=status)


def drive(c, inf, now, u, vid, x):
    vs = fleet(c, inf["network"])
    v = find(vs, vid)
    if u["role"] == "driver" and v["driver"] != u["login"]:
        raise H(403, "Чужая смена")
    if v["version"] != x.version or not v["route"]:
        raise H(409, "Маршрут изменился, обновите задание")
    rs = requests(c, inf["network"])
    k, kind = v["route"][0]
    r = rs[k]
    m = roadmodel.Matrix(inf)
    dest = r["origin" if kind == "in" else "destination"]
    if not v["available"]:
        raise H(409, "ТС недоступно. Свяжитесь с диспетчером")
    if x.action == "arrive":
        if v["arrived"]:
            raise H(409, "Прибытие уже отмечено")
        travel = m.leg(v, v["pos"], dest)
        if not travel:
            raise H(409, "Нет допустимого пути")
        length, sec = travel[:2]
        stats = dict(
            metres=length,
            seconds=sec,
            load=v["load"],
            capacity=v["capacity"],
            cost=cost(v, roadmodel.weighted(travel), sec, not v["activated"]),
            emptyCost=cost(v, roadmodel.weighted(travel), sec, False)
            if not v["load"]
            else 0,
        )
        c.execute(
            "update vehicle set arrived=true,updated=now(),pos=%s,gps=null,gps_at=null where id=%s",
            (inf["network"] + ":" + dest, vid),
        )
    else:
        if not v["arrived"] or x.action != kind:
            raise H(409, "Подтвердите прибытие и проверьте действие")
        if kind == "in":
            if (
                now < r["ready"]
                or now > r["ready"] + inf["params"]["wait"]
                or now > v["end"]
            ):
                raise H(409, "Посадка вне временного окна")
            if v["load"] + r["seats"] > v["capacity"]:
                raise H(409, "Недостаточно мест")
            c.execute(
                "update request set picked_at=%s,status='onboard',confirmed=true where id=%s",
                (stamp(now), k),
            )
        else:
            c.execute(
                "update request set finished_at=%s,status='completed' where id=%s",
                (stamp(now), k),
            )
        c.execute(
            "update vehicle set load=load+%s,arrived=false where id=%s",
            (r["seats"] * (1 if kind == "in" else -1), vid),
        )
        stats = {}
    c.execute(
        "insert into trip_event(request_id,vehicle_id,kind,stats,event_key) values(%s,%s,%s,%s,%s)",
        (k, vid, x.action, J(stats), str(x.event_key)),
    )
    if x.action != "arrive":
        v = find(fleet(c, inf["network"]), vid)
        v["route"] = v["route"][1:]
        try:
            a = simulate(
                v, v["route"], requests(c, inf["network"]), m, inf["params"], now
            )
        except Invalid as e:
            raise H(409, "Отклонение от плана. Нужен диспетчер. " + str(e))
        save_plan(c, v, a["events"], m, inf)
    return dict(id=k, action=x.action)


def transact(u, scope, fn, key=None):
    for attempt in range(3):
        with connect() as c:
            inf = info(c)
            rev = c.execute(
                "update settings set version=version+1 where version=%s returning version",
                (inf["version"],),
            ).fetchone()
            if not rev:
                continue
            if u["login"] != "scheduler" or "token" in u:
                valid = c.execute(
                    "select role from account where login=%s and active for share",
                    (u["login"],),
                ).fetchone()
                if not valid or valid["role"] != u.get("role"):
                    raise H(403, "Права изменились")
            if key:
                saved = c.execute(
                    "select * from command where actor=%s and key=%s", (u["login"], key)
                ).fetchone()
                if saved:
                    if saved["scope"] != scope:
                        raise H(409, "Ключ уже использован")
                    return saved["response"]
            response = fn(c, inf, int(time.time())) or {"ok": True}
            if key:
                c.execute(
                    "insert into command values(%s,%s,%s,%s)",
                    (u["login"], key, scope, J(jsonable_encoder(response))),
                )
            audit(c, u["login"], scope, response.get("id", rev["version"]))
            return response
    raise H(409, "Парк изменился. Повторите операцию")
