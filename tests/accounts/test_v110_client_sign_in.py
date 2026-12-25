"""V1.1 C2: the desktop client's "sign in in the browser" — short code, confirmed by the driver, token fetched once."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from tests.accounts.test_v110_sign_in_services import (  # noqa: F401 — fixtures by name
    PASSWORD, Browser, account, change, fake, mails, new_driver, no_limits, refusal, rows)
from tests.helpers.sign_in_services import SITE


@pytest.fixture()
def driver(client, fake):  # noqa: F811
    account()
    browser = Browser()
    assert browser.password_sign_in().status_code == 200
    return browser


def start(name="Rig", **more):
    return Browser().post("/auth/client/start", {"device_name": name, "client_version": "1.1.0", **more}).json()


def poll(started):
    return Browser().post("/auth/client/poll", {"poll_token": started["poll_token"]})


def test_the_whole_way(driver, mails):  # noqa: F811
    from server.core.models import AuditEvent, DeviceToken

    started = start("Rig\u202e\n  1")
    assert started["expires_in"] == 600 and started["interval"] == 3
    assert started["url"] == f"{SITE}/account#connect", "a link alone must not be enough: the driver types the code"
    assert poll(started).json() == {"status": "pending", "driver_id": None, "display_name": None, "auth_token": None, "client_secret": None}
    shown = driver.post("/auth/client/lookup", {"code": started["code"].lower()}).json()
    assert shown["code"] == started["code"] and shown["device_name"] == "Rig 1" and shown["client_version"] == "1.1.0"
    assert "Only confirm a code that you see in the Garage16 client on your own PC" in shown["hint"]
    assert driver.post("/auth/client/approve", {"code": started["code"]}).json()["status"] == "approved"
    assert "The name it gave: Rig 1." in mails[-1][2]
    answer = poll(started)
    got = answer.json()
    assert got["status"] == "connected" and got["display_name"] == "Max" and answer.headers["cache-control"] == "no-store"
    bearer = {"Authorization": f"Bearer {got['auth_token']}"}
    assert Browser().get("/accounts/me", headers=bearer).json()["driver_id"] == got["driver_id"]
    same = Browser().post("/accounts/desktop-login", {"email": "max@example.com", "password": PASSWORD}).json()
    assert same["client_secret"] == got["client_secret"], "the normal credentials of a connected PC"
    assert poll(started).json()["status"] == "expired" and len(rows(DeviceToken)) == 2, "exactly once"
    assert [a.kind for a in rows(AuditEvent) if a.kind == "client.connected"] == ["client.connected"]


def test_fetched_once_also_at_the_same_moment(driver):
    from server.core.models import DeviceToken

    started = start()
    driver.post("/auth/client/approve", {"code": started["code"]})
    with ThreadPoolExecutor(4) as pool:
        states = sorted(a.json()["status"] for a in pool.map(lambda _i: poll(started), range(4)))
    assert states == ["connected", "expired", "expired", "expired"] and len(rows(DeviceToken)) == 1


def test_denied(driver):
    started = start()
    assert driver.post("/auth/client/deny", {"code": started["code"]}).json()["status"] == "denied"
    assert poll(started).json()["status"] == "denied"
    assert refusal(driver.post("/auth/client/approve", {"code": started["code"]})) == (404, "unknown_code")


def test_the_code_alone_or_a_strange_token_gets_nothing(driver):
    started = start()
    driver.post("/auth/client/approve", {"code": started["code"]})
    for guess in (started["code"].replace("-", "") * 3, "x" * 43):
        assert Browser().post("/auth/client/poll", {"poll_token": guess}).json()["status"] == "expired"
    assert Browser().post("/auth/client/poll", {"poll_token": started["code"]}).status_code == 422
    assert poll(started).json()["status"] == "connected", "the right client still gets it"


def test_a_code_is_decided_once(driver):
    account("Second", "second@example.com")
    second = Browser()
    second.password_sign_in("second@example.com")
    started = start()
    assert driver.post("/auth/client/approve", {"code": started["code"]}).status_code == 200
    assert refusal(second.post("/auth/client/approve", {"code": started["code"]})) == (404, "unknown_code")
    assert poll(started).json()["display_name"] == "Max"


@pytest.mark.parametrize("when", ["before confirming", "before fetching"])
def test_expired(driver, when):
    started = start()
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    if when == "before fetching":
        driver.post("/auth/client/approve", {"code": started["code"]})
    change("UPDATE client_sign_ins SET expires_at = :t", t=past)
    assert poll(started).json()["status"] == "expired"
    assert refusal(driver.post("/auth/client/lookup", {"code": started["code"]})) == (404, "unknown_code")
    assert refusal(driver.post("/auth/client/approve", {"code": started["code"]})) == (404, "unknown_code")


def test_only_a_signed_in_browser_of_this_website_confirms(driver):
    started = start()
    body = {"code": started["code"]}
    for path in ("lookup", "approve", "deny"):
        assert Browser().post(f"/auth/client/{path}", body).status_code == 401
        assert driver.post(f"/auth/client/{path}", body, headers={"Origin": "https://evil.example"}).status_code == 403
        token = driver.post("/accounts/rotate-token").json()["auth_token"]
        assert refusal(Browser().post(f"/auth/client/{path}", body, headers={"Authorization": f"Bearer {token}"})) == (403, "session_required")
    assert poll(started).json()["status"] == "pending"


def test_the_conditions_of_connecting_with_a_password(driver):
    started = start()
    body = {"code": started["code"]}
    change("UPDATE drivers SET email_verified = :v", v=False)
    assert refusal(driver.post("/auth/client/approve", body)) == (409, "email_not_verified")
    change("UPDATE drivers SET email_verified = :v, terms_version = 'old'", v=True)
    assert refusal(driver.post("/auth/client/approve", body)) == (409, "terms_required")
    driver.post("/accounts/accept-terms", {"accept_terms": True, "confirm_min_age": True})
    assert driver.post("/auth/client/approve", body).status_code == 200


def test_locked_between_confirming_and_fetching(driver):
    from server.core.models import DeviceToken

    started = start()
    driver.post("/auth/client/approve", {"code": started["code"]})
    change("UPDATE drivers SET is_locked = :v", v=True)
    assert refusal(poll(started)) == (403, "locked") and rows(DeviceToken) == []
    change("UPDATE drivers SET is_locked = :v", v=False)
    assert poll(started).json()["status"] == "expired"


def test_a_password_change_ends_a_confirmed_sign_in(driver):
    """The owner notices somebody in his account and changes the password before the stranger's PC fetched its token."""
    started = start()
    driver.post("/auth/client/approve", {"code": started["code"]})
    assert driver.post("/accounts/change-password", {"current_password": PASSWORD, "new_password": "another password"}).status_code == 200
    assert poll(started).json()["status"] == "expired"


def test_trying_out_codes_is_limited(driver, monkeypatch):
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "client_code", (3, 900.0))
    started = start()
    assert [driver.post("/auth/client/lookup", {"code": "AAAA-AAAA"}).status_code for _ in range(4)] == [404, 404, 404, 429]
    assert driver.post("/auth/client/approve", {"code": started["code"]}).status_code == 429


def test_starts_are_limited(client, fake, monkeypatch):  # noqa: F811
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "client_start", (1, 900.0))
    assert Browser().post("/auth/client/start").status_code == 200
    assert Browser().post("/auth/client/start").status_code == 429


def test_a_driver_without_a_password_connects_his_pc(client, fake):  # noqa: F811
    browser = new_driver(fake, "discord")
    started = start()
    assert browser.post("/auth/client/approve", {"code": started["code"]}).status_code == 200
    assert poll(started).json()["status"] == "connected"


def test_a_confirmation_ends_when_the_services_are_switched_off(driver, fake, monkeypatch):  # noqa: F811
    from tests.helpers.sign_in_services import install

    started = start()
    install(monkeypatch, fake, providers=())
    assert driver.post("/auth/client/approve", {"code": started["code"]}).status_code == 404 and poll(started).status_code == 404
