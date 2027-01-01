"""V1.2.1.1: admins with their own account. The admin token stays the head admin; an appointed admin decides about laps and
reports, never about his own, and can do nothing else."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from server.core.database import SessionLocal
from server.core.models import AuditEvent, Driver, Session as WebSession
from server.main import app
from tests.helpers.v093 import headers, lap_row, register, upload_df, clean_lap

HEAD = {"X-Admin-Token": "test-admin-token"}
OPEN = {"X-Admin-Session": "1"}
PASSWORD = "correct horse battery"


def _account(client, name):
    account = register(client, name)
    mail = f"{name.lower()}@example.com"
    assert client.post("/accounts/set-password", json={"email": mail, "new_password": PASSWORD}, headers=headers(account)).status_code == 200
    return {**account, "mail": mail}


@pytest.fixture()
def admin(client):
    """(the admin's account, his browser with the admin area open)"""
    account = _account(client, "Helper")
    assert client.put(f"/api/v1/admin/drivers/{account['driver_id']}/admin", json={"enabled": True}, headers=HEAD).json()["is_admin"] is True
    browser = TestClient(app)
    assert browser.post("/api/v1/accounts/login", json={"email": account["mail"], "password": PASSWORD}).status_code == 200
    assert browser.get("/api/v1/accounts/me").json()["is_admin"] is True
    assert browser.get("/api/v1/admin/reports", headers=OPEN).status_code == 403, "signed in is not enough"
    _forget_proof(account)
    assert browser.post("/api/v1/admin/session", json={}).json()["code"] == "reauth_required"
    assert browser.post("/api/v1/admin/session", json={"current_password": "wrong"}).status_code == 401
    assert browser.post("/api/v1/admin/session", json={"current_password": PASSWORD}).json()["role"] == "admin"
    return account, browser


def _forget_proof(account):
    with SessionLocal() as db:
        db.query(WebSession).filter(WebSession.driver_id == account["driver_id"]).update({"reauth_at": datetime(2020, 1, 1)})
        db.commit()


def _actors(kind):
    with SessionLocal() as db:
        return [e.actor for e in db.query(AuditEvent).filter(AuditEvent.kind == kind).order_by(AuditEvent.id)]


def test_an_admin_decides_about_laps_and_reports_under_his_name(client, admin):
    account, browser = admin
    driver, other = register(client, "Driver"), register(client, "Other")
    lap = upload_df(client, driver, clean_lap())["lap_id"]
    assert client.post(f"/telemetry/laps/{lap}/report", json={"reason": "cut the chicane"}, headers=headers(other)).status_code == 201
    report = browser.get("/api/v1/admin/reports", headers=OPEN).json()[0]
    assert "email" not in str(report)
    assert browser.get(f"/api/v1/admin/laps/{lap}", headers=OPEN).status_code == 200
    assert browser.get("/api/v1/admin/review", headers=OPEN).status_code == 200
    assert browser.get("/api/v1/admin/review/groups", headers=OPEN).status_code == 200
    assert browser.get("/api/v1/admin/track-limits/rules", headers=OPEN).status_code == 200
    assert browser.get("/api/v1/admin/access", headers=OPEN).json() == {"role": "admin", "token_problem": None, "min_length": 32, "placeholder_settings": []}
    assert browser.patch(f"/api/v1/admin/laps/{lap}/invalidate", json={"reason": "cut"}, headers=OPEN).status_code == 200
    assert browser.post(f"/api/v1/admin/reports/{report['id']}/resolve", params={"resolution": "invalidated"}, headers=OPEN).status_code == 200
    assert lap_row(lap).is_valid is False
    me = f"admin:{account['driver_id']}"
    assert _actors("lap.invalidated") == [me] and _actors("report.resolved") == [me] and _actors("admin.opened") == [me]
    events = client.get("/api/v1/admin/audit", params={"kind": "lap.invalidated"}, headers=HEAD).json()["events"]
    assert events[0]["actor_name"] == "Helper"
    assert client.get("/api/v1/admin/audit/verify", headers=HEAD).json()["ok"] is True
    # the head admin stays "admin"
    client.patch(f"/api/v1/admin/laps/{lap}/invalidate", json={"reason": "again"}, headers=HEAD)
    assert _actors("lap.invalidated") == [me, "admin"] and client.get("/api/v1/admin/access", headers=HEAD).json()["role"] == "head"


def test_never_about_his_own_laps_and_reports(client, admin):
    account, browser = admin
    other = register(client, "Other")
    own = upload_df(client, account, clean_lap())["lap_id"]
    theirs = upload_df(client, other, clean_lap())["lap_id"]
    client.post(f"/telemetry/laps/{own}/report", json={"reason": "odd lap"}, headers=headers(other))
    client.post(f"/telemetry/laps/{theirs}/report", json={"reason": "odd lap"}, headers=headers(account))
    answers = [browser.patch(f"/api/v1/admin/laps/{own}/invalidate", json={"reason": "not fair"}, headers=OPEN),
               browser.post(f"/api/v1/admin/laps/{own}/review", json={"decision": "clear"}, headers=OPEN),
               browser.post("/api/v1/admin/review/batch", json={"lap_ids": [theirs, own], "decision": "clear"}, headers=OPEN)]
    answers += [browser.post(f"/api/v1/admin/reports/{r['id']}/resolve", params={"resolution": "dismissed"}, headers=OPEN)
                for r in browser.get("/api/v1/admin/reports", headers=OPEN).json()]
    assert [a.status_code for a in answers] == [403] * 5, [a.text for a in answers]
    assert {(a.status_code, a.json()["detail"]["code"]) for a in answers} == {(403, "own_lap")}


def _admin_routes():
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/v1/admin/"):
            for method in methods:
                yield method.upper(), path


FOR_ADMINS = {("GET", "/reports"), ("POST", "/reports/{report_id}/resolve"), ("GET", "/laps/{lap_id}"), ("PATCH", "/laps/{lap_id}/invalidate"),
              ("GET", "/review"), ("POST", "/laps/{lap_id}/review"), ("GET", "/review/groups"), ("POST", "/review/batch"), ("GET", "/review/outline"),
              ("GET", "/track-limits/rules"), ("GET", "/access"), ("POST", "/session"), ("DELETE", "/session")}


def test_everything_else_is_the_head_admins(client, admin):
    _, browser = admin
    routes = {(m, p.removeprefix("/api/v1/admin")) for m, p in _admin_routes()}
    assert FOR_ADMINS < routes and len(routes - FOR_ADMINS) > 20
    for method, path in sorted(routes - FOR_ADMINS):
        url = "/api/v1/admin" + path
        for name in ("driver_id", "lap_id", "rule_set_id"):
            url = url.replace("{" + name + "}", "1")
        assert "{" not in url, url
        assert browser.request(method, url, json={}, headers=OPEN).status_code == 403, (method, path)


def test_the_right_ends_at_once(client, admin):
    account, browser = admin

    def ask(**kw):
        return browser.get("/api/v1/admin/reports", headers=kw.get("headers", OPEN)).status_code

    assert ask() == 200 and ask(headers={}) == 403, "the cookie alone, without the header, opens nothing"
    assert TestClient(app).get("/api/v1/admin/reports", headers=OPEN).status_code == 403
    with SessionLocal() as db:
        session = db.query(WebSession).filter(WebSession.admin_until.isnot(None)).one()
        until, session.admin_until = session.admin_until, session.admin_until - timedelta(hours=9)
        db.commit()
    assert ask() == 403
    with SessionLocal() as db:
        db.query(WebSession).update({"admin_until": until})
        db.query(Driver).filter(Driver.id == account["driver_id"]).update({"is_locked": True})
        db.commit()
    assert ask() == 403
    with SessionLocal() as db:
        db.query(Driver).update({"is_locked": False})
        db.commit()
    assert ask() == 200
    assert browser.delete("/api/v1/admin/session").status_code == 200 and ask() == 403
    assert browser.post("/api/v1/admin/session", json={"current_password": PASSWORD}).status_code == 200 and ask() == 200
    assert client.get("/api/v1/admin/accounts", headers=HEAD).json()["admins"][0]["display_name"] == "Helper"
    assert client.put(f"/api/v1/admin/drivers/{account['driver_id']}/admin", json={"enabled": False}, headers=HEAD).json()["is_admin"] is False
    assert ask() == 403 and browser.post("/api/v1/admin/session", json={"current_password": PASSWORD}).json()["detail"]["code"] == "not_admin"
    assert client.get("/api/v1/admin/accounts", headers=HEAD).json() == {"admins": []}
    assert _actors("admin.appointed") == _actors("admin.dismissed") == ["admin"]


def test_who_can_become_an_admin(client):
    nobody = register(client, "TokenOnly")          # never set a password: no way to sign in on the website
    assert client.put(f"/api/v1/admin/drivers/{nobody['driver_id']}/admin", json={"enabled": True}, headers=HEAD).status_code == 409
    assert client.put("/api/v1/admin/drivers/99999/admin", json={"enabled": True}, headers=HEAD).status_code == 404
    account = _account(client, "Driver")
    with SessionLocal() as db:
        assert db.get(Driver, account["driver_id"]).is_admin is False, "nobody is one by himself"
    # the desktop app's token is not a browser in which somebody proved who he is
    client.put(f"/api/v1/admin/drivers/{account['driver_id']}/admin", json={"enabled": True}, headers=HEAD)
    answer = TestClient(app).post("/api/v1/admin/session", json={"current_password": PASSWORD}, headers=headers(account))
    assert answer.json()["detail"]["code"] == "browser_only"


def test_outside_a_request_nobody_is_an_appointed_admin():
    """Scripts and background work have no request to note it in."""
    import contextvars

    from server.core import request_context

    def outside():
        request_context.set_admin(5)
        return request_context.admin_actor()

    assert contextvars.Context().run(outside) == "admin"
