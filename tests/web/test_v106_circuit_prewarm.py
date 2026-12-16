"""V1.0.6 WP-6: /circuits/cards — the first call after a restart was slow (it read one lap file per layout, and
several calls at once read the same file several times). Now the outlines are warmed in the background after the
start, and several first calls at the same time share ONE computation."""
from __future__ import annotations

import threading
import time

import pytest
from fastapi import HTTPException

from server.analysis.telemetry_analysis import AnalysisError
from server.api.v1 import circuits
from server.core.database import SessionLocal
from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

URL = "/api/v1/circuits/cards"


@pytest.fixture(autouse=True)
def _fresh_outline_cache():
    circuits._OUTLINE_CACHE.clear()
    circuits._OUTLINE_FLIGHTS.clear()
    yield
    circuits._OUTLINE_CACHE.clear()
    circuits._OUTLINE_FLIGHTS.clear()


def _count_reads(monkeypatch, delay=0.0):
    calls = []
    real = circuits._outline_from_lap

    def counting(lap, points=circuits.OUTLINE_POINTS):
        calls.append((lap.id, points))
        if delay:
            time.sleep(delay)
        return real(lap, points)

    monkeypatch.setattr(circuits, "_outline_from_lap", counting)
    return calls


def test_several_first_calls_at_once_compute_the_outline_once(client, monkeypatch):
    me = _register(client, "Flight")
    _upload(client, me, lap_time=90.0, seed=1)
    calls = _count_reads(monkeypatch, delay=0.3)
    answers, barrier = [], threading.Barrier(6)

    def ask():
        barrier.wait(10)
        with SessionLocal() as db:
            answers.append(circuits._outline_for_track(db, "Le Mans", circuits.CARD_POINTS))

    threads = [threading.Thread(target=ask) for _ in range(6)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert len(answers) == 6 and len(calls) == 1, f"one computation for six callers, got {calls}"
    assert all(a is answers[0] for a in answers) or all(a == answers[0] for a in answers)
    assert not circuits._OUTLINE_FLIGHTS, "the flight is over"
    with SessionLocal() as db:
        circuits._outline_for_track(db, "Le Mans", circuits.CARD_POINTS)
    assert len(calls) == 1, "and the next call is a plain cache hit"


def test_several_card_requests_at_once_over_http_read_the_file_once(client, monkeypatch):
    me = _register(client, "HttpFlight")
    _upload(client, me, lap_time=90.0, seed=2)
    calls = _count_reads(monkeypatch, delay=0.3)
    codes, barrier = [], threading.Barrier(4)

    def ask():
        barrier.wait(10)
        codes.append(client.get(URL, params={"track_name": "Le Mans"}, headers=_headers(me)).status_code)

    threads = [threading.Thread(target=ask) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert codes == [200] * 4 and len(calls) == 1


def test_an_error_goes_to_everybody_who_waited_and_the_next_try_computes_again(client, monkeypatch):
    me = _register(client, "Err")
    _upload(client, me, lap_time=90.0, seed=3)
    attempts = []

    def failing(lap, points=circuits.OUTLINE_POINTS):
        attempts.append(lap.id)
        time.sleep(0.2)
        raise AnalysisError("no position data")

    monkeypatch.setattr(circuits, "_outline_from_lap", failing)
    with SessionLocal() as db:   # (SQLite holds its write lock for a whole session: read the lap first, then race)
        lap = db.query(circuits.Lap).first()
        db.expunge(lap)
    key = (lap.track_name, lap.id, circuits.CARD_POINTS)
    results, barrier = [], threading.Barrier(3)

    def ask():
        barrier.wait(10)
        try:
            circuits._outline_once(key, lap, circuits.CARD_POINTS)
        except AnalysisError as exc:
            results.append(str(exc))

    threads = [threading.Thread(target=ask) for _ in range(3)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert results == ["no position data"] * 3 and len(attempts) == 1
    assert not circuits._OUTLINE_FLIGHTS and not circuits._OUTLINE_CACHE, "an error is not cached"
    monkeypatch.undo()
    with SessionLocal() as db:
        assert circuits._outline_for_track(db, "Le Mans", circuits.CARD_POINTS)["length_m"] > 0


def test_a_waiter_that_hears_nothing_computes_it_itself(client, monkeypatch):
    me = _register(client, "Wait")
    _upload(client, me, lap_time=90.0, seed=4)
    with SessionLocal() as db:
        lap = db.query(circuits.Lap).first()
        db.expunge(lap)
    key = (lap.track_name, lap.id, circuits.CARD_POINTS)
    circuits._OUTLINE_FLIGHTS[key] = circuits._Flight()     # a leader that never reports back
    monkeypatch.setattr(circuits, "OUTLINE_WAIT_S", 0.1)
    assert circuits._outline_once(key, lap, circuits.CARD_POINTS)["length_m"] > 0


# ---------------------------------------------------------------- the warm-up

def test_after_the_warm_up_the_first_cards_call_reads_no_file(client, monkeypatch):
    me = _register(client, "Warm")
    _upload(client, me, lap_time=90.0, seed=5)
    _upload(client, me, lap_time=85.0, seed=6, track="Monza")
    calls = _count_reads(monkeypatch)
    out = circuits.prewarm_outlines()
    assert out == {"warmed": 2, "failed": 0, "layouts": 2, "aborted": False} and len(calls) == 2
    assert {points for _, points in calls} == {circuits.CARD_POINTS}
    res = client.get(URL, params=[("track_name", "Le Mans"), ("track_name", "Monza")], headers=_headers(me))
    assert res.status_code == 200 and all(t["outline"] for t in res.json()["tracks"].values())
    assert len(calls) == 2, "the cards were answered from the warmed cache"


def test_the_warm_up_takes_the_busiest_layouts_first_and_not_more_than_the_cache_holds(client, monkeypatch):
    me = _register(client, "Busy")
    _upload(client, me, lap_time=90.0, seed=7, track="Monza")
    for n in range(3):
        _upload(client, me, lap_time=90.0 + n, seed=8 + n, track="Le Mans", lap_number=n + 2)
    _count_reads(monkeypatch)
    order = []
    real = circuits._outline_for_track
    monkeypatch.setattr(circuits, "_outline_for_track", lambda db, name, points=circuits.OUTLINE_POINTS: (order.append(name), real(db, name, points))[1])
    out = circuits.prewarm_outlines(limit=1)
    assert order == ["Le Mans"] and out["layouts"] == 1


def test_the_warm_up_skips_layouts_without_an_outline_and_a_crash_does_not_stop_it(client, monkeypatch):
    me = _register(client, "Skip")
    _upload(client, me, lap_time=90.0, seed=11, track="Monza")
    _upload(client, me, lap_time=90.0, seed=12, track="Le Mans")
    _upload(client, me, lap_time=90.0, seed=13, track="Spa")
    real = circuits._outline_for_track

    def wrapped(db, name, points=circuits.OUTLINE_POINTS):
        if name == "Le Mans":
            raise RuntimeError("disk error")
        if name == "Monza":
            raise HTTPException(404, "No lap with usable position data.")
        return real(db, name, points)

    monkeypatch.setattr(circuits, "_outline_for_track", wrapped)
    out = circuits.prewarm_outlines()
    assert out == {"warmed": 1, "failed": 2, "layouts": 3, "aborted": False}


def test_the_warm_up_ends_between_two_layouts_when_asked(client, monkeypatch):
    me = _register(client, "Stop")
    for i, name in enumerate(("Monza", "Le Mans", "Spa")):
        _upload(client, me, lap_time=90.0, seed=20 + i, track=name)
    stop = threading.Event()
    real = circuits._outline_for_track
    seen = []

    def wrapped(db, name, points=circuits.OUTLINE_POINTS):
        seen.append(name)
        stop.set()
        return real(db, name, points)

    monkeypatch.setattr(circuits, "_outline_for_track", wrapped)
    out = circuits.prewarm_outlines(stop=stop)
    assert len(seen) == 1 and out["warmed"] == 1 and out["layouts"] == 3


def test_the_warm_up_with_no_laps_is_a_quiet_no_op(client):
    assert circuits.prewarm_outlines() == {"warmed": 0, "failed": 0, "layouts": 0, "aborted": False}


def test_the_background_cycle_runs_the_warm_up_with_the_stop_event(client, monkeypatch):
    from server.ops import background

    me = _register(client, "Cycle")
    _upload(client, me, lap_time=90.0, seed=30)
    assert background.prewarm_cycle(threading.Event()) == {"warmed": 1, "failed": 0, "layouts": 1, "aborted": False}
