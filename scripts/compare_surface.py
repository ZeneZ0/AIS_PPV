"""Reproduce the two surface scenarios on the archived synthetic input."""

from pathlib import Path

from app import geo, sumo

if __name__ == "__main__":
    cfg = geo.read(Path("tests/fixtures/seed42.json"))
    for surface in (0, 1):
        out = Path("data") / f"seed42-{surface}"
        out.mkdir(exist_ok=True, parents=True)
        cfg["params"]["surface"] = surface
        result = sumo.run(cfg, 42, out.resolve())
        print(surface, result)
        print(geo.read(out / "trips.json")[9])
