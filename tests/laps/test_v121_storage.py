"""V1.2.1: what a driver's laps take up, and deleting them: only what the preview named, never a best, a reference or a
waiting lap, never somebody else's, and nothing left behind in the database or on the disk."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import AuditEvent, Lap, LapReport, RecordEvent, ReferenceLap
from server.laps import storage_use
from tests.helpers.v106_wp6 import add_lap

ROOT = Path(__file__).resolve().parents[2]
BASE = "/api/v1/accounts/me/storage"
POSTGRES = os.environ.get("GARAGE16_DB_URL", "").startswith("postgresql")
NOW = 1_700_000_000


@pytest.fixture
def me(client):
    return _driver(client, "Me")


def _driver(client, name):
    account = client.post("/api/v1/accounts/register", params={"display_name": name}).json()
    account["headers"] = {"Authorization": f"Bearer {account['auth_token']}"}
    return account


def _lap(db, driver, folder, size=1000, *, known=True, **fields):
    path = folder / f"{uuid.uuid4().hex}.parquet"
    path.write_bytes(b"x" * size)
    return add_lap(db, driver["driver_id"], telemetry_path=str(path), telemetry_bytes=size if known else None, **fields)


@pytest.fixture
def garage(client, me, tmp_path):
    """One driver with laps of every kind, and a rival. Ids by name."""
    rival = _driver(client, "Rival")
    ids, files = {}, {}
    with SessionLocal() as db:
        for name, size, fields in (
                ("best", 100, dict(lap_time=200.0)), ("slow", 200, dict(lap_time=205.0)), ("slower", 400, dict(lap_time=206.0, recorded_at=NOW - 100 * 86400)),
                ("kept", 800, dict(lap_time=207.0)), ("invalid", 1600, dict(lap_time=199.0, is_valid=False)),
                ("hidden", 3200, dict(lap_time=198.0, review_status="quarantined", is_valid=False)),
                ("off", 6400, dict(lap_time=204.0, review_status="not_scored")), ("held", 12800, dict(lap_time=197.0, review_status="held")),
                ("pending", 25600, dict(lap_time=196.0, review_status="pending", is_valid=False)),
                ("monza", 51200, dict(lap_time=95.0, track_name="Monza", car_model="963"))):
            lap = _lap(db, me, tmp_path, size, **fields)
            ids[name], files[name] = lap.id, Path(lap.telemetry_path)
        lap = _lap(db, rival, tmp_path, 7, lap_time=300.0, is_valid=False)
        ids["rival"], files["rival"] = lap.id, Path(lap.telemetry_path)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(ReferenceLap(driver_id=me["driver_id"], track_name="Le Mans", car_model="499P", lap_id=ids["kept"], updated_at=now))
        db.commit()
    return type("Garage", (), dict(ids=ids, files=files, me=me, rival=rival, client=client, head=me["headers"]))


def _left(garage):
    with SessionLocal() as db:
        there = {row[0] for row in db.query(Lap.id)}
    return {name for name, lap_id in garage.ids.items() if lap_id in there}


def _preview(garage, **choice):
    answer = garage.client.post(f"{BASE}/preview", json=choice, headers=garage.head)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _delete(garage, found, **choice):
    return garage.client.post(f"{BASE}/delete", json={**choice, "laps": found["laps"], "up_to_id": found["up_to_id"]}, headers=garage.head)


def test_the_overview_adds_up_and_names_every_lap_once(garage):
    usage = garage.client.get(BASE, headers=garage.head).json()
    groups = {g["group"]: (g["laps"], g["bytes"]) for g in usage["groups"]}
    assert groups == {"best": (2, 51300), "reference": (1, 800), "counting": (2, 600), "not_scored": (1, 6400), "review": (2, 38400), "invalid": (2, 4800)}
    mine = sum(path.stat().st_size for name, path in garage.files.items() if name != "rival")
    assert usage["used_bytes"] == mine == sum(t["bytes"] for t in usage["tracks"]) and usage["laps"] == 10
    assert usage["limit_bytes"] == int(settings.driver_quota_gb * 1024 ** 3)
    assert [(t["track_name"], t["laps"]) for t in usage["tracks"]] == [("Monza", 1), ("Le Mans", 9)]      # the largest first


def test_laps_without_a_known_size_are_measured(client, me, tmp_path, monkeypatch):
    """From before V0.9.9: no number in the database. The file says it, a missing one takes nothing."""
    with SessionLocal() as db:
        _lap(db, me, tmp_path, 500, known=False, is_valid=False)
        gone = _lap(db, me, tmp_path, 900, known=False, is_valid=False)
        Path(gone.telemetry_path).unlink()
        db.commit()
    monkeypatch.setattr(settings, "driver_quota_gb", 0)
    usage = client.get(BASE, headers=me["headers"]).json()
    assert usage["used_bytes"] == 500 and usage["limit_bytes"] is None
    found = client.post(f"{BASE}/preview", json={"groups": ["invalid"]}, headers=me["headers"]).json()
    assert (found["laps"], found["bytes"]) == (2, 500)
    done = client.post(f"{BASE}/delete", json={"groups": ["invalid"], "laps": 2, "up_to_id": found["up_to_id"]}, headers=me["headers"])
    assert done.json() == {"laps": 2, "bytes": 500}


def test_a_preview_changes_nothing_and_the_deletion_does_exactly_that(garage):
    found = _preview(garage, groups=["invalid"])
    assert (found["laps"], found["bytes"]) == (2, 4800) and len(_left(garage)) == 11
    answer = _delete(garage, found, groups=["invalid"])
    assert answer.status_code == 200 and answer.json() == {"laps": 2, "bytes": 4800}
    assert _left(garage) == set(garage.ids) - {"invalid", "hidden"}
    assert {name for name, path in garage.files.items() if path.exists()} == _left(garage)


def test_everything_at_once_leaves_bests_references_waiting_and_the_rival(garage):
    choice = dict(groups=["invalid", "not_scored", "counting"])
    assert _delete(garage, _preview(garage, **choice), **choice).json()["laps"] == 5
    assert _left(garage) == {"best", "monza", "kept", "held", "pending", "rival"}
    usage = garage.client.get(BASE, headers=garage.head).json()
    assert usage["used_bytes"] == sum(path.stat().st_size for name, path in garage.files.items() if name != "rival" and path.exists())


def test_track_car_and_age_narrow_the_choice(garage):
    everything = ["invalid", "not_scored", "counting"]
    assert _preview(garage, groups=everything, track_name="Monza")["laps"] == 0           # its only lap is the best
    assert _preview(garage, groups=everything, track_name="Le Mans", car_model="963")["laps"] == 0
    assert _preview(garage, groups=everything, track_name="Le Mans", car_model="499P")["laps"] == 5
    with SessionLocal() as db:
        count = lambda days: storage_use.preview(db, garage.me["driver_id"], everything, older_than_days=days, now=NOW + 3600)["laps"]   # noqa: E731
        assert (count(90), count(365), count(None)) == (1, 0, 5)


def test_groups_that_always_stay_cannot_be_asked_for(garage):
    for group in ("best", "reference", "review", "all"):
        assert garage.client.post(f"{BASE}/preview", json={"groups": [group]}, headers=garage.head).status_code == 422
    assert garage.client.post(f"{BASE}/delete", json={"groups": ["invalid"]}, headers=garage.head).status_code == 422     # without a preview
    with SessionLocal() as db:
        assert storage_use.preview(db, garage.me["driver_id"], ["best", "reference", "review"])["laps"] == 0


def test_when_the_laps_changed_since_the_preview_nothing_is_deleted(garage, tmp_path):
    found = _preview(garage, groups=["invalid"])
    with SessionLocal() as db:                       # judged meanwhile
        db.get(Lap, garage.ids["invalid"]).is_valid = True
        db.commit()
    answer = _delete(garage, found, groups=["invalid"])
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "LAPS_CHANGED" and len(_left(garage)) == 11
    found = _preview(garage, groups=["invalid"])
    with SessionLocal() as db:                       # a lap that came later is not part of what was shown and stays
        new = _lap(db, garage.me, tmp_path, 10, is_valid=False).id
        db.commit()
    assert _delete(garage, found, groups=["invalid"]).json()["laps"] == 1
    with SessionLocal() as db:
        assert db.get(Lap, new) is not None


def test_what_points_at_a_lap_goes_with_it(garage):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    slow, rival = garage.ids["slow"], garage.rival["driver_id"]
    with SessionLocal() as db:
        db.add(RecordEvent(lap_id=slow, driver_id=garage.me["driver_id"], record_type="PR", track_name="Le Mans", car_name="499P #1", lap_time=205.0))
        db.add(LapReport(lap_id=slow, reported_by_driver_id=rival, reason="other", created_at=now))
        db.add(ReferenceLap(driver_id=rival, track_name="Le Mans", car_model="499P", lap_id=slow, updated_at=now))
        db.commit()
    choice = dict(groups=["counting"])
    assert _delete(garage, _preview(garage, **choice), **choice).json()["laps"] == 2
    with SessionLocal() as db:
        assert db.query(RecordEvent).filter_by(lap_id=slow).count() == db.query(LapReport).filter_by(lap_id=slow).count() == 0
        assert db.query(ReferenceLap).filter_by(driver_id=rival).one().lap_id is None            # the rival's page can say so
        entry = db.query(AuditEvent).filter_by(kind="laps.deleted").one()
        assert sorted(entry.detail["lap_ids"]) == sorted([slow, garage.ids["slower"]]) and "driver" not in str(entry.detail)


def test_during_a_backup_nothing_is_deleted(garage, monkeypatch):
    from contextlib import contextmanager

    from server.ops.write_lock import MaintenanceActive

    @contextmanager
    def busy(*_args, **_kwargs):
        raise MaintenanceActive()
        yield
    found = _preview(garage, groups=["invalid"])
    monkeypatch.setattr(storage_use, "writing", busy)
    answer = _delete(garage, found, groups=["invalid"])
    assert answer.status_code == 503 and answer.json()["detail"]["code"] == "MAINTENANCE" and answer.headers["Retry-After"]
    assert len(_left(garage)) == 11 and all(path.exists() for path in garage.files.values())


def test_an_error_in_the_middle_leaves_whole_laps_only(client, me, tmp_path, monkeypatch):
    monkeypatch.setattr(storage_use, "BLOCK", 2)
    with SessionLocal() as db:
        laps = [(lap.id, Path(lap.telemetry_path)) for lap in [_lap(db, me, tmp_path, 10, is_valid=False) for _ in range(5)]]
        db.commit()
    told, append = [], storage_use.audit.append

    def fails(*args, **kwargs):
        told.append(1)
        if len(told) == 2:
            raise RuntimeError("the disk is gone")
        return append(*args, **kwargs)
    monkeypatch.setattr(storage_use.audit, "append", fails)
    with SessionLocal() as db, pytest.raises(RuntimeError):
        storage_use.delete_laps(db, me["driver_id"], [lap_id for lap_id, _ in laps])
    with SessionLocal() as db:
        for number, (lap_id, path) in enumerate(laps):
            assert (db.get(Lap, lap_id) is not None) is path.exists() is (number >= 2)
        assert storage_use.delete_laps(db, me["driver_id"], [lap_id for lap_id, _ in laps])["laps"] == 3        # again: the rest


def test_nobody_deletes_the_laps_of_others_and_nobody_without_a_sign_in(garage):
    with SessionLocal() as db:
        assert storage_use.delete_laps(db, garage.me["driver_id"], [garage.ids["rival"]]) == {"laps": 0, "bytes": 0}
    for method, path in (("get", BASE), ("post", f"{BASE}/preview"), ("post", f"{BASE}/delete")):
        assert getattr(garage.client, method)(path, **({"json": {"groups": ["invalid"]}} if method == "post" else {})).status_code == 401
    assert "rival" in _left(garage)


def test_two_deletions_at_the_same_moment(client, me, tmp_path, monkeypatch):
    """Two tabs, the same choice: every lap goes once, no error 500."""
    monkeypatch.setattr(storage_use, "BLOCK", 5)
    append = storage_use.audit.append
    monkeypatch.setattr(storage_use.audit, "append", lambda *a, **k: (time.sleep(0.02), append(*a, **k)))       # both are in the middle of it
    with SessionLocal() as db:
        for _ in range(40):
            _lap(db, me, tmp_path, 10, is_valid=False)
        db.commit()
    found = client.post(f"{BASE}/preview", json={"groups": ["invalid"]}, headers=me["headers"]).json()
    answers = []

    def go():
        answers.append(client.post(f"{BASE}/delete", json={"groups": ["invalid"], "laps": 40, "up_to_id": found["up_to_id"]}, headers=me["headers"]))
    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert {a.status_code for a in answers} <= {200, 409}
    assert sum(a.json()["laps"] for a in answers if a.status_code == 200) == 40 and not list(tmp_path.glob("*.parquet"))
    with SessionLocal() as db:
        told = [lap_id for (detail,) in db.query(AuditEvent.detail).filter_by(kind="laps.deleted") for lap_id in detail["lap_ids"]]
    assert len(told) == len(set(told)) == 40, "the log names every lap once"


@pytest.mark.skipif(POSTGRES, reason="opt-in: runs on PostgreSQL already")
def test_on_postgresql_too():
    """Foreign keys and row locks are only real there."""
    admin_url = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        pytest.skip("set GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL)")
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = f"g16_storage_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "GARAGE16_DB_URL": make_url(admin_url).set(database=name).render_as_string(hide_password=False)}
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/laps/test_v121_storage.py", "-k", "not postgresql"],
                              env=env, capture_output=True, text=True, timeout=300, cwd=ROOT)
        assert done.returncode == 0 and " passed" in done.stdout, done.stdout[-3000:] + done.stderr[-1000:]
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
