"""Aggregation is by people, not bookings. Nulls remain null."""

import numpy as np

from .economy import finance, objective

UNITS = {
    "requests": "заявок",
    "served": "чел.",
    "unserved": "чел.",
    "unfinished": "заявок",
    "cancelled": "заявок",
    "people": "чел.",
    "rate": "%",
    "wait": "мин",
    "maxWait": "мин",
    "p95": "мин",
    "extra": "мин",
    "distance": "км",
    "empty": "км",
    "pkm": "пасс.·км",
    "skm": "место·км",
    "eta": "%",
    "used": "ТС",
    "cost": "₽",
    "perPassenger": "₽/чел.",
    "perPkm": "₽/пасс.·км",
    "emptyCost": "₽",
    "support": "₽",
    "municipal": "₽",
    "revenue": "₽",
    "tco": "₽",
    "gap": "₽",
    "ms": "мс",
    "F": "балл",
    "violations": "случаев",
}


def compute(rows, stats, p, ms=0):
    keep = [r for r in rows if r["status"] != "cancelled"]
    total = sum(r["seats"] for r in keep)
    unserved = sum(r["seats"] for r in keep if r["status"] in ("missed", "rejected"))
    wait = []
    extra = []
    bad = 0
    unfinished = 0
    for r in keep:
        if r["status"] in ("assigned", "pending", "onboard"):
            unfinished += 1
        if r["status"] != "completed":
            continue
        w = r["picked"] - r["ready"]
        d = max(0, r["finished"] - r["picked"] - r["direct"])
        bad += int(
            w > p["wait"] or w < 0 or d > min(p["extra"], p["rho"] * r["direct"])
        )
        wait.extend([w / 60] * r["seats"])
        extra.extend([d / 60] * r["seats"])

    def total_stat(k):
        return sum(x[k] for x in stats)

    pm = total_stat("pkm") / 1000
    sm = total_stat("skm") / 1000
    eta = pm / sm if sm else None
    c = total_stat("cost")
    n = len(wait)
    return dict(
        requests=len(rows),
        cancelled=len(rows) - len(keep),
        people=total,
        served=n,
        unserved=unserved,
        unfinished=unfinished,
        rate=100 * n / total if total else None,
        wait=sum(wait) / n if n else None,
        maxWait=max(wait, default=None),
        p95=float(np.percentile(wait, 95)) if n else None,
        extra=sum(extra) / n if n else None,
        distance=total_stat("metres") / 1000,
        empty=total_stat("empty") / 1000,
        pkm=pm,
        skm=sm,
        eta=100 * eta if sm else None,
        used=len(stats),
        emptyCost=total_stat("emptyCost"),
        ms=ms,
        F=objective(p, unserved, c, sum(wait), sum(extra), eta),
        violations=bad,
        **finance(p, c, n, pm),
    )
