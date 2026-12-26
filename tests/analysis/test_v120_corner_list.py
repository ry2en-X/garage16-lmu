"""V1.2: a layout's corners are learned once and then fixed — the same number is the same place in every analysis."""
from __future__ import annotations

import random

import numpy as np
import pytest

from server.analysis import corner_list
from server.analysis.corners import corner_analysis
from server.analysis.telemetry_analysis import load_lap
from server.core.database import SessionLocal
from tests.analysis.test_v105_stints import _add_laps
from tests.helpers.reference_lap import Corner, record, simulate
from tests.helpers.v093 import headers, register

CORNERS = (420, 900, 1500, 2050, 2700, 3300)


def many_laps(count=60, seed=2, spin_in=0):
    """Laps of two classes: apexes scatter, sometimes one is not found, only the slower class lifts at 1500; a few spins."""
    rng = random.Random(seed)
    laps = []
    for index in range(count):
        car_class = "GT3" if index % 3 == 0 else "Hypercar"
        apexes = [at + rng.gauss(0, 9) for at in CORNERS if (at != 1500 or car_class == "GT3") and rng.random() > 0.08]
        if index < spin_in:
            apexes.append(rng.uniform(1700, 1900))
        laps.append((car_class, sorted(apexes)))
    return laps


def test_the_list_holds_the_corners_and_no_spins():
    for seed in range(8):
        found = corner_list.learn(many_laps(seed=seed, spin_in=6))
        assert len(found) == len(CORNERS) and all(abs(a - b) < 12 for a, b in zip(found, CORNERS)), found


def driven(tmp_path, name, corners):
    path = tmp_path / f"{name}.parquet"
    record(simulate(4000.0, corners), phase=0.37).to_parquet(path)
    return load_lap(path, ["speed", "brake", "throttle", "steering", "long_g"])


def test_numbers_do_not_depend_on_the_laps(tmp_path):
    clean = driven(tmp_path, "clean", [Corner(800.0, 118.0), Corner(2000.0, 170.0), Corner(3300.0, 92.0)])
    spun = driven(tmp_path, "spun", [Corner(812.0, 118.0), Corner(1450.0, 40.0), Corner(2010.0, 171.0), Corner(3300.0, 92.0)])
    flat = driven(tmp_path, "flat", [Corner(805.0, 118.0), Corner(3300.0, 92.0)])
    known = [800, 2000, 3300]
    assert [c["n"] for c in corner_analysis(clean, spun)] == [1, 2, 3, 4], "before: the spin is a corner, the last one is number 4"
    for other in (spun, flat, clean):
        found = corner_analysis(clean, other, known=known)
        assert [c["n"] for c in found] == [1, 2, 3] and all(abs(c["apex"] - at) < 60 for c, at in zip(found, known))
        end = min(clean.dist[-1], other.dist[-1])
        whole = np.interp(end, clean.dist, clean.raw["t"]) - np.interp(end, other.dist, other.raw["t"])
        begin = max(clean.dist[0], other.dist[0])
        whole -= np.interp(begin, clean.dist, clean.raw["t"]) - np.interp(begin, other.dist, other.raw["t"])
        assert sum(c["delta"] for c in found) == pytest.approx(whole, abs=0.01), "no time gets lost between the corners"


def test_a_list_is_learned_once_and_stays(client):
    from server.ops.background import corner_lists_cycle

    me = register(client, "Corners")

    def drive(laps, start):
        _add_laps(me["driver_id"], [(n, 97.0 + n * 0.01, 1_700_000_000 + start + 100 * n, {"car_class": c, "lap_stats": {"corners": [[a, None, 100, None, 150] for a in apexes]}})
                                    for n, (c, apexes) in enumerate(laps, 1)])
    drive(many_laps(8), 0)
    assert corner_lists_cycle() == 0, "too few laps"
    drive(many_laps(40), 10_000)
    assert corner_lists_cycle() == 1
    with SessionLocal() as db:
        first = corner_list.known(db, "Monza")
        assert len(first) == len(CORNERS) and corner_list.known(db, "Spa") is None and corner_list.known(db, None) is None
    drive([("Hypercar", [100.0, 200.0, 3000.0])] * 90, 90_000)
    assert corner_lists_cycle() == 0
    with SessionLocal() as db:
        assert corner_list.known(db, "Monza") == first and corner_list.forget(db, "Monza")
        db.commit()
    assert corner_lists_cycle() == 1


def test_the_reason_of_a_lap_names_the_fixed_corner(client):
    from server.core.models import AppSetting

    me = register(client, "Reason")
    _add_laps(me["driver_id"], [(1, 97.0, 1_700_000_000, {})])
    lap = _add_laps(me["driver_id"], [(2, 98.0, 1_700_000_100, {
        "review_status": "not_scored", "lap_stats": {"corners": [[2050, None, 100, None, 150]]},
        "validation": {"findings": [{"code": "four_wheels_off", "severity": "review", "at": 2060}]}})])[0]
    with SessionLocal() as db:
        db.add(AppSetting(key=corner_list._key("Monza"), value=",".join(map(str, CORNERS))))
        db.commit()
    body = client.get("/api/v1/stints/session", params={"lap_id": lap}, headers=headers(me)).json()
    assert next(row for row in body["laps"] if row["id"] == lap)["reasons"][0]["corner"] == 4, "its own corners alone would say 1"
