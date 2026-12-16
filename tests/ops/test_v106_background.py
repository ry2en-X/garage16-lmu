"""V1.0.6 WP-6: the server's background tasks (server/ops/background.py) — automatic release and outline
warm-up. They start after the server is up (the start and /health do not wait), a failing cycle does not end
the loop, shutdown ends them cleanly even in the middle of a long run, and the switch turns both off."""
from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import review
from server.ops import background
from tests.helpers.v106_wp6 import add_driver, add_lap


def _fast(monkeypatch, first="0.01", every="0.05", prewarm="0.01"):
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_FIRST_S", first)
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_INTERVAL_S", every)
    monkeypatch.setenv("GARAGE16_PREWARM_DELAY_S", prewarm)


def _run(coro):
    return asyncio.run(coro)


async def _until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return predicate()


def test_the_switch_and_the_times_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("GARAGE16_BACKGROUND_TASKS", raising=False)
    assert background.enabled() is True, "on by default"
    for off in ("0", "false", "No", "OFF"):
        monkeypatch.setenv("GARAGE16_BACKGROUND_TASKS", off)
        assert background.enabled() is False
    monkeypatch.setenv("GARAGE16_BACKGROUND_TASKS", "1")
    assert background.enabled() is True
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_INTERVAL_S", "abc")
    assert background._seconds("AUTO_RELEASE_INTERVAL_S", 900.0) == 900.0
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_INTERVAL_S", "-5")
    assert background._seconds("AUTO_RELEASE_INTERVAL_S", 900.0) == 0.0


def test_release_runs_again_and_again_and_the_warm_up_once(monkeypatch):
    _fast(monkeypatch)
    calls = {"release": 0, "prewarm": 0}

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=lambda stop: calls.__setitem__("release", calls["release"] + 1),
                    prewarm=lambda stop: calls.__setitem__("prewarm", calls["prewarm"] + 1))
        assert await _until(lambda: calls["release"] >= 3)
        await asyncio.sleep(0.15)
        await tasks.shutdown()
        return tasks

    tasks = _run(go())
    assert calls["prewarm"] == 1, "the warm-up runs once after the start"
    assert calls["release"] >= 3 and tasks.cycles["auto_release"] >= 3 and tasks.cycles["prewarm"] == 1
    n = calls["release"]
    time.sleep(0.2)
    assert calls["release"] == n, "nothing runs after shutdown"


def test_a_failing_cycle_is_logged_and_the_loop_goes_on(monkeypatch, caplog):
    _fast(monkeypatch)
    calls = []

    def flaky(stop):
        calls.append(1)
        if len(calls) <= 2:
            raise RuntimeError("database gone")

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=flaky, prewarm=lambda stop: (_ for _ in ()).throw(RuntimeError("no outlines")))
        assert await _until(lambda: len(calls) >= 4)
        await tasks.shutdown()
        return tasks

    with caplog.at_level("ERROR", logger="garage16.background"):
        tasks = _run(go())
    assert len(calls) >= 4 and tasks.cycles["errors"] >= 3 and tasks.cycles["auto_release"] >= 2
    assert "Background task auto_release failed" in caplog.text and "Background task prewarm failed" in caplog.text


def test_a_long_run_sees_stop_at_shutdown_and_shutdown_does_not_hang(monkeypatch):
    _fast(monkeypatch)
    started, ended = threading.Event(), threading.Event()

    def long_run(stop):
        started.set()
        while not stop.is_set():       # a block of laps: checks between two laps
            time.sleep(0.01)
        ended.set()

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=long_run, prewarm=lambda stop: None)
        assert await _until(started.is_set)
        t0 = time.monotonic()
        await tasks.shutdown()
        return time.monotonic() - t0

    took = _run(go())
    assert ended.is_set() and took < 2.0


def test_a_run_that_ignores_stop_is_cancelled_after_the_timeout(monkeypatch, caplog):
    _fast(monkeypatch)
    started, release_it = threading.Event(), threading.Event()

    def stubborn(stop):
        started.set()
        release_it.wait(10)

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=stubborn, prewarm=lambda stop: None)
        assert await _until(started.is_set)
        t0 = time.monotonic()
        with caplog.at_level("WARNING", logger="garage16.background"):
            await tasks.shutdown(timeout=0.2)
        took = time.monotonic() - t0
        release_it.set()        # the thread itself can only end now; asyncio.run waits for it
        return took

    try:
        took = _run(go())
    finally:
        release_it.set()
    assert took < 3.0 and "did not end" in caplog.text


