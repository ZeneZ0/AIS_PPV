"""Rubles, metres and seconds. Money is rounded for presentation only."""

import math

PROFILES = {
    "balanced": [0.35, 0.30, 0.15, 0.10, 0.10],
    "social": [0.45, 0.15, 0.20, 0.15, 0.05],
    "economy": [0.25, 0.45, 0.10, 0.05, 0.15],
}
DEFAULT = dict(
    weights=PROFILES["balanced"],
    refs=[20, 2000, 300, 200],
    wait=900,
    extra=600,
    rho=0.5,
    batch=0,
    fare=40,
    support=0,
    municipal=0,
    tco=0,
)


def validate(p):
    w = p["weights"]
    ref = p["refs"]
    if (
        len(w) != 5
        or any(not math.isfinite(x) or x < 0 for x in w)
        or abs(sum(w) - 1) > 1e-8
    ):
        raise ValueError("Нужны пять неотрицательных весов в сумме 1")
    if len(ref) != 4 or any(not math.isfinite(x) or x <= 0 for x in ref):
        raise ValueError("Четыре масштаба должны быть положительными")
    if not 0 <= p["batch"] <= min(60, p["wait"]):
        raise ValueError("Недопустимое пакетное окно")


def cost(v, metres, seconds, used):
    return (
        float(v["km"]) * metres / 1000
        + float(v["hour"]) * seconds / 3600
        + float(v["fee"]) * int(used)
    )


def objective(p, u, c, w, d, eta):
    return sum(a * x / b for a, x, b in zip(p["weights"], (u, c, w, d), p["refs"])) + p[
        "weights"
    ][4] * (1 - (eta or 0))


def finance(p, c, n, pkm):
    revenue = n * p["fare"]
    support = p["support"]
    municipal = p["municipal"]
    return dict(
        cost=c,
        perPassenger=c / n if n else None,
        perPkm=c / pkm if pkm else None,
        revenue=revenue,
        support=support,
        municipal=municipal,
        gap=max(0, c - revenue - support - municipal),
        tco=p["tco"],
    )
