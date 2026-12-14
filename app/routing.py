"""DARP. Events (request id, 'in'|'out') are distinct even at one stop."""

import time
from itertools import permutations

from .economy import cost, objective, validate
from .roads import leg as road_leg
from .roads import weighted


class Invalid(ValueError):
    pass


def point(r, kind):
    return r["origin" if kind == "in" else "destination"]


def positions(route, rid, fixed):
    # Preserve the MVP's enumeration of every ordered pickup/dropoff insertion.
    for i in range(fixed, len(route) + 1):
        a = route[:i] + [(rid, "in")] + route[i:]
        for j in range(i + 1, len(a) + 1):
            yield i, j, a[:j] + [(rid, "out")] + a[j:]


def simulate(v, route, rs, m, p, now):
    if route and not v["available"]:
        raise Invalid("ТС недоступно")
    if route and not v.get("driver"):
        raise Invalid("Нет смены")
    if route and v.get("end", 0) < now:
        raise Invalid("Смена завершена")
    if route[: v.get("fixed", 0)] != v["route"][: v.get("fixed", 0)]:
        raise Invalid("Закреплённая остановка")
    pos = v["pos"]
    load = v["load"]
    t = max(now, v.get("start", now))
    start = t
    reserves = {}
    picked = {
        k: r["picked"]
        for k, r in rs.items()
        if r.get("picked") is not None
        and r.get("vehicle") == v["id"]
        and r["status"] == "onboard"
    }
    if load != sum(rs[k]["seats"] for k in picked) or not 0 <= load <= v["capacity"]:
        raise Invalid("Неверная начальная загрузка")
    billable = length = empty = pkm = wait = delay = 0
    events = []
    seen = set()
    for k, kind in route:
        r = rs[k]
        dest = point(r, kind)
        leg = road_leg(m, v, pos, dest)
        if not leg:
            raise Invalid("Нет дорожного пути")
        metres, sec = leg[:2]
        # Reserve only for multi-leg rides, without changing direct times,
        # ETA, costs or measured outcomes. Direct departures use live phases.
        if len(leg) > 5:
            for rider in picked:
                count, margin = reserves.get(rider, (0, 0))
                reserves[rider] = (count + 1, margin + leg[5])
        t += sec
        length += metres
        billable += weighted(leg)
        pkm += metres * load
        empty += metres if not load else 0
        pos = dest
        n = r["seats"]
        w = d = 0
        if kind == "in":
            if k in picked or k in seen or r.get("picked") is not None:
                raise Invalid("Повторная посадка")
            t = max(t, r["ready"])
            w = t - r["ready"]
            if w > p["wait"]:
                raise Invalid("Превышено ожидание")
            wait += w * n / 60
            load += n
            picked[k] = t
            seen.add(k)
        else:
            if k not in picked:
                raise Invalid("Высадка без посадки")
            direct = road_leg(m, v, r["origin"], r["destination"], True)
            if not direct:
                raise Invalid("Нет прямого пути")
            d = max(0, t - picked.pop(k) - direct[1])
            count, margin = reserves.get(k, (0, 0))
            if (
                d + (margin if count > 1 else 0)
                > min(p["extra"], p["rho"] * direct[1]) + 1e-6
            ):
                raise Invalid("Превышен объезд")
            delay += d * n / 60
            load -= n
        if not 0 <= load <= v["capacity"]:
            raise Invalid("Недостаточно мест")
        if t > v["end"]:
            raise Invalid("За пределами смены")
        events.append(
            dict(id=k, kind=kind, stop=dest, eta=t, load=load, wait=w, extra=d)
        )
    if picked or load:
        raise Invalid("Не все пассажиры высажены")
    return dict(
        events=events,
        metres=length,
        empty=empty,
        pkm=pkm,
        skm=length * v["capacity"],
        W=wait,
        D=delay,
        C=cost(v, billable, t - start, bool(route) and not v.get("activated")),
    )


def score(parts, rs, p):
    served = set()
    C = W = D = pm = sm = 0
    for a in parts:
        served.update(e["id"] for e in a["events"])
        C += a["C"]
        W += a["W"]
        D += a["D"]
        pm += a["pkm"]
        sm += a["skm"]
    U = sum(r["seats"] for k, r in rs.items() if k not in served)
    eta = pm / sm if sm else None
    return dict(F=objective(p, U, C, W, D, eta), U=U, C=C, W=W, D=D, eta=eta)


def evaluate(vs, rs, m, p, now, required=()):
    parts = {}
    seen = set()
    for v in vs:
        a = simulate(v, v["route"], rs, m, p, now)
        ids = {e["id"] for e in a["events"]}
        if ids & seen:
            raise Invalid("Назначение двум машинам")
        seen.update(ids)
        parts[v["id"]] = a
    if set(required) - seen:
        raise Invalid("Утрачено обязательство")
    return score(parts.values(), rs, p), parts


