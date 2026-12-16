"""V1.0.6 WP-2: the admin sees which client version each driver (and each connected PC) uploads with."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from server.accounts import client_versions as cv
from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import DeviceToken, Driver, Lap, UploadEvent
from server.core.security import hash_token
from tests.ops.test_admin_backend import ADMIN_HEADERS, _register, _upload_lap

NOW = datetime(2026, 12, 1, 12, 0, 0)


@pytest.fixture()
def levels(monkeypatch):
    monkeypatch.setattr(settings, "latest_client_version", "1.0.10")
    monkeypatch.setattr(settings, "min_client_version", "1.0.2")


def test_versions_compare_numerically_and_garbage_is_unknown(levels):
    assert cv.classify("1.0.10", "1.0.10", "1.0.2") == cv.CURRENT
    assert cv.classify("1.0.9", "1.0.10", "1.0.2") == cv.BEHIND      # 1.0.9 < 1.0.10, not as text
    assert cv.classify("1.0.1", "1.0.10", "1.0.2") == cv.BELOW_MIN
    assert cv.classify("2.0", "1.0.10", "1.0.2") == cv.CURRENT
    for bad in (None, "", "abc", "1.0.x", "1.0.5-beta", 5, "1" * 40):
        assert cv.classify(bad, "1.0.10", "1.0.2") == cv.UNKNOWN
    assert cv.clean_version(" 1.0.5 ") == "1.0.5"


def _driver(db, name):
    d = Driver(display_name=name, token_hash=hash_token(name), client_secret="x")
    db.add(d)
    db.flush()
    return d


def _lap(db, driver, version, at):
    db.add(Lap(driver_id=driver.id, track_name="T", car_name="C", car_class="GT3", session_type=10, sector_times=[1, 2, 3], is_valid=True, started_at=0.0, recorded_at=1, sample_count=10, lap_number=1, lap_time=90.0,
               client_version=version, uploaded_at=at, telemetry_path="x", telemetry_hash=f"h{driver.id}{at}"))


def test_overview_and_lockout_numbers(client, levels):
    with SessionLocal() as db:
        a, b, c, d, e = (_driver(db, n) for n in "ABCDE")
        _lap(db, a, "1.0.10", NOW)                       # current
        _lap(db, b, "1.0.9", NOW)                        # behind
        _lap(db, c, "1.0.1", NOW - timedelta(days=2))    # below minimum (laps)
        db.add(UploadEvent(driver_id=c.id, outcome="rejected", status_code=426, client_version="1.0.1",
                           created_at=NOW))              # newer than the lap
        db.add(DeviceToken(driver_id=d.id, token_hash="t1", name="RIG", client_version="1.0.9", last_upload_at=NOW,
                           last_used_at=NOW))
        db.add(DeviceToken(driver_id=d.id, token_hash="t2", name="OLD", client_version="1.0.0", last_upload_at=NOW,
                           revoked_at=NOW))
        _lap(db, e, "garbage", NOW)                      # unknown
        db.commit()
        ids = [a.id, b.id, c.id, d.id, e.id]
        with_ids = cv.overview(db, ids)
        summary = cv.lockout_summary(db)
    assert [with_ids[i]["version_status"] for i in ids] == ["current", "behind", "below_min", "behind", "unknown"]
    assert with_ids[ids[3]]["devices"] == [{"name": "RIG", "client_version": "1.0.9", "last_upload_at": NOW.isoformat(),
                                            "last_used_at": NOW.isoformat(), "version_status": "behind"}]   # revoked PC hidden
    # V1.0.6 WP-11 (A8): the version of the newest attempt (rejected), but the time of the last upload that arrived
    assert with_ids[ids[2]]["client_version"] == "1.0.1"
    assert with_ids[ids[2]]["last_upload_at"] == (NOW - timedelta(days=2)).isoformat()
    assert summary["drivers_total"] == 5 and summary["drivers_known"] == 4 and summary["drivers_unknown"] == 1
    assert summary["locked_out_by_current_minimum"] == 1          # 1.0.1 < 1.0.2
    assert summary["locked_out_by_latest_as_minimum"] == 3        # 1.0.9, 1.0.1, 1.0.9
    assert summary["behind_latest"] == 2
    assert cv.overview(SessionLocal(), []) == {}


def test_admin_driver_list_shows_versions_filter_and_summary(client, levels):
    with SessionLocal() as db:
        a, b = _driver(db, "Neu"), _driver(db, "Alt")
        _lap(db, a, "1.0.10", NOW)
        _lap(db, b, "1.0.1", NOW)
        db.add(DeviceToken(driver_id=b.id, token_hash="tb", name="Laptop", client_version="1.0.1", last_upload_at=NOW))
        db.commit()
    rows = {r["display_name"]: r for r in client.get("/admin/drivers", headers=ADMIN_HEADERS).json()}
    assert rows["Neu"]["version_status"] == "current" and rows["Neu"]["devices"] == []
    assert rows["Alt"]["version_status"] == "below_min" and rows["Alt"]["devices"][0]["name"] == "Laptop"
    only = client.get("/admin/drivers", params={"outdated": "true"}, headers=ADMIN_HEADERS).json()
    assert [r["display_name"] for r in only] == ["Alt"]
    none_left = client.get("/admin/drivers", params={"outdated": "true", "search": "neu"}, headers=ADMIN_HEADERS).json()
    assert none_left == []
    s = client.get("/admin/client-versions", headers=ADMIN_HEADERS).json()
    assert s["min_client_version"] == "1.0.2" and s["locked_out_by_latest_as_minimum"] == 1
    assert client.get("/admin/client-versions").status_code == 403


def test_query_count_does_not_grow_with_the_drivers(client, levels):
    from sqlalchemy import event

    from server.core.database import engine

    def count_for(n):
        with SessionLocal() as db:
            for i in range(n):
                d = _driver(db, f"D{n}-{i}")
                _lap(db, d, "1.0.9", NOW)
                db.add(DeviceToken(driver_id=d.id, token_hash=f"tok{n}-{i}", name="PC", client_version="1.0.9", last_upload_at=NOW))
            db.commit()
        seen = []
        hook = lambda *a: seen.append(1)  # noqa: E731
        event.listen(engine, "before_cursor_execute", hook)
        try:
            assert client.get("/admin/drivers", params={"limit": 200}, headers=ADMIN_HEADERS).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", hook)
        return len(seen)

    few = count_for(2)
    many = count_for(15)
    assert many == few


def _device_upload(client, monkeypatch, version, token_name="rig"):
    """An upload signed in with a PC's own token (not the old per-driver token)."""
    import client.uploader.uploader as up

    account = _register(client, "Pilot")
    with SessionLocal() as db:
        dev = DeviceToken(driver_id=account["driver_id"] if "driver_id" in account else
                          db.query(Driver).one().id, token_hash=hash_token("dev-" + token_name), name="RIG")
        db.add(dev)
        db.commit()
        dev_id = dev.id
    monkeypatch.setattr(up, "CLIENT_VERSION", version)
    resp_account = {**account, "auth_token": "dev-" + token_name}
    return dev_id, resp_account


