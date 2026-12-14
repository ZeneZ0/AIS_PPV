"""Generate another catalogue over the exact same versioned Baley road graph."""

import shutil
import sys

from app.geo import digest, network, read, write


def subset(source, key, limit):
    parent = network(source)
    dest = network(key)
    cfg = read(parent / "config.json")
    if not 2 <= limit <= len(cfg["stops"]):
        raise ValueError("Неверное количество")
    dest.mkdir(exist_ok=False)
    cfg["stops"] = cfg["stops"][:limit]
    keys = list(map(str, cfg["stops"]))
    write(dest / "config.json", cfg)
    for f in ("network.net.xml", "roads.json", "source.osm"):
        shutil.copyfile(parent / f, dest / f)
    stops = read(parent / "stops.json")
    m = read(parent / "matrix.json")
    write(dest / "stops.json", {k: stops[k] for k in keys})
    write(dest / "matrix.json", {a: {b: m[a][b] for b in keys} for a in keys})
    write(dest / "manifest.json", {p.name: digest(p) for p in dest.iterdir()})


if __name__ == "__main__":
    subset(sys.argv[1], sys.argv[2], int(sys.argv[3]))
