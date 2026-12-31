"""V1.2.1.1: nobody's reference lap can be deleted on the storage page, whatever else the lap is, and what is deleted is exactly what
was shown, or nothing. Database and files are looked at both, on SQLite and (last test) on PostgreSQL."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from server.core.config import settings
from server.core.database import SessionLocal, engine
from server.core.models import AuditEvent, Lap, LapReport, ReferenceLap
from server.laps import storage_use
from server.ops import audit
from server.ops.telemetry_lifecycle import find_orphaned_files
from tests.laps.test_v121_storage import BASE, POSTGRES, ROOT, _delete, _driver, _lap, _left, _preview, garage, me  # noqa: F401

ALL = ["invalid", "not_scored", "counting"]
ADMIN = {"X-Admin-Token": "test-admin-token"}


def _refer(garage, name, who=None):  # noqa: F811
    return garage.client.put("/api/v1/reference-laps", json={"lap_id": garage.ids[name]}, headers=(who or garage.me)["headers"])


def _groups(garage):  # noqa: F811
    return {g["group"]: g["laps"] for g in garage.client.get(BASE, headers=garage.head).json()["groups"]}


def _intact(garage, names):  # noqa: F811
    """These laps, and no others of the fixture, are there: the rows, the files and the figures of the page."""
    assert _left(garage) == set(names)
    assert {name for name, path in garage.files.items() if path.exists()} == set(names)
    usage = garage.client.get(BASE, headers=garage.head).json()
    mine = [garage.files[name] for name in names if name != "rival"]
    assert usage["laps"] == len(mine) == sum(g["laps"] for g in usage["groups"])
    assert usage["used_bytes"] == sum(path.stat().st_size for path in mine) == sum(g["bytes"] for g in usage["groups"])


# ------------------------------------------------------------------------------------------------ reference laps

@pytest.mark.parametrize("name, group", [("slow", "counting"), ("invalid", "invalid"), ("hidden", "invalid"), ("off", "not_scored")])
def test_a_reference_lap_stays_whatever_else_it_is(garage, name, group):  # noqa: F811
    before = _groups(garage)
    assert _refer(garage, name).status_code == 200                       # "kept" was the reference for this car, it is a normal lap again
    after = _groups(garage)
    assert after["reference"] == before["reference"] == 1 and after[group] == before[group] - 1 + (group == "counting")
    choice = dict(groups=ALL)
    assert _delete(garage, _preview(garage, **choice), **choice).status_code == 200
    _intact(garage, {"best", "monza", "held", "pending", "rival", name})
    with SessionLocal() as db:
        assert db.query(ReferenceLap).one().lap_id == garage.ids[name]
    entry = garage.client.get("/api/v1/reference-laps", headers=garage.head).json()["reference_laps"][0]
    assert entry["state"] != "deleted" and entry["lap_id"] == garage.ids[name]


def test_a_best_lap_that_is_a_reference_too_stays_and_is_counted_once(garage):  # noqa: F811
    assert _refer(garage, "best").status_code == 200
    assert (_groups(garage)["best"], _groups(garage)["reference"]) == (2, 0)
    assert _delete(garage, _preview(garage, groups=ALL), groups=ALL).status_code == 200
    _intact(garage, {"best", "monza", "held", "pending", "rival"})


def test_the_reference_of_somebody_else_stays_too(garage):  # noqa: F811
    third = _driver(garage.client, "Third")
    assert _refer(garage, "slow", garage.rival).status_code == _refer(garage, "slow", third).status_code == 200
    assert _groups(garage)["reference"] == 2                             # slow (two drivers) and kept (his own)
    assert _delete(garage, _preview(garage, groups=ALL), groups=ALL).status_code == 200
    _intact(garage, {"best", "monza", "kept", "slow", "held", "pending", "rival"})
    with SessionLocal() as db:
        assert {r.driver_id for r in db.query(ReferenceLap).filter_by(lap_id=garage.ids["slow"])} == {garage.rival["driver_id"], third["driver_id"]}
    # one lets go: the other's still protects it; both: a normal lap
    away = dict(params={"track_name": "Le Mans", "car_model": "499P"})
    for who, there in ((garage.rival, 0), (third, 1)):
        assert garage.client.delete("/api/v1/reference-laps", headers=who["headers"], **away).status_code == 204
        assert _preview(garage, groups=["counting"])["laps"] == there


def test_the_best_confirmed_lap_stays_while_a_faster_one_waits(client, me, tmp_path):  # noqa: F811
    """"pending" counts provisionally: turned down later, it would have left the driver without any lap."""
    with SessionLocal() as db:
        waits = _lap(db, me, tmp_path, 1, lap_time=100.0, review_status="pending").id
        sure = _lap(db, me, tmp_path, 2, lap_time=101.0).id
        _lap(db, me, tmp_path, 4, lap_time=102.0)
        db.commit()
    found = client.post(f"{BASE}/preview", json={"groups": ALL}, headers=me["headers"]).json()
    assert (found["laps"], found["bytes"]) == (1, 4)
    assert client.post(f"{BASE}/delete", json={"groups": ALL, **{k: found[k] for k in ("laps", "up_to_id", "selection")}}, headers=me["headers"]).status_code == 200
    with SessionLocal() as db:
        assert {row[0] for row in db.query(Lap.id)} == {waits, sure}


# ------------------------------------------------------------------------------------------------ the preview is what is deleted

def _change(garage, tmp_path, what):  # noqa: F811
    """Something that happens between looking and deleting."""
    ids = garage.ids
    if what == "a reference":
        assert _refer(garage, "invalid").status_code == 200
        return
    with SessionLocal() as db:
        if what == "became valid":
            db.get(Lap, ids["invalid"]).is_valid = True
        elif what == "became invalid":
            db.get(Lap, ids["slow"]).is_valid = False
        elif what == "same count":                                       # one goes, another one comes: number and highest id fit
            db.get(Lap, ids["invalid"]).is_valid = True
            db.get(Lap, ids["slow"]).is_valid = False
        elif what == "gone":
            Path(db.get(Lap, ids["invalid"]).telemetry_path).unlink()
            db.query(Lap).filter_by(id=ids["invalid"]).delete()
        elif what == "another car":
            db.get(Lap, ids["invalid"]).car_model = "963"
        elif what == "another group":                                    # still deletable, but shown as something else
            db.get(Lap, ids["off"]).review_status = None
        db.commit()


@pytest.mark.parametrize("what", ["became valid", "became invalid", "same count", "a reference", "gone", "another car", "another group"])
def test_a_preview_that_is_no_longer_true_deletes_nothing(garage, tmp_path, what):  # noqa: F811
    choice = dict(groups=ALL if what == "another group" else ["invalid"], track_name="Le Mans", car_model="499P")
    found = _preview(garage, **choice)
    _change(garage, tmp_path, what)
    before = _left(garage)
    answer = _delete(garage, found, **choice)
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "LAPS_CHANGED"
    _intact(garage, before)
    now = _preview(garage, **choice)                                     # looked again: works, and does what it says now
    assert now["selection"] != found["selection"] and _delete(garage, now, **choice).json() == {"laps": now["laps"], "bytes": now["bytes"]}


def test_the_highest_id_the_same_and_the_count_the_same_is_not_enough(garage):  # noqa: F811
    choice = dict(groups=["invalid", "not_scored"])                      # invalid, hidden, off (the highest id of the three)
    found = _preview(garage, **choice)
    with SessionLocal() as db:
        db.get(Lap, garage.ids["invalid"]).is_valid = True
        db.get(Lap, garage.ids["slower"]).is_valid = False
        db.commit()
    now = _preview(garage, **choice)
    assert (now["laps"], now["up_to_id"]) == (found["laps"], found["up_to_id"]) and now["selection"] != found["selection"]
    assert _delete(garage, found, **choice).status_code == 409
    _intact(garage, set(garage.ids))


def test_a_lap_uploaded_since_stays_and_the_rest_goes(garage, tmp_path):  # noqa: F811
    found = _preview(garage, groups=["invalid"])
    with SessionLocal() as db:
        new = _lap(db, garage.me, tmp_path, 10, is_valid=False)
        new_id, new_file = new.id, Path(new.telemetry_path)
        db.commit()
    assert _delete(garage, found, groups=["invalid"]).json() == {"laps": 2, "bytes": 4800}
    assert _left(garage) == set(garage.ids) - {"invalid", "hidden"} and new_file.exists()
    with SessionLocal() as db:
        assert db.get(Lap, new_id) is not None


def test_a_faster_lap_uploaded_since_that_changes_the_choice_is_noticed(garage, tmp_path):  # noqa: F811
    found = _preview(garage, groups=["counting"])
    with SessionLocal() as db:                                           # now "best" is one more of the others
        _lap(db, garage.me, tmp_path, 10, lap_time=190.0)
        db.commit()
    assert _delete(garage, found, groups=["counting"]).status_code == 409
    _intact_ids = _left(garage)
    assert _intact_ids == set(garage.ids) and all(path.exists() for path in garage.files.values())


def test_a_preview_works_once_only_for_its_driver_and_only_for_its_choice(garage, tmp_path):  # noqa: F811
    found = _preview(garage, groups=["invalid"])
    other = garage.client.post(f"{BASE}/delete", json={"groups": ["invalid"], **{k: found[k] for k in ("laps", "up_to_id", "selection")}},
                               headers=garage.rival["headers"])
    assert other.status_code == 409 and "rival" in _left(garage)         # his own invalid lap is not the one of the preview
    assert _delete(garage, found, groups=ALL).status_code == 409         # wider than shown
    assert _delete(garage, {**found, "selection": None}, groups=["invalid"]).status_code == 409         # a page from before the update
    assert _delete(garage, {**found, "selection": "0" * 64}, groups=["invalid"]).status_code == 409
    _intact(garage, set(garage.ids))
    assert _delete(garage, found, groups=["invalid"]).status_code == 200
    again = _delete(garage, found, groups=["invalid"])                   # used up
    assert again.status_code == 409 and _left(garage) == set(garage.ids) - {"invalid", "hidden"}


@pytest.mark.skipif(POSTGRES, reason="opt-in: only SQLite gives an id a second time")
def test_an_id_given_twice_does_not_bring_a_used_preview_back(client, me, tmp_path):  # noqa: F811
    with SessionLocal() as db:
        first = _lap(db, me, tmp_path, 10, is_valid=False, recorded_at=1_700_000_000).id
        db.commit()
    ask = dict(headers=me["headers"])
    found = client.post(f"{BASE}/preview", json={"groups": ["invalid"]}, **ask).json()
    body = {"groups": ["invalid"], **{k: found[k] for k in ("laps", "up_to_id", "selection")}}
    assert client.post(f"{BASE}/delete", json=body, **ask).status_code == 200
    with SessionLocal() as db:
        second = _lap(db, me, tmp_path, 10, is_valid=False, recorded_at=1_700_000_000)
        assert second.id == first
        db.commit()
    assert client.post(f"{BASE}/delete", json=body, **ask).status_code == 409
    with SessionLocal() as db:
        assert db.get(Lap, first) is not None


# ------------------------------------------------------------------------------------------------ all or nothing

def test_an_error_in_the_middle_leaves_every_lap(client, me, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(storage_use, "AT_ONCE", 2)
    monkeypatch.setattr(storage_use, "LOGGED", 2)
    with SessionLocal() as db:
        files = [Path(_lap(db, me, tmp_path, 10, is_valid=False).telemetry_path) for _ in range(7)]
        db.commit()
    told, append = [], storage_use.audit.append

    def fails(*args, **kwargs):
        told.append(1)
        if len(told) == 3:
            raise RuntimeError("the disk is gone")
        return append(*args, **kwargs)
    with SessionLocal() as db:
        found = storage_use.preview(db, me["driver_id"], ["invalid"])
        db.commit()
        with monkeypatch.context() as patched, pytest.raises(RuntimeError):
            patched.setattr(storage_use.audit, "append", fails)
            storage_use.delete_chosen(db, me["driver_id"], ["invalid"], found["selection"], found["up_to_id"])
    with SessionLocal() as db:
        assert db.query(Lap).count() == 7 and all(path.exists() for path in files) and db.query(AuditEvent).filter_by(kind="laps.deleted").count() == 0
        assert storage_use.delete_chosen(db, me["driver_id"], ["invalid"], found["selection"], found["up_to_id"]) == {"laps": 7, "bytes": 70}
    with SessionLocal() as db:
        logged = [detail["laps"] for (detail,) in db.query(AuditEvent.detail).filter_by(kind="laps.deleted").order_by(AuditEvent.id)]
        assert db.query(Lap).count() == 0 and logged == [2, 2, 2, 1] and not any(path.exists() for path in files)
        assert audit.verify_db(db)["ok"]


def test_a_file_that_cannot_be_removed_is_found_by_the_cleanup(client, me, tmp_path, monkeypatch):  # noqa: F811
    from datetime import timedelta

    root = tmp_path / "store"
    root.mkdir()
    monkeypatch.setattr(settings, "telemetry_storage_dir", root)
    with SessionLocal() as db:
        path = Path(_lap(db, me, root, 10, is_valid=False).telemetry_path)
        db.commit()
        found = storage_use.preview(db, me["driver_id"], ["invalid"])
        db.commit()
        with monkeypatch.context() as patched:
            patched.setattr(Path, "unlink", lambda *a, **k: (_ for _ in ()).throw(PermissionError("busy")))
            storage_use.delete_chosen(db, me["driver_id"], ["invalid"], found["selection"], found["up_to_id"])
        assert path.exists() and [o.path for o in find_orphaned_files(db, min_age=timedelta(seconds=-5))] == [path]


def test_the_same_lap_uploaded_again_right_after_the_deletion_keeps_its_file(client, me, tmp_path, monkeypatch):  # noqa: F811
    """A file's name is the hash of its content: the new lap's file takes the place of the old one before that is cleaned up."""
    with SessionLocal() as db:
        path = Path(_lap(db, me, tmp_path, 10, is_valid=False).telemetry_path)
        other = Path(_lap(db, me, tmp_path, 10, is_valid=False).telemetry_path)
        db.commit()
        found = storage_use.preview(db, me["driver_id"], ["invalid"])
        db.commit()
        commit = db.commit

        def then_uploaded():
            commit()
            fresh = tmp_path / "incoming"
            fresh.write_bytes(b"x" * 10)
            fresh.replace(path)
        monkeypatch.setattr(db, "commit", then_uploaded)
        assert storage_use.delete_chosen(db, me["driver_id"], ["invalid"], found["selection"], found["up_to_id"])["laps"] == 2
    assert path.exists() and not other.exists()


# ------------------------------------------------------------------------------------------------ at the same moment

def _at_once(*calls):
    begin, answers = threading.Barrier(len(calls)), [None] * len(calls)

    def run(index, call):
        begin.wait()
        answers[index] = call()
    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    return answers


def test_making_a_reference_while_deleting(garage):  # noqa: F811
    """20 rounds with real requests. Either the lap is gone and nobody refers to it, or it is a reference and there. Never both."""
    outcomes = set()
    for number in range(20):
        with SessionLocal() as db:
            lap = _lap(db, garage.me, garage.files["best"].parent, 10, is_valid=False, track_name=f"T{number}")
            lap_id, path = lap.id, Path(lap.telemetry_path)
            db.commit()
        choice = dict(groups=["invalid"], track_name=f"T{number}")
        found = _preview(garage, **choice)

        def refer(pause=(number % 5) * 0.002, lap_id=lap_id):
            time.sleep(pause)
            return garage.client.put("/api/v1/reference-laps", json={"lap_id": lap_id}, headers=garage.head).status_code
        deleted, referred = _at_once(lambda: _delete(garage, found, **choice).status_code, refer)    # noqa: B023
        with SessionLocal() as db:
            there, points = db.get(Lap, lap_id) is not None, db.query(ReferenceLap).filter_by(track_name=f"T{number}").all()
        assert (deleted, referred) in {(200, 404), (200, 409), (409, 200)}, (deleted, referred)
        assert there is path.exists() is (referred == 200) and [r.lap_id for r in points] == ([lap_id] if there else [])
        outcomes.add(deleted)
    assert outcomes <= {200, 409}


@pytest.mark.skipif(not POSTGRES, reason="opt-in: row locks are only real on PostgreSQL, test_on_postgresql_too runs this there")
@pytest.mark.parametrize("first", ["reference", "deletion"])
def test_whoever_comes_second_waits_and_sees_what_the_first_one_did(garage, monkeypatch, first):  # noqa: F811
    """Not left to chance: the first transaction is open, the second one has to wait for it."""
    from sqlalchemy import text

    lap_id, choice = garage.ids["invalid"], dict(groups=["invalid"])
    found, answers = _preview(garage, **choice), []

    def waiting():
        with engine.connect() as conn:
            for _ in range(200):
                if conn.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar():
                    return True
                time.sleep(0.02)
        return False
    if first == "reference":
        with SessionLocal() as db:
            db.query(ReferenceLap).filter_by(driver_id=garage.me["driver_id"]).update({ReferenceLap.lap_id: lap_id})      # not committed yet
            thread = threading.Thread(target=lambda: answers.append(_delete(garage, found, **choice).status_code))
            thread.start()
            assert waiting()
            db.commit()
        thread.join(30)
        assert answers == [409]
        _intact(garage, set(garage.ids))
        return
    append, held = storage_use.audit.append, []

    def slowly(*args, **kwargs):                                         # the laps are locked and deleted, not committed
        if not held:
            held.append(threading.Thread(target=lambda: answers.append(_refer(garage, "invalid").status_code)))
            held[0].start()
            assert waiting()
        return append(*args, **kwargs)
    monkeypatch.setattr(storage_use.audit, "append", slowly)
    assert _delete(garage, found, **choice).status_code == 200
    held[0].join(30)
    assert answers == [409]                                              # the reference finds no lap any more
    _intact(garage, set(garage.ids) - {"invalid", "hidden"})
    with SessionLocal() as db:
        assert [r.lap_id for r in db.query(ReferenceLap)] == [garage.ids["kept"]]


def test_a_report_whose_lap_goes_right_after_it_was_saved(garage):  # noqa: F811
    """Not left to chance: between the commit and the answer the lap is deleted, and the report with it."""
    from sqlalchemy import event

    lap_id, choice = garage.ids["invalid"], dict(groups=["invalid"])
    found, deleted = _preview(garage, **choice), []

    def then_it_is_deleted(session):
        if not deleted and any(isinstance(one, LapReport) for one in session.identity_map.values()):
            deleted.append(None)                                         # the deletion commits as well
            deleted[0] = _delete(garage, found, **choice).status_code
    event.listen(SessionLocal, "after_commit", then_it_is_deleted)
    try:
        answer = garage.client.post(f"/api/v1/laps/{lap_id}/report", json={"reason": "cut the chicane"}, headers=garage.rival["headers"])
    finally:
        event.remove(SessionLocal, "after_commit", then_it_is_deleted)
    assert deleted == [200] and answer.status_code == 201 and answer.json()["lap_id"] == lap_id
    with SessionLocal() as db:
        assert db.get(Lap, lap_id) is None and db.query(LapReport).count() == 0


def test_reports_and_verdicts_while_deleting(garage):  # noqa: F811
    """A rival reports the lap, an admin judges it, two tabs delete it: no error 500 for the deletion, nothing half done."""
    for number in range(8):
        with SessionLocal() as db:
            lap = _lap(db, garage.me, garage.files["best"].parent, 10, lap_time=400.0 + number, track_name="Le Mans")
            lap_id, path = lap.id, Path(lap.telemetry_path)
            db.commit()
        choice = dict(groups=["counting"], older_than_days=None)
        found = _preview(garage, **choice)
        delete = lambda: _delete(garage, found, **choice).status_code    # noqa: E731, B023
        report = lambda: garage.client.post(f"/api/v1/laps/{lap_id}/report", json={"reason": "cut the chicane"},     # noqa: E731, B023
                                            headers=garage.rival["headers"]).status_code
        a, b, reported = _at_once(delete, delete, report)
        assert sorted((a, b)) in ([200, 409], [409, 409]) and reported in (201, 404, 429), (a, b, reported)
        with SessionLocal() as db:
            there = db.get(Lap, lap_id) is not None
            assert there is path.exists() and (there or db.query(LapReport).filter_by(lap_id=lap_id).count() == 0)


@pytest.mark.skipif(POSTGRES, reason="opt-in: runs on PostgreSQL already")
def test_on_postgresql_too():
    admin_url = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        pytest.skip("set GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL)")
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = f"g16_v1211_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "GARAGE16_DB_URL": make_url(admin_url).set(database=name).render_as_string(hide_password=False)}
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/laps/test_v1211_storage.py", "-k", "not postgresql"],
                              env=env, capture_output=True, text=True, timeout=400, cwd=ROOT)
        assert done.returncode == 0 and " passed" in done.stdout, done.stdout[-3000:] + done.stderr[-1000:]
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
