"""Measure the live API against a local demo and a 5 × 20 insertion separately."""

import concurrent.futures
import platform
import statistics
import sys
import threading
import time

import httpx

from app import economy, geo, roads, routing


def main(base):
    client = httpx.Client(base_url=base, trust_env=False, timeout=10)

    def login():
        return {
            "Authorization": "Bearer "
            + client.post("api/login", json={"login": "dispatcher"})
            .raise_for_status()
            .json()["token"]
        }

    token = login()
    barrier = threading.Barrier(10)

    def run(i):
        out = []
        for j in range(10):
            barrier.wait(timeout=30)
            t = time.perf_counter()
            client.get(
                ["api/state", "api/report", "api/experiments", "api/state"][j % 4],
                headers=token,
            ).raise_for_status()
            out.append((time.perf_counter() - t) * 1000)
        return out

    with concurrent.futures.ThreadPoolExecutor(10) as ex:
        times = sum(ex.map(run, range(10)), [])
    print(
        platform.platform(),
        sys.version.split()[0],
        len(times),
        "requests p95 nearest rank (ms)",
        round(sorted(times)[94], 3),
        "max",
        round(max(times), 3),
    )
    client.post("/api/logout", headers=token)
    m = roads.Matrix(dict(network="baley", hash=geo.verify("baley"), params={}))
    a, b = list(geo.read(geo.network("baley") / "stops.json"))[:2]
    rs = {
        i: dict(origin=a, destination=b, ready=0, status="pending", seats=1)
        for i in range(51)
    }
    vs = []
    for i in range(5):
        seq = range(i * 10, i * 10 + 10)
        vs.append(
            dict(
                id=i + 1,
                pos=a,
                load=0,
                available=True,
                driver="test",
                capacity=12,
                km=15,
                hour=200,
                fee=50,
                end=10000,
                route=[(k, action) for action in ("in", "out") for k in seq],
            )
        )
    times = []
    accepted = 0
    for n in range(20):
        copy = [dict(v) for v in vs]
        t = time.perf_counter()
        d = routing.insert(copy, rs, 50, m, economy.DEFAULT, 0)
        times.append((time.perf_counter() - t) * 1000)
        score, _ = routing.evaluate(copy, rs, m, economy.DEFAULT, 0, rs.keys())
        assert score["U"] == 0 and len(d["options"]) == 1155
        accepted += 1
    print(
        "5 vehicles, 20 events, 1155 positions,",
        accepted,
        "valid plans, 0 validation failures. Median (ms)",
        round(statistics.median(times), 3),
        "max",
        round(max(times), 3),
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
