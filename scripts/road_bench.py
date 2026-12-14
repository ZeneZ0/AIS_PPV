from collections import Counter
from time import perf_counter

from app import geo, roads


def main():
    i = dict(network="baley", hash=geo.verify("baley"), params={})
    v = dict(km=15, hour=250)
    t = perf_counter()
    g, s, xy = roads.graph_for(*roads.config(i, v))
    print(
        len(g),
        len(g.edges),
        Counter(roads.group(d["tags"]) for _, d in g.nodes(data=True)),
        perf_counter() - t,
    )
    a, b = list(s)[:2]
    t = perf_counter()
    for _ in range(100):
        roads.nx.shortest_path(g, s[a]["edge"], s[b]["edge"], weight="sec")
    print("single ms", (perf_counter() - t) * 10)
    t = perf_counter()
    m = roads.Matrix(i)
    pairs = [(a, b) for a in s for b in s if a != b]
    counts = Counter()
    for a, b in pairs:
        legs = roads.choices(i, v, a, b)
        counts[len(legs)] += 1
        assert legs
        if (a, b) in [pairs[0], pairs[20]] or (
            len(legs) > 1 and counts[len(legs)] == 1
        ):
            print(
                s[a]["name"],
                s[b]["name"],
                [
                    (l[0], l[1], round(roads.charge(l, v), 2), roads.cover(l))
                    for l in legs
                ],
            )
        m.leg(v, a, b)
    print("counts", counts, "cold ms", (perf_counter() - t) * 1000)
    t = perf_counter()
    for a, b in pairs:
        m.leg(v, a, b)
    print("warm ms", (perf_counter() - t) * 1000)


if __name__ == "__main__":
    main()
