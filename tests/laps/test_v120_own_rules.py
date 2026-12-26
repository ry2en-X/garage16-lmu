"""V1.2: the admin's switch for Garage16's own track-limits measurements. LMU's own signals always apply."""
from __future__ import annotations

import pytest

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import scoring
from tests.helpers.v093 import register
from tests.laps.test_v110_not_scored import ADMIN, FRAUD, OFF, _audit, _row, _status
from tests.laps.test_v120_edge_and_dates import EDGE, WATCHED, _settle

URL = "/api/v1/admin/review/own-rules"
JUDGED = {"steps_per_point": 4, "late": {"complete": True, "steps": [[0.0, 0]]}}


def _lap(driver, seconds, status="held", findings=(OFF,), inputs=JUDGED, signals=WATCHED, **extra):
    lap = _row(driver, seconds, status, findings, signals=signals, **extra)
    with SessionLocal() as db:
        db.get(Lap, lap).check_inputs = inputs
        db.commit()
    return lap


def _switch(client, on):
    response = client.put(URL, json={"enabled": on}, headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


def test_they_are_on_until_an_admin_switches_them_off(client):
    assert client.get(URL).status_code in (401, 403)
    assert client.put(URL, json={"enabled": False}).status_code in (401, 403)
    assert client.get(URL, headers=ADMIN).json() == {"enabled": True, "laps": 0}
    assert client.put(URL, json={"enabled": "off"}, headers=ADMIN).status_code == 422
    me = register(client, "Default")
    assert _settle(_lap(me, 90.0)) == "held"


def test_switched_off_a_lap_lmu_let_pass_counts_also_as_a_best(client):
    me = register(client, "Best")
    waiting, slower = _lap(me, 90.0), _lap(me, 94.0, "not_scored", (OFF, EDGE))
    assert client.get("/api/v1/admin/review/groups", headers=ADMIN).json()["own_rules"] == {"enabled": True, "laps": 2}
    assert _switch(client, False) == {"enabled": False, "laps": 2, "changed": 2}
    assert _status(waiting, slower) == [None, None]
    assert _switch(client, False)["changed"] == 0, "a second click changes nothing"
    assert _settle(_lap(me, 89.0, findings=(OFF, EDGE))) is None, "and a new lap"
    assert [entry[0] for entry in _audit("lap.own_rules")] == [waiting, slower] and len(_audit("review.own_rules_set")) == 1
    (entry,) = client.get("/api/v1/public/leaderboards/class/Ring/GT3").json()
    assert entry["lap_time"] == 89.0


@pytest.mark.parametrize("change", [
    {"findings": (OFF, {"code": "track_limits_points", "severity": "review"})}, {"findings": (OFF, {"code": "late_track_limits", "severity": "review"})},
    {"findings": (OFF, {"code": "penalty_added", "severity": "review"})}, {"findings": (OFF, FRAUD)}, {"signals": ["track_edge", "surface_type"]},
    {"inputs": {**JUDGED, "steps_per_point": 0}}, {"inputs": {**JUDGED, "late": {"complete": False}}}, {"inputs": {**JUDGED, "late": None}}, {"inputs": None},
    {"fair_play": {"reason": "new_driver"}}, {"review": {"decision": "further"}}])
def test_without_lmus_whole_and_clean_verdict_the_lap_still_waits(client, change):
    me = register(client, "Strict")
    _switch(client, False)
    lap = _lap(me, 90.0, **change)
    assert _settle(lap) == "held"
    assert client.get(URL, headers=ADMIN).json()["laps"] == 0


def test_switched_on_again_the_laps_are_judged_as_before(client):
    me, other = register(client, "Back"), register(client, "Other")
    clean = _row(other, 91.0)
    _switch(client, False)
    best, second, edge = (_lap(me, seconds, findings=found) for seconds, found in ((90.0, (OFF,)), (92.0, (OFF,)), (93.0, (EDGE,))))
    assert [_settle(lap) for lap in (best, second, edge)] == [None, None, None]
    assert _switch(client, True)["changed"] == 2
    assert _status(best, second, edge, clean) == ["held", "held", "held", None], "no best without a look, and nobody else is touched"
    done = _row(me, 89.5)
    assert _settle(_lap(me, 95.0)) == "not_scored" and _status(done) is None


def test_a_lost_best_does_not_send_laps_back_while_they_are_off(client):
    me = register(client, "Lost")
    best = _row(me, 90.0)
    _switch(client, False)
    edge = _lap(me, 92.0, findings=(EDGE,))
    assert _settle(edge) is None
    with SessionLocal() as db:
        lap = db.get(Lap, best)
        lap.is_valid = False
        assert scoring.best_lost(db, lap, "invalidated") == []
        db.commit()
    assert _status(edge) is None


def test_what_an_admin_decided_stays(client):
    me = register(client, "Decided")
    rejected, cleared = _lap(me, 90.0, "invalidated", valid=False), _lap(me, 91.0, "cleared")
    _switch(client, False)
    _switch(client, True)
    assert _status(rejected, cleared) == ["invalidated", "cleared"]
