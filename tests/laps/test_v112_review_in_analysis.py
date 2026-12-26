"""V1.1.2: "further review" (counts for now, stays marked), the admin's reason for the driver, the newest client."""
from __future__ import annotations

import pytest

from tests.helpers.v093 import clean_lap, headers, lap_row, register, upload_df

ADMIN = {"X-Admin-Token": "test-admin-token"}


def _held(client, name="Waits"):
    from server.core.database import SessionLocal
    from server.core.models import Lap

    driver = register(client, name)
    lap_id = upload_df(client, driver, clean_lap())["lap_id"]
    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        lap.review_status = "held"
        db.commit()
    return driver, lap_id


def _decide(client, lap_id, decision, note=None):
    return client.post(f"/api/v1/admin/laps/{lap_id}/review", json={"decision": decision, "note": note}, headers=ADMIN)


def _queue(client):
    return [lap["id"] for lap in client.get("/api/v1/admin/review", headers=ADMIN).json()]


def test_further_review_counts_for_now_and_stays_in_the_queue(client):
    from server.laps.official import is_official

    _driver, lap_id = _held(client)
    assert not is_official(lap_row(lap_id))
    answer = _decide(client, lap_id, "further", "look at turn 3")
    assert answer.status_code == 200 and answer.json()["review_status"] == "pending"
    assert is_official(lap_row(lap_id)) and _queue(client) == [lap_id]
    [group] = client.get("/api/v1/admin/review/groups", headers=ADMIN).json()["groups"]
    assert group["laps"][0]["further"] is True
    assert _decide(client, lap_id, "clear").json()["review_status"] == "cleared" and _queue(client) == []


def test_further_review_is_not_released_by_itself_and_not_possible_for_an_invalid_lap(client):
    from server.core.database import SessionLocal
    from server.core.models import Lap
    from server.laps import review

    _driver, lap_id = _held(client)
    _decide(client, lap_id, "further")
    assert review.auto_release_reason(lap_row(lap_id)) == "decided_or_fair_play"
    with SessionLocal() as db:
        db.get(Lap, lap_id).is_valid = False
        db.commit()
    assert _decide(client, lap_id, "further").status_code == 409


def test_only_the_driver_reads_the_reason(client):
    driver, lap_id = _held(client)
    other = register(client, "Other")
    _decide(client, lap_id, "clear", "a private remark")
    url = f"/api/v1/laps/{lap_id}/analysis"
    assert client.get(url, headers=headers(driver)).json()["lap"]["review_note"] == "a private remark"
    for path in (url, f"/api/v1/analysis/compare?lap_a={lap_id}&include=events", f"/api/v1/analysis/events?lap_a={lap_id}"):
        answer = client.get(path, headers=headers(other))
        assert answer.status_code == 200 and "a private remark" not in answer.text, path


# --- the newest client -------------------------------------------------------------------------------------------------

def _release(tag, name="Garage16-Setup.exe", **kw):
    return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [{"name": name, "state": "uploaded"}], **kw}


def test_which_release_counts():
    from server.ops.client_releases import newest

    good = _release("client-v1.10.0")
    assert newest([_release("client-v1.9.9"), good, _release("v2.0"), _release("client-v3.0.0", draft=True),
                   _release("client-v3.0.0", prerelease=True), _release("client-v3.0.0", name="notes.txt"),
                   _release("client-v3.0.0", assets=[{"name": "a.exe", "state": "starter"}]), _release("client-v3.0.0-rc1"), None]) == "1.10.0"
    assert newest([]) is None and newest({"message": "rate limit"}) is None


@pytest.fixture()
def version(monkeypatch):
    from server.core.config import settings

    monkeypatch.setattr(settings, "latest_client_version", settings.latest_client_version)
    return lambda client: client.get("/health", params={"client_version": "1.1.1.1"}).json()


def test_a_new_client_is_told_without_a_server_update(client, version):
    from server.core.database import SessionLocal
    from server.core.versioning import LATEST_CLIENT_VERSION
    from server.ops import client_releases as cr

    def broken():
        raise OSError("no network")

    with SessionLocal() as db:
        assert cr.refresh(db, lambda: [_release("client-v99.1.0")]) == "99.1.0"
        assert version(client)["latest_client_version"] == "99.1.0" and version(client)["update_available"] is True
        assert cr.refresh(db, broken) is None and version(client)["latest_client_version"] == "99.1.0"
        cr.use(None)
        assert version(client)["latest_client_version"] == LATEST_CLIENT_VERSION
        cr.load(db)          # after a restart
        assert version(client)["latest_client_version"] == "99.1.0"
        cr.refresh(db, lambda: [_release("client-v0.9.0")])
        assert version(client)["latest_client_version"] == LATEST_CLIENT_VERSION, "never older than the built-in one"


def test_the_setting_of_the_operator_wins(monkeypatch):
    from server.ops import client_releases as cr

    monkeypatch.setenv("GARAGE16_CLIENT_RELEASES", "1")
    assert cr.enabled()
    monkeypatch.setenv("GARAGE16_LATEST_CLIENT_VERSION", "1.0.0")
    assert not cr.enabled()
