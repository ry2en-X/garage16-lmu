"""V1.0.6 WP-11 (A7, A8) — the admin's version figures.

A7: a driver with PC 1 on 1.0.10 and PC 2 on 1.0.4 is not "current": the filter "only outdated" and the lock-out
numbers count the driver when ANY of the connected PCs is below the line.
A8: "Last upload" is the time of an upload that arrived (accepted or duplicate), not of a rejected attempt; the
version of the newest attempt still counts."""
from __future__ import annotations

from datetime import timedelta

import pytest

from server.accounts import client_versions as cv
from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import DeviceToken, UploadEvent
from tests.accounts.test_v106_client_versions import NOW, _driver, _lap
from tests.ops.test_admin_backend import ADMIN_HEADERS


@pytest.fixture()
def levels(monkeypatch):
    monkeypatch.setattr(settings, "latest_client_version", "1.0.10")
    monkeypatch.setattr(settings, "min_client_version", "1.0.5")


def test_one_old_pc_makes_the_driver_outdated_in_filter_and_numbers(client, levels):
    with SessionLocal() as db:
        mixed, fine = _driver(db, "Two PCs"), _driver(db, "One PC")
        _lap(db, mixed, "1.0.10", NOW)   # the PC that uploaded last is current ...
        db.add(DeviceToken(driver_id=mixed.id, token_hash="m1", name="RIG", client_version="1.0.10", last_upload_at=NOW))
        db.add(DeviceToken(driver_id=mixed.id, token_hash="m2", name="LAPTOP", client_version="1.0.4",
                           last_upload_at=NOW - timedelta(days=9)))   # ... the other one is below the minimum
        _lap(db, fine, "1.0.10", NOW)
        db.add(DeviceToken(driver_id=fine.id, token_hash="f1", name="RIG", client_version="1.0.10", last_upload_at=NOW))
        db.commit()
        mixed_id = mixed.id
        summary = cv.lockout_summary(db)
    assert summary["drivers_known"] == 2
    assert summary["behind_latest"] == 0 and summary["locked_out_by_current_minimum"] == 1, summary
    assert summary["locked_out_by_latest_as_minimum"] == 1
    listed = client.get("/admin/drivers", params={"outdated": "true"}, headers=ADMIN_HEADERS).json()
    assert [d["driver_id"] for d in listed] == [mixed_id], "the filter finds the driver with the old PC only"


def test_a_driver_with_only_current_pcs_stays_out_of_the_filter(client, levels):
    with SessionLocal() as db:
        d = _driver(db, "All Current")
        db.add(DeviceToken(driver_id=d.id, token_hash="c1", name="A", client_version="1.0.10", last_upload_at=NOW))
        db.add(DeviceToken(driver_id=d.id, token_hash="c2", name="B", client_version="1.0.10"))
        db.commit()
    assert client.get("/admin/drivers", params={"outdated": "true"}, headers=ADMIN_HEADERS).json() == []


def test_last_upload_is_not_the_time_of_a_rejected_attempt(client, levels):
    with SessionLocal() as db:
        d = _driver(db, "Rejected")
        _lap(db, d, "1.0.9", NOW - timedelta(days=3))
        db.add(UploadEvent(driver_id=d.id, outcome="rejected", status_code=426, client_version="1.0.4", created_at=NOW))
        db.commit()
        out = cv.overview(db, [d.id])[d.id]
    assert out["client_version"] == "1.0.4", "the version of the newest attempt is wanted"
    assert out["last_upload_at"] == (NOW - timedelta(days=3)).isoformat(), "the time is the last upload that arrived"


def test_an_accepted_or_duplicate_event_counts_as_an_upload(client, levels):
    with SessionLocal() as db:
        a, b, c = _driver(db, "Acc"), _driver(db, "Dup"), _driver(db, "Only Rejected")
        db.add(UploadEvent(driver_id=a.id, outcome="accepted", status_code=200, client_version="1.0.10", created_at=NOW))
        db.add(UploadEvent(driver_id=b.id, outcome="duplicate", status_code=200, client_version="1.0.10", created_at=NOW))
        db.add(UploadEvent(driver_id=c.id, outcome="rejected", status_code=426, client_version="1.0.4", created_at=NOW))
        db.commit()
        out = cv.overview(db, [a.id, b.id, c.id])
    assert out[a.id]["last_upload_at"] == NOW.isoformat() and out[b.id]["last_upload_at"] == NOW.isoformat()
    assert out[c.id]["last_upload_at"] is None and out[c.id]["client_version"] == "1.0.4"
