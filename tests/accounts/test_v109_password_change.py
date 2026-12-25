"""V1.0.9 A4: a password reset or change ends what the old password had opened (server/accounts/password_security.py).

The attack that worked until V1.0.8: after a reset the old web session and a second, still valid reset link went on
working. The desktop client stays connected on purpose (tests/accounts/test_password_auth.py)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
POSTGRES = os.environ.get("GARAGE16_DB_URL", "").startswith("postgres")
EMAIL, OLD, NEW = "driver@example.com", "the old password", "the new password"


@pytest.fixture()
def mails(monkeypatch):
    from server.accounts import email_provider
    from server.api.v1 import accounts

    sent = []

    class Capture:
        def send(self, to, subject, body):
            sent.append((to, subject, body))

    monkeypatch.setattr(email_provider, "get_email_provider", lambda: Capture())
    monkeypatch.setattr(accounts, "get_email_provider", lambda: Capture())
    return sent


def _account(client, name="Driver", email=EMAIL):
    account = client.post("/api/v1/accounts/register", params={"display_name": name}).json()
    bearer = {"Authorization": f"Bearer {account['auth_token']}"}
    assert client.post("/api/v1/accounts/set-password", json={"email": email, "new_password": OLD}, headers=bearer).status_code == 200
    # a confirmed address: an account whose address nobody confirmed loses more (V1.1, test_v110_review_fixes.py)
    from server.core.database import SessionLocal
    from server.core.models import Driver

    with SessionLocal() as db:
        db.query(Driver).filter(Driver.id == account["driver_id"]).update({"email_verified": True})
        db.commit()
    return account, bearer


def _browser(client, password=OLD, email=EMAIL):
    """A signed-in browser: its cookie."""
    answer = client.post("/api/v1/accounts/login", json={"email": email, "password": password})
    assert answer.status_code == 200, answer.text
    client.cookies.clear()
    return {"Cookie": f"garage16_session={answer.cookies['garage16_session']}"}


def _signed_in(client, browser):
    return client.get("/api/v1/accounts/sessions", headers=browser).status_code == 200


def _reset_link(client, mails, email=EMAIL):
    assert client.post("/api/v1/accounts/password-reset/request", json={"email": email}).status_code == 200
    return re.search(r"token=(\S+)", mails[-1][2]).group(1)


def _use(client, token, password=NEW):
    return client.post("/api/v1/accounts/password-reset/confirm", json={"token": token, "new_password": password})


def _changed_mails(mails):
    return [m for m in mails if "password was changed" in m[1]]


def test_a_reset_ends_every_session_and_every_other_link(client, mails, monkeypatch):
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "password_reset", (100, 3600.0))
    account, bearer = _account(client)
    _other, other_bearer = _account(client, "Somebody Else", "else@example.com")
    browsers = [_browser(client), _browser(client)]
    stranger = _browser(client, email="else@example.com")
    first, second = _reset_link(client, mails), _reset_link(client, mails)
    foreign = _reset_link(client, mails, "else@example.com")

    assert _use(client, first).status_code == 200
    assert not any(_signed_in(client, b) for b in browsers), "a browser signed in with the old password is still in"
    again = _use(client, second, "an attacker's password")
    assert (again.status_code, again.json()["detail"]) == (400, "Invalid or expired reset token.")
    assert _use(client, first, "the same link again").status_code == 400
    assert _signed_in(client, _browser(client, NEW))
    # nobody else is touched, and the desktop client stays connected
    assert _signed_in(client, stranger) and client.get("/api/v1/laps", headers=other_bearer).status_code == 200
    assert client.get("/api/v1/laps", headers=bearer).status_code == 200
    assert _use(client, foreign).status_code == 200


def _by_change(client, headers):
    return client.post("/api/v1/accounts/change-password", json={"current_password": OLD, "new_password": NEW}, headers=headers)


def _by_set(client, headers):
    return client.post("/api/v1/accounts/set-password", headers=headers,
                       json={"email": EMAIL, "current_password": OLD, "new_password": NEW})


@pytest.mark.parametrize("change", [_by_change, _by_set])
def test_a_change_keeps_this_browser_and_ends_the_others(client, mails, change):
    _account_, bearer = _account(client)
    here, elsewhere = _browser(client), _browser(client)
    link = _reset_link(client, mails)
    assert change(client, here).status_code == 200
    assert _signed_in(client, here) and not _signed_in(client, elsewhere)
    assert _use(client, link, "an attacker's password").status_code == 400
    assert client.get("/api/v1/laps", headers=bearer).status_code == 200
    assert [m[0] for m in _changed_mails(mails)] == [EMAIL]


@pytest.mark.parametrize("change", [_by_change, _by_set])
def test_a_refused_change_ends_nothing_and_sends_nothing(client, mails, change, monkeypatch):
    _account(client)
    here, elsewhere = _browser(client), _browser(client)
    link = _reset_link(client, mails)
    monkeypatch.setitem(globals(), "OLD", "not the password")
    assert change(client, here).status_code == 401
    assert _signed_in(client, here) and _signed_in(client, elsewhere) and not _changed_mails(mails)
    assert _use(client, link).status_code == 200


def test_the_first_password_of_an_account_ends_nothing_and_sends_nothing(client, mails):
    account, bearer = _account(client)                         # set-password without a password before
    assert not _changed_mails(mails)
    fresh = client.post("/api/v1/accounts/register", params={"display_name": "Token Only"}).json()
    window = client.post("/api/v1/accounts/app-session", headers={"Authorization": f"Bearer {fresh['auth_token']}"}).json()
    cookie = {"Cookie": f"garage16_session={window['session_token']}"}
    assert client.post("/api/v1/accounts/set-password", json={"email": "first@example.com", "new_password": NEW},
                       headers={"Authorization": f"Bearer {fresh['auth_token']}"}).status_code == 200
    assert _signed_in(client, cookie)


def test_an_open_discord_code_and_an_app_window_hand_over_end_too(client, mails):
    from server.accounts.discord_link import create_account_link_code, redeem_account_link_code
    from server.core.database import SessionLocal
    from server.core.models import Driver

    account, bearer = _account(client)
    window = client.post("/api/v1/accounts/app-session", headers=bearer).json()["session_token"]
    with SessionLocal() as db:
        code, _until = create_account_link_code(db, db.get(Driver, account["driver_id"]))
    assert _use(client, _reset_link(client, mails)).status_code == 200
    handed = client.post("/api/v1/accounts/app-session/activate", json={"session_token": window},
                         headers={"Sec-Fetch-Site": "same-origin"})
    assert handed.status_code == 401
    with SessionLocal() as db:
        assert not redeem_account_link_code(db, code, "4711").ok
    # the desktop client simply opens a new window
    assert client.post("/api/v1/accounts/app-session", headers=bearer).status_code == 200


# ---------------------------------------------------------------- the email

def test_the_mail_is_in_both_languages_and_says_what_to_do(client, mails):
    _account(client)
    assert _use(client, _reset_link(client, mails)).status_code == 200
    [(to, subject, body)] = _changed_mails(mails)
    assert to == EMAIL
    assert "Your password was changed" in subject and "Dein Passwort wurde geändert" in subject
    assert "It was not you?" in body and "Warst du das nicht?" in body and body.count("/account ") == 2
    assert NEW not in body and "—" not in subject + body


def test_a_new_address_in_the_same_step_is_told_to_the_old_one(client, mails):
    _account(client)
    here = _browser(client)
    assert client.post("/api/v1/accounts/set-password", headers=here, json={
        "email": "new@example.com", "current_password": OLD, "new_password": NEW}).status_code == 200
    [(to, _subject, body)] = _changed_mails(mails)
    assert to == EMAIL and "email address of the account was changed too" in body and "E-Mail-Adresse des Kontos" in body
    assert "new@example.com" not in body
    assert any(m[0] == "new@example.com" and "verify" in m[1] for m in mails)


def test_a_mail_server_that_fails_does_not_undo_the_change(client, mails, monkeypatch):
    from server.accounts import email_provider

    _account(client)
    here, elsewhere = _browser(client), _browser(client)
    link = _reset_link(client, mails)

    class Broken:
        def send(self, **_):
            raise OSError("no route to the mail server")

    monkeypatch.setattr(email_provider, "get_email_provider", lambda: Broken())
    assert _by_change(client, here).status_code == 200
    assert not _signed_in(client, elsewhere) and _use(client, link).status_code == 400
    assert _signed_in(client, _browser(client, NEW))


def test_nobody_can_fill_a_mailbox_by_changing_the_password_over_and_over(client, mails, monkeypatch):
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "password_changed_mail", (2, 3600.0))
    _account(client)
    here, words = _browser(client), [OLD, NEW, OLD, NEW, OLD]
    for current, new in zip(words, words[1:], strict=False):
        assert client.post("/api/v1/accounts/change-password", json={"current_password": current, "new_password": new},
                           headers=here).status_code == 200
    assert len(_changed_mails(mails)) == 2


# ---------------------------------------------------------------- two at the same moment

def _two_links_at_once(client, mails, monkeypatch):
    from server.api.v1 import accounts

    account, _bearer = _account(client)
    links = [_reset_link(client, mails), _reset_link(client, mails)]
    gate, real = threading.Barrier(2), accounts.lock_driver

    def together(db, driver_id):
        try:
            gate.wait(1.0)              # PostgreSQL: both have read their link as valid; SQLite: one waits for the other
        except threading.BrokenBarrierError:
            pass
        return real(db, driver_id)

    monkeypatch.setattr(accounts, "lock_driver", together)
    codes = {}

    def use(i):
        codes[i] = _use(client, links[i], f"password of link {i}").status_code

    threads = [threading.Thread(target=use, args=(i,)) for i in range(2)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    monkeypatch.setattr(accounts, "lock_driver", real)
    assert sorted(codes.values()) == [200, 400], codes
    winner = next(i for i, code in codes.items() if code == 200)
    assert _signed_in(client, _browser(client, f"password of link {winner}"))
    assert len(_changed_mails(mails)) == 1


def _sign_in_during_a_reset(client, mails, monkeypatch):
    """The old password is checked, THEN the reset is committed, THEN the sign-in creates its session."""
    from server.api.v1 import accounts

    _account(client)
    link, real, checked, out = _reset_link(client, mails), accounts._password_ok, threading.Event(), {}

    def slow(driver, password):
        ok = real(driver, password)
        checked.set()
        reset.join(1.5)
        return ok

    reset = threading.Thread(target=lambda: (checked.wait(10), out.update(reset=_use(client, link).status_code)))
    reset.start()
    monkeypatch.setattr(accounts, "_password_ok", slow)
    answer = client.post("/api/v1/accounts/login", json={"email": EMAIL, "password": OLD})
    monkeypatch.setattr(accounts, "_password_ok", real)
    reset.join(30)
    client.cookies.clear()
    assert out["reset"] == 200
    if answer.status_code == 200:                    # SQLite: the reset had to wait, then ended this session as well
        assert not _signed_in(client, {"Cookie": f"garage16_session={answer.cookies['garage16_session']}"})
    else:
        assert answer.status_code == 401
    if POSTGRES:
        assert answer.status_code == 401, "a session was opened with the password that had just been replaced"


RACES = {"two links": _two_links_at_once, "sign-in": _sign_in_during_a_reset}


@pytest.mark.parametrize("race", RACES)
def test_at_the_same_moment(client, mails, monkeypatch, race):
    RACES[race](client, mails, monkeypatch)


@pytest.mark.skipif(POSTGRES, reason="opt-in: the test above runs on PostgreSQL already")
def test_at_the_same_moment_on_postgresql():
    """Row locks exist on PostgreSQL only (the real server): the same races in a child pytest on a database of its own."""
    admin_url = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        pytest.skip("row locks exist on PostgreSQL only — set GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL)")
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = f"g16_access_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "GARAGE16_DB_URL": make_url(admin_url).set(database=name).render_as_string(hide_password=False)}
        done = subprocess.run([sys.executable, "-m", "pytest", f"{__file__}::test_at_the_same_moment", "-q", "-p", "no:cacheprovider"],
                              env=env, capture_output=True, text=True, timeout=300, cwd=ROOT)
        assert done.returncode == 0 and "2 passed" in done.stdout, done.stdout[-3000:] + done.stderr[-1000:]
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
