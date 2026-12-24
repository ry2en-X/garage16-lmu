"""V1.0.7: GET /api/v1/laps/review-news — what an admin decided since the client last asked."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import review
from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

URL = "/api/v1/laps/review-news"


def _hold(lap_id, state="held"):
    with SessionLocal() as db:
        db.get(Lap, lap_id).review_status = state
        db.commit()


def _decide(lap_id, decision):
    with SessionLocal() as db:
        review.apply_review(db, db.get(Lap, lap_id), decision)
        db.commit()


def _news(driver_id, since, ahead=120):
    with SessionLocal() as db:
        return review.review_news(db, driver_id, since, datetime.now(timezone.utc) + timedelta(seconds=ahead))


def test_waiting_laps_are_counted_and_the_first_answer_tells_no_old_decisions(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    ids = [_upload(client, me, lap_time=90.0 + n, seed=80 + n, lap_number=n + 1)["lap_id"] for n in range(3)]
    foreign = _upload(client, other, lap_time=95.0, seed=90)["lap_id"]
    for lap_id in (*ids, foreign):
        _hold(lap_id)
    _decide(ids[0], "clear")
    body = client.get(URL, headers=_headers(me)).json()
    assert body["waiting"] == 2 and body["decisions"] == [] and datetime.fromisoformat(body["until"]).tzinfo
    assert client.get(URL).status_code == 401
    assert client.get(URL, params={"since": "nonsense"}, headers=_headers(me)).json()["decisions"] == []


def test_each_decision_is_told_once_and_only_to_its_driver(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    ids = [_upload(client, me, lap_time=90.0 + n, seed=80 + n, lap_number=n + 1)["lap_id"] for n in range(2)]
    foreign = _upload(client, other, lap_time=95.0, seed=90)["lap_id"]
    for lap_id in (*ids, foreign):
        _hold(lap_id)
    start = client.get(URL, headers=_headers(me)).json()["until"]
    _decide(ids[1], "invalidate")
    _decide(ids[0], "clear")
    _decide(foreign, "clear")
    assert _news(me["driver_id"], start, ahead=0)["decisions"] == [], "not before its transaction is surely written"
    news = _news(me["driver_id"], start)
    assert [(d["lap_id"], d["decision"], d["lap_number"], d["track_name"]) for d in news["decisions"]] == [
        (ids[1], "invalidate", 2, "Le Mans"), (ids[0], "clear", 1, "Le Mans")]
    assert news["waiting"] == 0
    assert _news(me["driver_id"], news["until"])["decisions"] == []


def test_the_starting_point_never_goes_back_and_odd_entries_are_skipped(client):
    me = _register(client, "Me")
    lap_id = _upload(client, me, lap_time=90.0, seed=80)["lap_id"]
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert _news(me["driver_id"], future)["until"] == future
    naive = "2026-01-01T00:00:00"
    for validation in (None, {"review": "x"}, {"review": {"at": None}}):
        with SessionLocal() as db:
            lap = db.get(Lap, lap_id)
            lap.review_status, lap.validation = "cleared", validation
            db.commit()
        assert _news(me["driver_id"], naive)["decisions"] == []
