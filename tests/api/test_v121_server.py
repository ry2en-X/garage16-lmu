"""V1.2.1: the server stays up when more people come than it has connections, wrong input is the caller's mistake, a lap that no
longer counts is nobody's record, and the operator hears about a forgotten client version."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from server.core import database
from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import RecordEvent
from tests.helpers.v106_wp6 import add_driver, add_lap

ROOT = Path(__file__).resolve().parents[2]
POSTGRES = os.environ.get("GARAGE16_DB_URL", "").startswith("postgresql")


# ------------------------------------------------------------------------------------------------ connections

def test_there_are_always_more_connections_than_requests_holding_one(monkeypatch):
    monkeypatch.setattr(settings, "database_url", "postgresql://x/y")
    assert database.request_slots() == settings.db_pool_size + settings.db_max_overflow - database.SPARE_CONNECTIONS
    assert database.request_slots() >= 40, "the 40 worker threads all have to be of use"
    monkeypatch.setattr(settings, "db_pool_size", 1)
    monkeypatch.setattr(settings, "db_max_overflow", 0)
    assert database.request_slots() == 1


def test_a_request_waits_for_its_turn_and_is_told_when_it_takes_too_long(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setattr(database, "request_slots", lambda: 1)
    monkeypatch.setattr(database, "SLOT_WAIT_S", 0.05)

    async def go():
        first = database.get_db()
        assert await first.__anext__() is not None
        with pytest.raises(HTTPException) as busy:                   # nobody finishes: an answer, not a standstill
            await database.get_db().__anext__()
        assert busy.value.status_code == 503 and busy.value.detail["code"] == "BUSY" and busy.value.headers["Retry-After"]
        waiting = asyncio.create_task(database.get_db().__anext__())
        await asyncio.sleep(0.01)
        await first.aclose()
        assert await waiting is not None                             # the place is free again
        broken = database.get_db()
        with pytest.raises(HTTPException):
            await broken.__anext__()
    asyncio.run(go())


def test_an_error_in_the_request_gives_the_place_back(monkeypatch):
    monkeypatch.setattr(database, "request_slots", lambda: 1)
    monkeypatch.setattr(database, "SLOT_WAIT_S", 0.05)

    async def go():
        for _ in range(3):
            session = database.get_db()
            await session.__anext__()
            with pytest.raises(RuntimeError):
                await session.athrow(RuntimeError("the page has a bug"))
    asyncio.run(go())


def _crowd(client, people):
    """Many requests at once, each of which goes through several worker threads and holds a connection."""
    answers, begin = [], threading.Barrier(people)

    def visit(number):
        begin.wait()
        t = time.monotonic()
        code = client.get("/api/v1/public/drivers/1" if number % 2 else "/api/v1/public/activity").status_code
        answers.append((code, time.monotonic() - t))
    threads = [threading.Thread(target=visit, args=(n,)) for n in range(people)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return answers


def test_more_visitors_than_connections(client, monkeypatch):
    """6 connections, 120 visitors at once: until V1.2.0 the server stood still until the pool gave up, and answered 500."""
    from sqlalchemy import create_engine, event

    with SessionLocal() as db:
        driver = add_driver(db)
        for _ in range(20):
            add_lap(db, driver.id)
        db.commit()
    url = database.engine.url
    small = create_engine(url, pool_size=6, max_overflow=0, pool_timeout=3, connect_args={} if POSTGRES else {"check_same_thread": False})
    event.listen(small, "before_cursor_execute", lambda *_: time.sleep(0.004))
    monkeypatch.setattr(database, "request_slots", lambda: 6)
    SessionLocal.configure(bind=small)
    try:
        answers = _crowd(client, 120)
    finally:
        SessionLocal.configure(bind=database.engine)
        small.dispose()
    assert {code for code, _ in answers} <= {200, 429}, answers
    assert sum(code == 200 for code, _ in answers) > 20 and max(seconds for _, seconds in answers) < 20


# ------------------------------------------------------------------------------------------------ input

@pytest.mark.parametrize("path", ["/api/v1/public/drivers/99999999999999999999", "/api/v1/public/drivers/99999999999",
                                  "/api/v1/public/leaderboards/class/%00/x", "/api/v1/public/circuits/Le%20Mans?x=%00"])
def test_a_number_too_large_or_a_nul_is_the_callers_mistake(client, path):
    assert client.get(path).status_code in (404, 422)


def test_a_nul_in_a_body_is_no_error_of_the_server(client):
    me = client.post("/api/v1/accounts/register", params={"display_name": "Me"}).json()
    answer = client.post("/api/v1/accounts/me/storage/preview", json={"groups": ["invalid"], "track_name": "a\x00b"},
                         headers={"Authorization": f"Bearer {me['auth_token']}"})
    assert answer.status_code in (200, 422)                          # SQLite finds nothing, PostgreSQL cannot look for it


def test_another_value_error_stays_an_error_of_the_server():
    from server.main import _null_character

    with pytest.raises(ValueError, match="a real bug"):
        asyncio.run(_null_character(None, ValueError("a real bug")))


# ------------------------------------------------------------------------------------------------ the profile

def test_a_lap_that_no_longer_counts_leaves_the_public_profile(client):
    with SessionLocal() as db:
        driver = add_driver(db)
        lap = add_lap(db, driver.id, lap_time=201.234)
        db.add(RecordEvent(lap_id=lap.id, driver_id=driver.id, record_type="PR", track_name="Le Mans", car_name="499P #1", lap_time=201.234,
                           created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.commit()
        driver_id, lap_id = driver.id, lap.id
    path = f"/api/v1/public/drivers/{driver_id}"
    assert "201.234" in client.get(path).text
    answer = client.patch(f"/api/v1/admin/laps/{lap_id}/invalidate", json={"reason": "cut"}, headers={"X-Admin-Token": "test-admin-token"})
    assert answer.status_code == 200, answer.text
    assert "201.234" not in client.get(path).text


# ------------------------------------------------------------------------------------------------ the client version

@pytest.mark.parametrize("value, source, problem", [("", "server", None), ("0.9.0", "setting", "old"), ("1.1.1.1", "setting", "old"),
                                                    ("new", "setting", "unreadable"), ("99.0.0", "setting", None)])
def test_a_forgotten_client_version_is_said(client, monkeypatch, caplog, value, source, problem):
    from fastapi.testclient import TestClient

    from server.core.versioning import LATEST_CLIENT_VERSION
    from server.main import app
    from server.ops import client_releases as cr

    monkeypatch.setenv("GARAGE16_LATEST_CLIENT_VERSION", value)
    monkeypatch.setattr(settings, "latest_client_version", value or LATEST_CLIENT_VERSION)
    assert (cr.source(), cr.override_problem()) == (source, problem)
    listed = client.get("/api/v1/admin/client-versions", headers={"X-Admin-Token": "test-admin-token"})
    assert listed.status_code == 200, listed.text
    assert (listed.json()["latest_client_source"], listed.json()["latest_client_problem"]) == (source, problem)
    assert client.get("/health").json()["latest_client_version"] == (value or LATEST_CLIENT_VERSION), "the setting wins all the same"
    caplog.clear()
    with TestClient(app):
        assert ("GARAGE16_LATEST_CLIENT_VERSION" in caplog.text) is (problem is not None)


def test_a_newer_release_on_github_is_named_as_such(monkeypatch):
    from server.ops import client_releases as cr

    monkeypatch.delenv("GARAGE16_LATEST_CLIENT_VERSION", raising=False)
    monkeypatch.setattr(settings, "latest_client_version", settings.latest_client_version)
    cr.use("99.1.0")
    assert cr.source() == "github" and cr.override_problem() is None


@pytest.mark.skipif(POSTGRES, reason="opt-in: runs on PostgreSQL already")
def test_on_postgresql_too():
    admin_url = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        pytest.skip("set GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL)")
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = f"g16_v121_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "GARAGE16_DB_URL": make_url(admin_url).set(database=name).render_as_string(hide_password=False)}
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/api/test_v121_server.py",
                               "tests/leaderboard/test_v121_best_laps.py", "-k", "not postgresql"],
                              env=env, capture_output=True, text=True, timeout=300, cwd=ROOT)
        assert done.returncode == 0 and " passed" in done.stdout, done.stdout[-3000:] + done.stderr[-1000:]
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
