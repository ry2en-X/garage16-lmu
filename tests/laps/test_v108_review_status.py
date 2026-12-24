"""V1.0.8: the upload's answer says whether the lap waits for an admin, and an approval says whether it made a best."""

from __future__ import annotations

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import fair_play
from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload
from tests.laps.test_v107_review_news import URL, _decide, _hold, _news


def _hold_every_upload(db, lap, _laps):
    lap.review_status = "held"
    return True


def test_the_answer_says_whether_the_lap_waits(client, monkeypatch):
    me = _register(client, "Me")
    assert _upload(client, me, lap_time=95.0, seed=80)["in_review"] is False
    monkeypatch.setattr(fair_play, "apply", _hold_every_upload)
    held = _upload(client, me, lap_time=94.0, seed=81, lap_number=2)
    assert held["in_review"] is True and held["personal_best"] is False and held["garage16_best"] is False
    again = _upload(client, me, lap_time=94.0, seed=81, lap_number=2)
    assert again["duplicate"] is True and again["in_review"] is True, "a second try gives the same answer"


def test_an_approval_that_makes_a_best_says_so(client, monkeypatch):
    fast, me = _register(client, "Fast"), _register(client, "Me")
    _upload(client, fast, lap_time=90.0, seed=70)
    monkeypatch.setattr(fair_play, "apply", _hold_every_upload)
    ids = [_upload(client, me, lap_time=t, seed=80 + n, lap_number=n + 1)["lap_id"] for n, t in enumerate((95.0, 96.0, 89.0, 88.0))]
    start = client.get(URL, headers=_headers(me)).json()["until"]
    for lap_id, decision in zip(ids, ("clear", "clear", "clear", "invalidate")):
        _decide(lap_id, decision)
    told = {d["lap_id"]: (d["personal_best"], d["garage16_best"]) for d in _news(me["driver_id"], start)["decisions"]}
    assert told == {ids[0]: (True, False), ids[1]: (False, False), ids[2]: (True, True), ids[3]: (False, False)}


def test_a_decision_of_an_older_version_is_no_best(client):
    me = _register(client, "Me")
    lap_id = _upload(client, me, lap_time=90.0, seed=80)["lap_id"]
    _hold(lap_id)
    start = client.get(URL, headers=_headers(me)).json()["until"]
    _decide(lap_id, "clear")
    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        review = {k: v for k, v in lap.validation["review"].items() if k != "records"}
        lap.validation = {**lap.validation, "review": review}
        db.commit()
    decision, = _news(me["driver_id"], start)["decisions"]
    assert decision["personal_best"] is False and decision["garage16_best"] is False
