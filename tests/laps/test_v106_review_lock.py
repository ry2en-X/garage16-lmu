"""V1.0.6 WP-11 (A6) — an admin's decision locks the lap row first, like the automatic release does.

Without the lock the admin read the lap as "held", the automatic release cleared it (with its record events) before
the admin's write, and the admin's "clear" then created the record events a second time (4 instead of 2); an
"invalidate" kept the events of the release. With the lock the admin's decision waits for the release and sees
"cleared". SQLite has no row locks: there the test checks that the lock is asked for; on PostgreSQL it runs the race."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.orm import Query

from server.core.database import SessionLocal
from server.core.models import AuditEvent, Lap
from server.laps import review
from tests.helpers.v093 import register

ROOT = Path(__file__).resolve().parents[2]
ADMIN = {"X-Admin-Token": "test-admin-token"}
POSTGRES = os.environ.get("GARAGE16_DB_URL", "").startswith("postgres")


def _held(driver_id, n=1):
    ids = []
    with SessionLocal() as db:
        for i in range(n):
            lap = Lap(driver_id=driver_id, track_name="Lock Ring", car_name="c", car_model="c", session_type=10, lap_number=i + 1,
                      lap_time=100.0 + i, sector_times=[33.0, 33.0, 34.0], is_valid=True, started_at=0.0,
                      recorded_at=1_765_000_000 + i * 100, telemetry_hash=f"lock{driver_id}-{i}-{time.time_ns()}",
                      telemetry_path="x", review_status="held",
                      uploaded_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30),
                      validation={"findings": [{"code": "four_wheels_off", "severity": "review", "at": 100}]})
            db.add(lap)
            db.flush()
            ids.append(lap.id)
        db.commit()
    return ids


@pytest.fixture
def lock_spy(monkeypatch):
    calls = []
    real = Query.with_for_update

    def spy(self, *a, **kw):
        calls.append(1)
        return real(self, *a, **kw)

    monkeypatch.setattr(Query, "with_for_update", spy)
    return calls


def test_a_single_decision_and_a_batch_lock_the_rows(client, lock_spy):
    me = register(client, "Lock Spy")
    a, b = _held(me["driver_id"], 2)
    assert client.post(f"/admin/laps/{a}/review", json={"decision": "clear"}, headers=ADMIN).status_code == 200
    assert lock_spy, "the single decision locks the row"
    lock_spy.clear()
    assert client.post("/admin/review/batch", json={"lap_ids": [b], "decision": "invalidate"}, headers=ADMIN).status_code == 200
    assert lock_spy, "the batch locks its rows"


def _the_race(client, how):
    me = register(client, "Lock Race " + how)
    lap_id = _held(me["driver_id"])[0]
    release = SessionLocal()
    lap = release.query(Lap).filter(Lap.id == lap_id).with_for_update().one()   # the automatic release holds the row ...
    review.apply_review(release, lap, "clear", "auto", actor="system")
    release.flush()
    out = {}

    def admin():
        if how == "single":
            out["r"] = client.post(f"/admin/laps/{lap_id}/review", json={"decision": "clear"}, headers=ADMIN).json()
        else:
            out["r"] = client.post("/admin/review/batch", json={"lap_ids": [lap_id], "decision": "clear"}, headers=ADMIN).json()

    thread = threading.Thread(target=admin)
    thread.start()
    time.sleep(0.7)
    assert thread.is_alive(), "the admin's decision waits for the row"
    release.commit()
    release.close()
    thread.join(20)
    with SessionLocal() as db:
        events = [e.detail for e in db.query(AuditEvent).filter(AuditEvent.lap_id == lap_id, AuditEvent.kind == "lap.reviewed")
                  .order_by(AuditEvent.id)]
    if how == "single":
        assert events[-1]["previous"] == "cleared", "the admin saw the release's decision, not the stale 'held'"
    else:
        assert out["r"]["skipped"] == [{"lap_id": lap_id, "reason": "not_open"}]


def _in_a_postgres_of_its_own(how):
    """The suite runs on SQLite, which has no row locks. With GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL — the
    release run sets it) the very same race runs in a child pytest on a database made for this test alone and removed
    afterwards, so the check is never skipped. Without that URL it cannot run: skipped (a failure under strict mode)."""
    admin_url = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        pytest.skip("row locks exist on PostgreSQL only — set GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL)")
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = f"g16lock_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    own_url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "GARAGE16_DB_URL": own_url}
        env.pop("GARAGE16_UPDATE_OPENAPI", None)
        done = subprocess.run([sys.executable, "-m", "pytest", f"{__file__}::test_the_admin_waits_for_a_release_in_progress_and_sees_its_result[{how}]",
                               "-q", "-p", "no:cacheprovider", "-x"], env=env, capture_output=True, text=True, timeout=300, cwd=ROOT)
        assert done.returncode == 0 and " passed" in done.stdout, done.stdout[-3000:] + done.stderr[-1000:]
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.mark.parametrize("how", ["single", "batch"])
def test_the_admin_waits_for_a_release_in_progress_and_sees_its_result(request, how):
    if POSTGRES:
        _the_race(request.getfixturevalue("client"), how)         # the whole suite runs on PostgreSQL (scripts/dev/test_against_postgres.sh)
    else:
        _in_a_postgres_of_its_own(how)
