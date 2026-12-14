"""Only the worker imports TraCI. A physical SUMO vehicle represents one committed leg."""

import math
import os
import random
import shutil
import subprocess
import time

import traci

from . import geo, roads
from .economy import cost
from .metrics import compute
from .routing import insert, optimise


def demand(cfg, seed):
    rng = random.Random(seed)
    stops = cfg["corridor"]
    rows = []
    h = cfg["minutes"] * 60
    t = 0
    for n in range(cfg["people"]):
        t += rng.expovariate(cfg["intensity"] / 3600)
        if t >= h:
            break
        a, b = rng.sample(stops, 2)
        ready = round(t if cfg["distribution"] == "uniform" else h * (t / h) ** 1.8)
        if ready >= h:
            break
        rows.append(
            dict(
                id=n + 1,
                origin=a,
                destination=b,
                ready=ready,
                seats=1,
                vehicle=None,
                status="pending",
                picked=None,
            )
        )
    return rows


def vehicles(cfg):
    from ortools.sat.python import cp_model

    # Select the largest admissible subset, preferring the lowest activation cost.
    source = cfg["fleet"]
    n = cfg["count"]
    model = cp_model.CpModel()
    use = [model.new_bool_var(str(i)) for i in range(n)]
    model.add(sum(use) <= cfg["drivers"])
    model.maximize(
        sum(
            u * (1_000_000_000 - int(source[i % len(source)]["fee"] * 100) - i)
            for i, u in enumerate(use)
        )
    )
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.solve(model)
    return [
        dict(
            source[i % len(source)],
            id=i + 1,
            pos=cfg["corridor"][i % len(cfg["corridor"])],
            driver="sim",
            available=True,
            load=0,
            route=[],
            end=cfg["minutes"] * 60,
            activated=False,
            metres=0,
            empty=0,
            pm=0,
            seconds=0,
            emptySec=0,
            line=i % len(cfg["corridor"]),
            legs=0,
        )
        for i, u in enumerate(use)
        if solver.value(u)
    ]


def signal_wait(sim, edges, offset, t):
    """Estimate first signal delay for the static SUMO program, before boarding."""
    eta = 3.0  # acceleration from rest
    for a, b in zip(edges, edges[1:]):
        lane = a + "_0"
        eta += (sim.lane.getLength(lane) - offset) / min(
            13.89, sim.lane.getMaxSpeed(lane)
        )
        offset = 0
        for tls in sim.trafficlight.getIDList():
            for idx, links in enumerate(sim.trafficlight.getControlledLinks(tls)):
                if not any(
                    x[0].startswith(a + "_") and x[1].startswith(b + "_") for x in links
                ):
                    continue
                phases = next(
                    l.phases
                    for l in sim.trafficlight.getAllProgramLogics(tls)
                    if l.programID == sim.trafficlight.getProgram(tls)
                )
                i = sim.trafficlight.getPhase(tls)
                remaining = sim.trafficlight.getNextSwitch(tls) - t - eta
                for _ in range(2 * len(phases) + 1):
                    if remaining > 4 and phases[i].state[idx] in "gG":
                        delay = max(0, remaining - phases[i].duration)
                        # Acceleration after a full stop (SUMO passenger accel 2.6 m/s²).
                        return (
                            delay + min(13.89, sim.lane.getMaxSpeed(lane)) / (2 * 2.6)
                            if delay
                            else 0
                        )
                    i = (i + 1) % len(phases)
                    remaining += phases[i].duration
                return 0
        # The longitudinal lane lengths exclude internal junctions.
        for link in sim.lane.getLinks(lane):
            if link[0].startswith(b + "_"):
                eta += link[7] / min(13.89, sim.lane.getMaxSpeed(lane))
                break
    return 0


