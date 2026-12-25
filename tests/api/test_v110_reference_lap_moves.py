"""V1.1, final review N1: a reference lap follows when the server re-groups its lap to another car model."""
from __future__ import annotations

from datetime import datetime

from server.catalog import car_identity as ci
from server.core.database import SessionLocal
from server.core.models import Lap, ReferenceLap
from tests.analysis.test_analysis_end_to_end import _headers, _register
from tests.api.test_v105_notes_goals import T0, _laps
from tests.api.test_v110_my_laps import REF, _set

RAW = "397_25_499P"


def _refs(client, me):
    return [(r["car_model"], r["lap_id"]) for r in client.get(REF, headers=_headers(me)).json()["reference_laps"]]


def test_it_moves_with_the_lap_and_back_and_the_newer_choice_stays(client):
    key, model = ci.fallback_identity(RAW), "Ferrari 499P"
    me, both = _register(client, "One"), _register(client, "Two")
    laps = {}
    for driver in (me, both):
        lap = _laps(driver["driver_id"], [90.0], T0, car=key)[0]
        _set(lap, car_model=key, car_model_raw=RAW, car_identity_source=ci.SOURCE_VEH_FILE)
        assert client.put(REF, json={"lap_id": lap}, headers=_headers(driver)).status_code == 200
        laps[driver["driver_id"]] = lap
    other = _laps(both["driver_id"], [91.0], T0 + 500, car=model)[0]
    assert client.put(REF, json={"lap_id": other}, headers=_headers(both)).status_code == 200
    with SessionLocal() as db:
        db.query(ReferenceLap).filter(ReferenceLap.lap_id == other).update({ReferenceLap.updated_at: datetime(2030, 1, 1)})
        assert ci.learn_aliases(db, [(key, model, "lap")])["laps_moved"] == 2
        db.commit()
        assert db.get(Lap, laps[me["driver_id"]]).car_model == model
    assert _refs(client, me) == [(model, laps[me["driver_id"]])]
    assert _refs(client, both) == [(model, other)], "one per car model: the one chosen last"
    with SessionLocal() as db:
        ci.learn_aliases(db, [(key, "Ferrari 499P Evo", "lap")])       # a conflict: the laps go back
        db.commit()
    assert _refs(client, me) == [(key, laps[me["driver_id"]])]
    assert _refs(client, both) == [(model, other)]


def test_it_takes_the_place_of_one_whose_lap_is_gone(client):
    key, model = ci.fallback_identity(RAW), "Ferrari 499P"
    me = _register(client, "Gone")
    lap = _laps(me["driver_id"], [90.0], T0, car=key)[0]
    _set(lap, car_model=key, car_model_raw=RAW, car_identity_source=ci.SOURCE_VEH_FILE)
    client.put(REF, json={"lap_id": lap}, headers=_headers(me))
    with SessionLocal() as db:
        db.add(ReferenceLap(driver_id=me["driver_id"], track_name="Imola", car_model=model, lap_id=None, updated_at=datetime(2030, 1, 1)))
        db.commit()
        ci.learn_aliases(db, [(key, model, "lap")])
        db.commit()
    assert _refs(client, me) == [(model, lap)]
