"""V1.0.9: GET /api/v1/laps/record-news — the Garage16 Bests other drivers set since the desktop client last asked."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import event, text

from server.core.config import settings
from server.core.database import SessionLocal, engine
from server.core.models import Driver, Lap, RecordEvent
from server.laps import record_news
from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

URL = "/api/v1/laps/record-news"


def _news(driver_id, since, ahead=120):
    with SessionLocal() as db:
        return record_news.record_news(db, driver_id, since, datetime.now(timezone.utc) + timedelta(seconds=ahead))


def _change(model, row_id, **values):
    with SessionLocal() as db:
        row = db.get(model, row_id)
        for name, value in values.items():
            setattr(row, name, value)
        db.commit()


def _start(client, account):
    return client.get(URL, headers=_headers(account)).json()["until"]


def test_the_first_answer_tells_no_old_records_and_only_a_signed_in_driver_gets_one(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    _upload(client, me, lap_time=95.0, seed=1)
    _upload(client, other, lap_time=94.0, seed=2)
    body = client.get(URL, headers=_headers(me)).json()
    assert body["records"] == [] and body["total"] == 0 and datetime.fromisoformat(body["until"]).tzinfo
    assert client.get(URL, params={"since": "nonsense"}, headers=_headers(me)).json()["records"] == []
    assert client.get(URL).status_code == 401
    assert client.get(URL, params={"since": "x" * 41}, headers=_headers(me)).status_code == 422


def test_a_record_of_another_driver_is_told_once_and_not_to_himself(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    start = _start(client, me)
    _upload(client, me, lap_time=95.0, seed=1)
    _upload(client, other, lap_time=94.5, seed=2)
    better = _upload(client, other, lap_time=94.0, seed=3, lap_number=2)
    assert _news(me["driver_id"], start, ahead=0)["records"] == [], "not before its transaction is surely written"
    news = _news(me["driver_id"], start)
    (record,) = news["records"]
    assert news["total"] == 1 and record["lap_id"] == better["lap_id"], "two improvements of one record: the newest"
    assert (record["driver_name"], record["track_name"], record["car_model"], record["lap_time"], record["previous_best"]) == (
        "Other", "Le Mans", "Ferrari 499P", 94.0, 94.5)
    assert datetime.fromisoformat(record["at"]).tzinfo and set(record) == {"lap_id", "driver_name", "track_name", "car_model", "lap_time", "previous_best", "at"}
    assert _news(me["driver_id"], news["until"])["records"] == []
    assert _news(other["driver_id"], start)["records"] == []


def test_a_first_lap_and_a_record_the_driver_has_taken_back_are_no_news(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    start = _start(client, me)
    _upload(client, other, lap_time=100.0, seed=1, track="Monza")
    assert _news(me["driver_id"], start)["total"] == 0, "nobody was beaten"
    _upload(client, other, lap_time=95.0, seed=2)
    _upload(client, other, lap_time=94.0, seed=3, lap_number=2)
    _upload(client, me, lap_time=93.0, seed=4)
    assert _news(me["driver_id"], start)["total"] == 0
    assert [r["driver_name"] for r in _news(other["driver_id"], start)["records"]] == ["Me"]


def test_only_official_laps_count_and_a_locked_driver_is_not_named(client):
    me, other, third = _register(client, "Me"), _register(client, "Other"), _register(client, "Third")
    start = _start(client, me)
    _upload(client, me, lap_time=95.0, seed=1)
    older = _upload(client, other, lap_time=94.0, seed=2)
    newer = _upload(client, third, lap_time=93.0, seed=3)
    assert [r["lap_id"] for r in _news(me["driver_id"], start)["records"]] == [newer["lap_id"]]
    _change(Lap, newer["lap_id"], review_status="held")
    assert [r["lap_id"] for r in _news(me["driver_id"], start)["records"]] == [older["lap_id"]], "what is left counts"
    _change(Lap, newer["lap_id"], review_status=None)
    _change(Driver, third["driver_id"], is_locked=True)
    assert _news(me["driver_id"], start)["records"] == [], "neither his name nor the record he has beaten"
    _change(Driver, third["driver_id"], is_locked=False)
    _change(Lap, newer["lap_id"], is_valid=False)
    _change(Lap, older["lap_id"], is_valid=False)
    assert _news(me["driver_id"], start)["total"] == 0


def test_a_long_absence_is_cut_and_the_starting_point_never_goes_back(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    _upload(client, me, lap_time=95.0, seed=1)
    lap = _upload(client, other, lap_time=94.0, seed=2)
    long_ago = "2026-01-01T00:00:00"
    assert _news(me["driver_id"], long_ago)["total"] == 1, "a time without a zone is UTC"
    with SessionLocal() as db:
        db.query(RecordEvent).filter(RecordEvent.lap_id == lap["lap_id"]).update(
            {RecordEvent.created_at: datetime.now(timezone.utc) - record_news.LOOK_BACK - timedelta(hours=1)})
        db.commit()
    assert _news(me["driver_id"], long_ago)["total"] == 0
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert _news(me["driver_id"], future) == {"until": future, "total": 0, "records": []}


def test_many_records_are_counted_and_only_some_named(client, monkeypatch):
    monkeypatch.setattr(record_news, "NEWS_RECORDS", 2)
    me, other = _register(client, "Me"), _register(client, "Other")
    start = _start(client, me)
    for n, track in enumerate(("Le Mans", "Monza", "Spa")):
        _upload(client, me, lap_time=95.0, seed=10 + n, track=track)
        _upload(client, other, lap_time=94.0, seed=20 + n, track=track)
    news = _news(me["driver_id"], start)
    assert news["total"] == 3 and [r["track_name"] for r in news["records"]] == ["Spa", "Monza"]


def test_it_is_one_indexed_question_that_changes_nothing(client):
    me = _register(client, "Me")
    asked = []

    def note(_conn, _cursor, statement, parameters, *_rest):
        if not statement.upper().startswith("BEGIN"):
            asked.append((statement, parameters))
    event.listen(engine, "before_cursor_execute", note)
    try:
        _news(me["driver_id"], datetime.now(timezone.utc).isoformat())
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert len(asked) == 1, asked
    ((statement, parameters),) = asked
    assert statement.lstrip().upper().startswith("SELECT")
    if engine.dialect.name == "sqlite":
        with engine.connect() as connection:
            plan = " ".join(str(row) for row in connection.exec_driver_sql("EXPLAIN QUERY PLAN " + statement, parameters))
        assert "ix_record_events_created_at" in plan and "SCAN" not in plan, plan
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM record_events WHERE announced_at IS NOT NULL")).scalar() == 0


def test_it_has_the_limit_of_the_review_news(client, monkeypatch):
    me = _register(client, "Me")
    monkeypatch.setitem(settings.rate_limits, "analysis", (2, 3600.0))
    assert [client.get(URL, headers=_headers(me)).status_code for _ in range(3)] == [200, 200, 429]
