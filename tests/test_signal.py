from pathlib import Path

import pytest

from app import geo, sumo


@pytest.mark.parametrize("method", ["dynamic", "pool"])
def test_seed42(tmp_path, method):
    cfg = geo.read(Path(__file__).parent / "fixtures/seed42.json")
    cfg["method"] = method
    result = sumo.run(cfg, 42, tmp_path)
    r = geo.read(tmp_path / "trips.json")[9]
    assert r["id"] == 10 and r["status"] == "completed"
    assert r["direct"] == 67 and r["finished"] - r["picked"] <= 100.5
    assert not result["violations"]


@pytest.mark.parametrize("seed", [57, 70])
def test_intersections(tmp_path, seed):
    cfg = geo.read(Path(__file__).parent / "fixtures/seed42.json")
    cfg["corridor"][-1] = "11493933692"
    cfg["params"]["surface"] = 1
    result = sumo.run(cfg, seed, tmp_path)
    assert result["served"] > 0
    assert result["violations"] == 0
    assert all(not r.get("planningOverrun") for r in geo.read(tmp_path / "trips.json"))