def test_shutdown_during_the_first_wait_and_without_start(monkeypatch):
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_FIRST_S", "30")
    monkeypatch.setenv("GARAGE16_PREWARM_DELAY_S", "30")
    calls = []

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=lambda stop: calls.append(1), prewarm=lambda stop: calls.append(2))
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        await tasks.shutdown()
        idle = background.BackgroundTasks()
        await idle.shutdown()        # never started: no error
        return time.monotonic() - t0

    assert _run(go()) < 1.0 and calls == []


def test_a_zero_interval_runs_the_release_once(monkeypatch):
    _fast(monkeypatch, every="0")
    calls = []

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=lambda stop: calls.append(1), prewarm=lambda stop: None)
        await asyncio.sleep(0.3)
        await tasks.shutdown()

    _run(go())
    assert calls == [1]


# ---------------------------------------------------------------- the real work

def _open_laps(n, age_days=30):
    with SessionLocal() as db:
        d = add_driver(db)
        ids = [add_lap(db, d.id, review_status="held", uploaded_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=age_days),
                       validation={"status": "review", "findings": [{"code": "four_wheels_off", "severity": "review",
                                                                      "source": "surface_type", "at": 500.0, "tier": "heuristic"}]}).id
               for _ in range(n)]
        db.commit()
    return ids


def test_release_cycle_does_nothing_while_off_and_releases_when_on(client):
    ids = _open_laps(5)
    out = background.release_cycle(threading.Event())
    assert out["enabled"] is False and out["released"] == []
    with SessionLocal() as db:
        review.set_auto_settings(db, True, 7)
    out = background.release_cycle(threading.Event())
    assert out["released"] == ids and out["complete"] is True
    with SessionLocal() as db:
        assert {s for (s,) in db.query(Lap.review_status).filter(Lap.id.in_(ids))} == {"cleared"}


def test_the_real_task_releases_in_the_background_inside_the_server(client, monkeypatch):
    """The lifespan starts the loop (switched on here; the suite switches it off otherwise)."""
    _fast(monkeypatch, first="0.05", every="0.1", prewarm="0.05")
    monkeypatch.setenv("GARAGE16_BACKGROUND_TASKS", "1")
    monkeypatch.setattr(background, "prewarm_cycle", lambda stop: None)   # the laps here have no files
    from fastapi.testclient import TestClient

    from server.main import app

    ids = _open_laps(30)
    with SessionLocal() as db:
        review.set_auto_settings(db, True, 7)
    with TestClient(app) as c:
        assert c.get("/health").json()["status"] == "ok"
        end = time.monotonic() + 10
        while time.monotonic() < end:
            with SessionLocal() as db:
                if db.query(Lap).filter(Lap.id.in_(ids), Lap.review_status == "cleared").count() == len(ids):
                    break
            time.sleep(0.05)
        else:
            pytest.fail("the background task did not release the laps")
    with SessionLocal() as db:
        from server.core.models import AuditEvent
        assert db.query(AuditEvent).filter(AuditEvent.kind == "lap.reviewed", AuditEvent.actor == "system").count() == len(ids)


def test_start_and_health_do_not_wait_for_the_warm_up_and_shutdown_ends_it(client, monkeypatch):
    _fast(monkeypatch, first="100", every="100", prewarm="0.01")
    monkeypatch.setenv("GARAGE16_BACKGROUND_TASKS", "1")
    from fastapi.testclient import TestClient

    from server.main import app

    started, stopped = threading.Event(), threading.Event()

    def slow_warm(stop):
        started.set()
        while not stop.is_set():
            time.sleep(0.01)
        stopped.set()

    monkeypatch.setattr(background, "prewarm_cycle", slow_warm)
    t0 = time.monotonic()
    with TestClient(app) as c:
        assert time.monotonic() - t0 < 5.0, "the server is up while the warm-up is still running"
        assert c.get("/health").status_code == 200 and c.get("/health/ready").status_code == 200
        assert started.wait(5)
        assert not stopped.is_set()
    assert stopped.wait(5), "leaving the server ends the warm-up"


def test_the_suite_keeps_the_tasks_off_and_the_default_is_on(client, monkeypatch):
    import os

    assert os.environ["GARAGE16_BACKGROUND_TASKS"] == "0"
    monkeypatch.delenv("GARAGE16_BACKGROUND_TASKS")
    assert background.enabled() is True
