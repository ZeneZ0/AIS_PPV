"""Paired synthetic experiment. Archives stay under data/."""

import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, stdev

from app import geo, sumo


def trial(item):
    seed, surface, method = item
    cfg = geo.read(Path("tests/fixtures/seed42.json"))
    cfg["corridor"][-1] = "11493933692"
    cfg["params"]["surface"] = surface
    cfg["method"] = method
    out = Path("data/paired") / f"{method}-{seed}-{surface}"
    out.mkdir(parents=True, exist_ok=True)
    result = sumo.run(cfg, seed, out.resolve())
    return dict(
        seed=seed,
        surface=surface,
        method=method,
        **{
            k: result[k]
            for k in (
                "rate",
                "distance",
                "wait",
                "cost",
                "violations",
                "used",
                "unfinished",
                "F",
            )
        },
    )


if __name__ == "__main__":
    tasks = [(s, a, "dynamic") for s in range(42, 72) for a in range(2)]
    tasks.extend((42, 0, m) for m in ["fixed", "solo", "pool"])
    with ProcessPoolExecutor(2) as pool:
        rows = list(pool.map(trial, tasks))
    with open("data/paired.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for k in list(rows[0])[3:]:
        pairs = [
            (l[k], r[k])
            for l, r in zip(rows[:60:2], rows[1:60:2])
            if None not in (l[k], r[k])
        ]
        diffs = [b - a for a, b in pairs]
        print(
            k,
            len(pairs),
            *[
                round(v, 5)
                for v in (
                    mean(x for x, y in pairs),
                    mean(y for x, y in pairs),
                    mean(diffs),
                    stdev(diffs),
                    2.04523 * stdev(diffs) / len(pairs) ** 0.5,
                )
            ],
        )