def insert(vs, rs, k, m, p, now, target=None, solo=False):
    begin = time.perf_counter()
    validate(p)
    options = []
    best = None
    # If one route is already infeasible it cannot be silently republished.
    base = {}
    for v in vs:
        try:
            base[v["id"]] = simulate(v, v["route"], rs, m, p, now)
        except Invalid as exc:
            base[v["id"]] = str(exc)
    for v in vs:
        vid = v["id"]
        others = [a for i, a in base.items() if i != vid]
        why = next((x for x in others if isinstance(x, str)), None)
        if target and vid != target:
            continue
        if solo and v["route"]:
            continue
        if (
            not v["available"]
            or not v.get("driver")
            or rs[k]["seats"] > v["capacity"]
            or why
        ):
            msg = (
                "ТС недоступно"
                if not v["available"]
                else "Нет смены"
                if not v.get("driver")
                else "Недостаточно мест"
                if rs[k]["seats"] > v["capacity"]
                else "Конфликт плана: " + why
            )
            options.append(dict(vehicle=vid, reason=msg))
            continue
        for i, j, route in positions(v["route"], k, v.get("fixed", 0)):
            opt = dict(vehicle=vid, i=i + 1, j=j + 1)
            options.append(opt)
            try:
                a = simulate(v, route, rs, m, p, now)
            except Invalid as e:
                opt["reason"] = str(e)
                continue
            metrics = score(others + [a], rs, p)
            w = a["events"][i]["wait"]
            opt.update(
                metrics,
                wait=w,
                extra=a["events"][j]["extra"],
                load=a["events"][i]["load"],
            )
            key = metrics["F"], w, vid, i, j
            if best is None or key < best[0]:
                best = key, v, route, opt
    if best:
        _, v, route, opt = best
        v["route"] = route
        opt["chosen"] = True
    return dict(
        vehicle=best[1]["id"] if best else None,
        options=options,
        weights=p["weights"],
        refs=p["refs"],
        ms=(time.perf_counter() - begin) * 1000,
        reason=(
            "Ручной выбор, ограничения соблюдены"
            if target
            else "Минимум F, при равенстве — ожидание и номер ТС"
        )
        if best
        else "Нет допустимого варианта",
    )


def strip(vs, ids):
    return [dict(v, route=[e for e in v["route"] if e[0] not in ids]) for v in vs]


def optimise(vs, rs, m, p, now, exact=False, seconds=1.5):
    """Fixed service policy: earliest possible time at each event. No pruning by partial detour."""
    validate(p)
    start = time.perf_counter()
    frozen = {k for v in vs for k, _ in v["route"][: v.get("fixed", 0)]}
    mandatory = {
        k for k, r in rs.items() if r.get("confirmed") or r["status"] == "onboard"
    } | frozen
    ids = [k for k, r in rs.items() if k not in mandatory]
    if exact and (len(ids) > 4 or len(vs) > 5 or sum(len(v["route"]) for v in vs) > 8):
        raise ValueError("Лимит эталона — 4 свободные заявки, 8 событий, 5 ТС")
    base = strip(vs, set(ids))
    best = None
    count = 0

    def consider(plan):
        nonlocal best, count
        try:
            a, _ = evaluate(plan, rs, m, p, now, mandatory)
        except Invalid:
            return
        count += 1
        rank = (a["F"], a["U"]) if exact else (a["U"], a["F"])
        if best is None or rank < best[0]:
            best = rank, [dict(v) for v in plan], a

    consider(vs)

    def visit(vs, idx):
        if idx == len(ids):
            consider(vs)
            return
        visit(vs, idx + 1)
        for n, v in enumerate(vs):
            if (
                v["available"]
                and v.get("driver")
                and v["capacity"] >= rs[ids[idx]]["seats"]
            ):
                for _, _, route in positions(v["route"], ids[idx], v.get("fixed", 0)):
                    visit(vs[:n] + [dict(v, route=route)] + vs[n + 1 :], idx + 1)

    if exact:
        visit(base, 0)
    else:
        orders = [
            ids,
            ids[::-1],
            sorted(ids, key=lambda i: (-rs[i]["seats"], rs[i]["ready"])),
            sorted(ids, key=lambda i: rs[i]["ready"]),
        ]
        if len(ids) <= 5:
            orders += list(permutations(ids))
        for order in dict.fromkeys(map(tuple, orders)):
            plan = [dict(v) for v in base]
            for k in order:
                if time.perf_counter() - start > seconds:
                    break
                insert(plan, rs, k, m, p, now)
            consider(plan)
            if time.perf_counter() - start > seconds:
                break
    if not best:
        raise Invalid("Нельзя сохранить все обязательства. Требуется диспетчер")
    return best[1], dict(best[2], plans=count, ms=(time.perf_counter() - start) * 1000)