def routes(sim, stops, ids):
    # Same directed SUMO paths for baseline and dispatch. Distances adjusted for stop positions.
    m = {k: {} for k in ids}
    for a in ids:
        for b in ids:
            if a == b:
                m[a][b] = [0, 0, []]
                continue
            first, last = stops[a], stops[b]
            x, y = first["edge"], last["edge"]
            route = sim.simulation.findRoute(x, y)
            edges = list(route.edges)
            if x == y and first["offset"] >= last["offset"]:
                edges = []
                for link in sim.lane.getLinks(x + "_0"):
                    via = link[0].rsplit("_", 1)[0]
                    back = sim.simulation.findRoute(via, y)
                    if back.edges and via != x:
                        edges = [x, *back.edges]
                        break
            if not edges:
                raise ValueError("Несвязная пара SUMO " + a + " → " + b)
            length = sec = 0
            for idx, e in enumerate(edges):
                lane = e + "_0"
                d = sim.lane.getLength(lane)
                if idx == len(edges) - 1:
                    d = last["offset"]
                if idx == 0:
                    d -= first["offset"]
                length += d
                sec += d / min(13.89, sim.lane.getMaxSpeed(lane))
            m[a][b] = [length, math.ceil(sec + 6), edges]
    return m


def calibrate(exe, folder, out, m, stops, seed):
    """Isolated direct journeys include internal junctions, turns and acceleration."""
    import xml.etree.ElementTree as ET

    routes = ET.Element("routes")
    routes.append(ET.fromstring(TYPE))
    reference = {}
    start = 0
    for a, row in m.items():
        for b, (length, sec, edges) in row.items():
            if a == b:
                continue
            name = "base" + str(len(reference))
            car = ET.SubElement(
                routes,
                "vehicle",
                id=name,
                type="van",
                depart=str(start),
                departPos=str(stops[a]["offset"]),
                arrivalPos=str(stops[b]["offset"]),
            )
            ET.SubElement(car, "route", edges=" ".join(edges))
            reference[name] = (a, b)
            start += max(600, sec * 4)
    file = out / "direct.rou.xml"
    file.write_bytes(ET.tostring(routes))
    report = out / "direct.xml"
    subprocess.run(
        [
            exe,
            "-n",
            str(folder / "network.net.xml"),
            "-r",
            str(file),
            "--seed",
            str(seed),
            "--tripinfo-output",
            str(report),
            "--no-step-log",
            "--no-warnings",
        ],
        stdout=subprocess.DEVNULL,
        check=True,
        timeout=45,
    )
    data = ET.parse(report).findall("tripinfo")
    if len(data) != len(reference):
        raise ValueError("Не все прямые пути воспроизведены")
    waits = {}
    for item in data:
        a, b = reference[item.get("id")]
        waits[a, b] = float(item.get("waitingTime"))
        m[a][b][:2] = [
            float(item.get("routeLength")),
            int(float(item.get("duration"))) + 1,
        ]

    return waits


TYPE = '<vType id="van" vClass="passenger" maxSpeed="13.89" speedFactor="1.0" speedDev="0" sigma="0" />'


class Cancelled(Exception):
    pass