def test_upload_records_the_version_on_the_pcs_token(client, monkeypatch):
    dev_id, acct = _device_upload(client, monkeypatch, "1.0.4")
    _upload_lap(client, acct)
    with SessionLocal() as db:
        dev = db.get(DeviceToken, dev_id)
        assert dev.client_version == "1.0.4" and dev.last_upload_at is not None


def test_upload_with_the_old_driver_token_touches_no_device(client, monkeypatch):
    import client.uploader.uploader as up

    monkeypatch.setattr(up, "CLIENT_VERSION", "1.0.4")
    account = _register(client, "Alt")
    _upload_lap(client, account)
    with SessionLocal() as db:
        assert db.query(DeviceToken).count() == 0
        assert db.query(Lap).one().client_version == "1.0.4"   # the driver-level value is still there


def test_a_failure_while_storing_the_version_never_fails_the_upload(client, monkeypatch):
    dev_id, acct = _device_upload(client, monkeypatch, "1.0.4")

    class Boom:
        def __enter__(self):
            raise RuntimeError("database busy")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(cv, "SessionLocal", lambda: Boom())
    assert _upload_lap(client, acct)["status"] == "ok"        # _upload_lap asserts HTTP 200


def test_remember_ignores_invalid_versions_missing_devices_and_cuts_length(client):
    with SessionLocal() as db:
        d = _driver(db, "X")
        dev = DeviceToken(driver_id=d.id, token_hash="tx", name="PC", client_version="1.0.0")
        db.add(dev)
        db.commit()
        dev_id = dev.id
    cv.remember_device_version(None, "1.0.5", uploaded=True)
    cv.remember_device_version(99999, "1.0.5", uploaded=True)
    cv.remember_device_version(dev_id, "not a version", uploaded=True)
    cv.remember_device_version(dev_id, "9" * 40, uploaded=True)
    with SessionLocal() as db:
        got = db.get(DeviceToken, dev_id)
        assert got.client_version == "1.0.0" and got.last_upload_at is None
    cv.remember_device_version(dev_id, "1.0.7", uploaded=False)    # a rejected attempt: version only
    with SessionLocal() as db:
        got = db.get(DeviceToken, dev_id)
        assert got.client_version == "1.0.7" and got.last_upload_at is None


def test_the_data_export_carries_the_new_device_fields(client, monkeypatch):
    dev_id, acct = _device_upload(client, monkeypatch, "1.0.4")
    _upload_lap(client, acct)
    export = client.get("/accounts/me/export", headers={"Authorization": f"Bearer {acct['auth_token']}"})
    assert export.status_code == 200, export.text
    dev = export.json()["devices"][0]
    assert dev["client_version"] == "1.0.4" and dev["last_upload_at"]