def run(cfg, seed, out, cancel=lambda: False):
    key = cfg["network"]
    folder = geo.network(key)
    if geo.verify(key) != cfg["hash"]:
        raise ValueError("Изменена сеть")
    stops = geo.read(folder / "stops.json")
    h = cfg["minutes"] * 60
    # Freeze restrictions when a series is created. All vehicles in a run
    # share the SUMO class, so use the intersection of their permitted edges.
    p = cfg["params"]
    graph = roads.network(key, cfg["hash"])[0]
    profiles = {
        roads.PROFILES.get(v.get("kind"), roads.PROFILES["Легковой"])
        for v in vehicles(cfg)
    }
    closed = cfg.get("closed", [])
    blocked = {
        k
        for k, d in graph.nodes(data=True)
        if k in closed or not all(roads.allowed(d["tags"], pr) for pr in profiles)
    }
    if p.get("surface") or blocked:
        import xml.etree.ElementTree as ET

        tree = ET.parse(folder / "network.net.xml")
        for edge in tree.findall("edge"):
            k = edge.get("id")
            if k not in graph:
                continue
            alpha, _ = roads.factors(graph.nodes[k]["tags"], p)
            for lane in edge.findall("lane"):
                if k in blocked:
                    lane.attrib.pop("allow", None)
                    lane.set("disallow", "all")
                elif alpha < 1:
                    lane.set(
                        "speed",
                        str(
                            min(float(lane.get("speed")), graph.nodes[k]["speed"])
                            * alpha
                        ),
                    )
        tree.write(out / "network.net.xml", encoding="utf-8")
        folder = out
    ids = cfg["corridor"]
    p = cfg["params"]
    rows = demand(cfg, seed)
    geo.write(out / "demand.json", rows)
    geo.write(out / "input.json", cfg)
    exe = os.getenv("SUMO_BINARY", "sumo")
    if not shutil.which(exe):
        raise FileNotFoundError("Не найден SUMO")
    (out / "version.txt").write_bytes(subprocess.check_output([exe, "--version"]))
    config = out / "config.sumocfg"
    config.write_text(
        f'<configuration><input><net-file value="network.net.xml"/></input><random_number><seed value="{seed}"/></random_number></configuration>'
    )
    types = out / "types.rou.xml"
    types.write_text("<routes>" + TYPE + "</routes>")
    cmd = [
        exe,
        "-r",
        str(types),
        "-c",
        str(config),
        "--net-file",
        str(folder / "network.net.xml"),
        "--tripinfo-output",
        str(out / "events.xml"),
        "--tripinfo-output.write-unfinished",
        "true",
        "--no-step-log",
        "--error-log",
        str(out / "stderr.log"),
        "--time-to-teleport",
        "-1",
    ]
    traci.start(cmd, numRetries=4, label="ppv", stdout=subprocess.DEVNULL)
    try:
        sim = traci.getConnection("ppv")
        m = routes(sim, stops, ids)
        waits = calibrate(exe, folder, out, m, stops, seed)
        # Bound non-green time per controlled movement in this static network.
        red = {}
        for tls in sim.trafficlight.getIDList():
            phases = next(
                l.phases
                for l in sim.trafficlight.getAllProgramLogics(tls)
                if l.programID == sim.trafficlight.getProgram(tls)
            )
            for j, links in enumerate(sim.trafficlight.getControlledLinks(tls)):
                for src, dst, _ in links:
                    red[src.rsplit("_", 1)[0], dst.rsplit("_", 1)[0]] = sum(
                        ph.duration for ph in phases if ph.state[j] not in "gG"
                    )
        for a, row in m.items():
            for b, leg in row.items():
                if a == b:
                    continue
                if blocked.intersection(leg[2]):
                    raise ValueError("Закрытый участок SUMO")
                extra = 0
                for j, k in enumerate(leg[2]):
                    length = (
                        stops[b]["offset"]
                        if j == len(leg[2]) - 1
                        else graph.nodes[k]["length"]
                    )
                    if not j:
                        length -= stops[a]["offset"]
                    extra += length * (roads.factors(graph.nodes[k]["tags"], p)[1] - 1)
                reserve = max(
                    0,
                    sum(red.get(pair, 0) for pair in zip(leg[2], leg[2][1:]))
                    - waits[a, b],
                )
                leg.extend([[], leg[0] + extra, reserve])
        geo.write(out / "matrix.json", m)
        vs = vehicles(cfg)
        rs = {}
        moves = {}
        ms = 0
        log = []
        method = cfg["method"]
        # Shuttle in the declared stop order and back. Departure every 60 s or on arrival if late.
        loop = ids + ids[-2:0:-1]
        snapshot = []
        for t in range(h + 1):
            if t % 30 == 0 and cancel():
                raise Cancelled()
            if t:
                sim.simulationStep()
            arrived = set(sim.simulation.getArrivedIDList())
            for v in vs:
                i = v["id"]
                if i not in moves:
                    continue
                dest, name, start = moves[i]
                if name in arrived or t == h:
                    length = m[v["pos"]][dest][0]
                    if name not in arrived:
                        length = (
                            max(0, sim.vehicle.getDistance(name))
                            if name in sim.vehicle.getIDList()
                            else 0
                        )
                    leg = m[v["pos"]][dest]
                    billed = length * roads.weighted(leg) / leg[0] if leg[0] else length
                    v["billed"] = v.get("billed", 0) + billed
                    if not v["load"]:
                        v["emptyBilled"] = v.get("emptyBilled", 0) + billed
                    v["metres"] += length
                    v["seconds"] += t - start
                    v["pm"] += length * v["load"]
                    if not v["load"]:
                        v["empty"] += length
                        v["emptySec"] += t - start
                    log.append(
                        [
                            t,
                            i,
                            "arrived" if name in arrived else "partial",
                            dest,
                            length,
                            v["load"],
                        ]
                    )
                    if name in arrived:
                        v["pos"] = dest
                        del moves[i]
                elif t % 15 == 0 and name in sim.vehicle.getIDList():
                    x, y = sim.vehicle.getPosition(name)
                    snapshot.append([t, i, *sim.simulation.convertGeo(x, y)])
            for r in rows:
                if r["ready"] == t:
                    r["direct"] = m[r["origin"]][r["destination"]][1]
                    rs[r["id"]] = r
            for r in rs.values():
                if r["status"] == "pending" and t - r["ready"] > p["wait"]:
                    r["status"] = "missed"
            begin = time.perf_counter()
            free = [v for v in vs if v["id"] not in moves]
            if method != "fixed" and free and t % max(1, p["batch"] or 5) == 0:
                subset = {
                    k: r
                    for k, r in rs.items()
                    if (r["status"] == "pending" and t >= r["ready"] + p["batch"])
                    or (
                        r["status"] in ("assigned", "onboard")
                        and any(v["id"] == r["vehicle"] for v in free)
                    )
                }
                if subset:
                    for k, r in subset.items():
                        if r["status"] == "pending":
                            ans = insert(
                                free, subset, k, m, p, t, solo=method == "solo"
                            )
                            if ans["vehicle"]:
                                r.update(vehicle=ans["vehicle"], status="assigned")
                    if method == "dynamic" and len(subset) > 1:
                        try:
                            best, _ = optimise(free, subset, m, p, t, seconds=60)
                            for v, b in zip(free, best):
                                v["route"] = b["route"]
                            for k, r in subset.items():
                                if r["status"] != "onboard":
                                    vid = next(
                                        (
                                            v["id"]
                                            for v in free
                                            if (k, "in") in v["route"]
                                        ),
                                        None,
                                    )
                                    r.update(
                                        status="assigned" if vid else "pending",
                                        vehicle=vid,
                                    )
                        except ValueError:
                            pass  # actual delay, finish the committed events
            ms += (time.perf_counter() - begin) * 1000
            for v in free:
                i = v["id"]
                pos = v["pos"]
                if method == "fixed":
                    for r in rs.values():
                        if (
                            r["vehicle"] == i
                            and r["status"] == "onboard"
                            and r["destination"] == pos
                        ):
                            v["load"] -= 1
                            r.update(finished=t, status="completed")
                            log.append([t, i, "out", r["id"]])
                    if t < 60 * v["legs"]:
                        continue
                    for r in rs.values():
                        if (
                            r["status"] == "pending"
                            and r["origin"] == pos
                            and v["load"] < v["capacity"]
                        ):
                            seq = loop[v["line"] :] + loop[: v["line"]]
                            seq = seq[: seq.index(r["destination"]) + 1]
                            duration = sum(
                                max(60, m[a][b][1]) for a, b in zip(seq, seq[1:])
                            )
                            if (
                                duration
                                <= r["direct"] + min(p["extra"], p["rho"] * r["direct"])
                                and t + duration <= h
                            ):
                                r.update(vehicle=i, picked=t, status="onboard")
                                v["load"] += 1
                                log.append([t, i, "in", r["id"]])
                    v["line"] = (v["line"] + 1) % len(loop)
                    dest = loop[v["line"]]
                else:
                    while v["route"]:
                        # Release existing riders at this stop before admitting new ones.
                        for j, (rid, event) in enumerate(v["route"]):
                            rr = rs[rid]
                            if (
                                rr["origin"] if event == "in" else rr["destination"]
                            ) != pos:
                                break
                            if event == "out" and rr["status"] == "onboard":
                                v["route"].insert(0, v["route"].pop(j))
                                break
                        k, kind = v["route"][0]
                        r = rs[k]
                        dest = r["origin" if kind == "in" else "destination"]
                        if dest != pos:
                            break
                        v["route"].pop(0)
                        if kind == "in":
                            if t - r["ready"] > p["wait"]:
                                r.update(status="missed")
                                v["route"].remove((k, "out"))
                                continue
                            # Hold an empty vehicle before boarding if red would consume
                            # the entire ride allowance. Waiting still counts towards SLA.
                            if not v["load"] and t - r["ready"] < p["wait"]:
                                edges = m[pos][r["destination"]][2]
                                if signal_wait(
                                    sim, edges, stops[pos]["offset"], t
                                ) > min(p["extra"], p["rho"] * r["direct"]):
                                    v["route"].insert(0, (k, kind))
                                    break
                            forecast = 0
                            current = pos
                            for rid, event in v["route"]:
                                nxt = rs[rid][
                                    "origin" if event == "in" else "destination"
                                ]
                                forecast += m[current][nxt][1]
                                current = nxt
                                if rid == k and event == "out":
                                    break
                            if forecast > r["direct"] + min(
                                p["extra"], p["rho"] * r["direct"]
                            ):
                                v["route"].remove((k, "out"))
                                r.update(status="pending", vehicle=None)
                                continue
                            r["plannedRide"] = forecast
                            r.update(status="onboard", picked=t)
                            v["load"] += 1
                        else:
                            r.update(status="completed", finished=t)
                            v["load"] -= 1
                        if not 0 <= v["load"] <= v["capacity"]:
                            raise RuntimeError("Нарушена вместимость")
                        log.append([t, i, kind, k])
                    if not v["route"] or dest == pos:
                        continue
                if t >= h:
                    continue
                name = f"v{i}_{t}"
                edges = m[pos][dest][2]
                sim.route.add(name, edges)
                sim.vehicle.add(
                    name,
                    name,
                    typeID="van",
                    departPos=str(stops[pos]["offset"]),
                    arrivalPos=str(stops[dest]["offset"]),
                    personCapacity=v["capacity"],
                    personNumber=v["load"],
                )
                moves[i] = (dest, name, t)
                v.update(activated=True, legs=v["legs"] + 1)
                log.append([t, i, "dispatch", pos, dest, edges])
        stats = [
            dict(
                id=v["id"],
                metres=v["metres"],
                empty=v["empty"],
                pkm=v["pm"],
                skm=v["metres"] * v["capacity"],
                cost=cost(v, v.get("billed", 0), v["seconds"], True),
                emptyCost=cost(v, v.get("emptyBilled", 0), v["emptySec"], False),
            )
            for v in vs
            if v["activated"]
        ]
        for r in rows:
            if r["status"] == "completed":
                limit = r["direct"] + min(p["extra"], p["rho"] * r["direct"])
                r["planningOverrun"] = max(0, r.get("plannedRide", 0) - limit)
                r["executionOverrun"] = max(0, r["finished"] - r["picked"] - limit)
        geo.write(out / "trips.json", rows)
        geo.write(out / "movement.json", snapshot)
        geo.write(out / "dispatch.json", log)
        geo.write(out / "costs.json", stats)
        return compute(rows, stats, p, ms)
    finally:
        traci.close()
