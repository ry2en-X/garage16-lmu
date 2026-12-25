"""V1.1: what the independent review of the sign-in found (H1, M1-M3, N1-N10). Each was an attack that worked, or a rule
without a test. Imitated services as in test_v110_sign_in_services.py."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests.accounts.test_v110_sign_in_services import (  # noqa: F401 — fixtures by name
    DISCORD, FORM, GOOGLE, OTHER_STEAM_ID, PASSWORD, Browser, _later, account, change, code_in, error, fake, linking, mails,
    new_driver, no_limits, refusal, rows)

ROOT = Path(__file__).resolve().parents[2]
POSTGRES = os.environ.get("GARAGE16_DB_URL", "").startswith("postgres")
VICTIM = "victim@example.com"


def reset_link(browser, mails, email="max@example.com"):  # noqa: F811
    assert browser.post("/accounts/password-reset/request", {"email": email}).status_code == 200
    assert mails[-1][0] == email and "reset your password" in mails[-1][1], mails[-1]
    return re.search(r"token=(\S+)", mails[-1][2]).group(1)


def use_link(browser, token, password="a new password", **more):
    return browser.post("/accounts/password-reset/confirm", {"token": token, "new_password": password, **more})


# ---------------------------------------------------------------- H1, N1: a code belongs to the address it went to

def _code_on_its_way(fake, mails, email="evil@example.com"):  # noqa: F811
    """The attacker's own account, found through the bot, and a code in his own mailbox."""
    driver_id = account("Evil", email)
    change("UPDATE drivers SET discord_user_id = :d WHERE id = :i", d=DISCORD["id"], i=driver_id)
    waiting = Browser()
    waiting.sign_in(fake, "discord", {**DISCORD, "email": email})
    assert waiting.post("/auth/pending/send-code").status_code == 200 and mails[-1][0] == email
    return driver_id, waiting, code_in(mails[-1])


def test_a_code_does_not_confirm_an_address_it_never_went_to(client, fake, mails, no_limits):  # noqa: F811
    from server.core.models import Driver, DriverIdentity

    driver_id, waiting, code = _code_on_its_way(fake, mails)
    owner = Browser()
    owner.password_sign_in("evil@example.com")
    assert owner.post("/accounts/set-password", {"email": VICTIM, "new_password": PASSWORD, "current_password": PASSWORD}).status_code == 200
    assert waiting.post("/auth/pending/code", {"code": code}).status_code in (404, 409) and waiting.me() is None
    assert rows(DriverIdentity) == [] and rows(Driver, id=driver_id)[0].email_verified is False


def test_not_even_when_the_sign_in_itself_was_not_ended(client, fake, mails, no_limits):  # noqa: F811
    """The second lock: the code compares address and account itself (a code sent in the moment of the change)."""
    from server.core.models import Driver, DriverIdentity

    driver_id, waiting, code = _code_on_its_way(fake, mails)
    change("UPDATE drivers SET email = :e, email_verified = :v WHERE id = :i", e=VICTIM, v=False, i=driver_id)
    assert refusal(waiting.post("/auth/pending/code", {"code": code})) == (409, "code_ended")
    assert rows(DriverIdentity) == [] and rows(Driver, id=driver_id)[0].email_verified is False


def test_the_code_for_a_new_account_does_not_open_one_made_meanwhile(client, fake, mails, no_limits):  # noqa: F811
    from server.core.models import DriverIdentity

    browser = Browser()
    browser.sign_in(fake, "steam")
    browser.post("/auth/pending/signup", {"display_name": "Max", "email": "max@example.com", **FORM})
    code = code_in(mails[-1])
    account("Somebody")
    assert refusal(browser.post("/auth/pending/code", {"code": code})) == (409, "code_ended") and rows(DriverIdentity) == []
    assert browser.get("/auth/pending").json()["stage"] == "existing_account", "and now he is told"


def test_a_password_reset_ends_a_code_on_its_way(client, fake, mails, no_limits):  # noqa: F811
    from server.core.models import DriverIdentity

    account()
    thief = Browser()
    thief.sign_in(fake, "steam", OTHER_STEAM_ID)
    thief.post("/auth/pending/signup", {"display_name": "X", "email": "max@example.com", **FORM})
    code = code_in(mails[-1])
    owner = Browser()
    assert use_link(owner, reset_link(owner, mails)).status_code == 200
    assert refusal(thief.post("/auth/pending/code", {"code": code})) == (404, "no_pending") and rows(DriverIdentity) == []


def test_the_code_mail_names_the_ways_in(client, fake, mails, no_limits):  # noqa: F811
    account()
    browser = Browser()
    browser.sign_in(fake, "google")
    browser.post("/auth/pending/send-code")
    assert "Ways into the account so far: password." in mails[-1][2] and "Bisherige Zugänge zum Konto: Passwort." in mails[-1][2]
    browser.post("/auth/pending/code", {"code": code_in(mails[-1])})
    assert "Ways into the account now: password, Google." in mails[-1][2]
    change("UPDATE drivers SET email_verified = :v", v=False)
    other = Browser()
    other.sign_in(fake, "discord")
    other.post("/auth/pending/send-code")
    assert "never confirmed" in mails[-1][2] and "ends every way into it so far (password, Google)" in mails[-1][2]


# ---------------------------------------------------------------- M1: a reset link proves the mailbox, too

def test_a_reset_throws_out_whoever_prepared_the_account(client, fake, mails, no_limits):  # noqa: F811
    from server.core.models import Driver, DriverIdentity

    attacker = new_driver(fake, "google", name="Prepared")
    assert attacker.post("/accounts/set-password", {"email": VICTIM, "new_password": PASSWORD}).status_code == 200
    token = attacker.post("/accounts/rotate-token").json()["auth_token"]
    change("UPDATE drivers SET discord_user_id = '666'")
    victim = Browser()
    answer = use_link(victim, reset_link(victim, mails, VICTIM))
    assert answer.json()["status"] == "all_access_ended"
    assert "connected PCs disconnected and AI keys ended" in mails[-1][2] and "verbundene PCs getrennt" in mails[-1][2]
    assert Browser().sign_in(fake, "google").startswith("/account?auth=pending") and attacker.me() is None
    assert Browser().get("/accounts/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    [driver] = rows(Driver)
    assert rows(DriverIdentity) == [] and driver.email_verified is True and driver.discord_user_id is None
    assert victim.password_sign_in(VICTIM, "a new password").status_code == 200


# ---------------------------------------------------------------- M2: links end with the address

@pytest.mark.parametrize("locks", ["both", "only the address in the link"])
def test_a_reset_link_to_the_earlier_address(client, fake, mails, no_limits, locks):  # noqa: F811
    browser = new_driver(fake, "google")
    token = reset_link(Browser(), mails)
    if locks == "both":
        assert browser.post("/accounts/set-password", {"email": "new@example.com", "new_password": PASSWORD}).status_code == 200
    else:
        change("UPDATE drivers SET email = 'new@example.com'")
    assert use_link(Browser(), token, "the thief's password").status_code == 400
    if locks == "both":
        assert browser.me() is not None and Browser().password_sign_in("new@example.com").status_code == 200


def test_setting_the_first_password_ends_links_and_other_browsers(client, fake, mails, no_limits):  # noqa: F811
    browser = new_driver(fake, "google")
    other = Browser()
    other.sign_in(fake, "google")
    token = reset_link(Browser(), mails)
    assert browser.post("/accounts/set-password", {"email": "max@example.com", "new_password": PASSWORD}).status_code == 200
    assert use_link(Browser(), token).status_code == 400 and other.me() is None and browser.me() is not None


def test_a_confirmation_link_to_the_earlier_address(client, fake, mails, no_limits):  # noqa: F811
    """max@ -> new@ -> max@: the link that went to max@ before the change confirms nothing any more."""
    from server.core.models import Driver

    account(verified=False)
    old = re.search(r"token=(\S+)", next(m for m in mails if "verify your email" in m[1])[2]).group(1)
    browser = Browser()
    browser.password_sign_in()
    for email in ("new@example.com", "max@example.com"):
        assert browser.post("/accounts/set-password", {"email": email, "new_password": PASSWORD, "current_password": PASSWORD}).status_code == 200
    assert Browser().post("/accounts/verify-email/confirm", {"token": old}).status_code == 400
    assert rows(Driver)[0].email_verified is False
    newest = re.search(r"token=(\S+)", [m for m in mails if "verify your email" in m[1]][-1][2]).group(1)
    assert Browser().post("/accounts/verify-email/confirm", {"token": newest}).status_code == 200


# ---------------------------------------------------------------- M3: PCs after a reset, email about a new PC

@pytest.mark.parametrize("disconnect", [False, True, None])
def test_the_pcs_after_a_reset_are_the_drivers_choice(client, fake, mails, no_limits, disconnect):  # noqa: F811
    account()
    pc = Browser().post("/accounts/desktop-login", {"email": "max@example.com", "password": PASSWORD, "device_name": "Rig"}).json()
    assert "The name it gave: Rig." in mails[-1][2] and "Name laut PC: Rig." in mails[-1][2]
    token = reset_link(Browser(), mails)
    more = {} if disconnect is None else {"end_all_access": disconnect}
    assert use_link(Browser(), token, **more).json()["status"] == "ok"
    works = Browser().get("/accounts/me", headers={"Authorization": f"Bearer {pc['auth_token']}"}).status_code == 200
    assert works is not bool(disconnect)
    assert ("connected PCs disconnected and AI keys ended" in mails[-1][2]) is bool(disconnect)


def test_many_new_pcs_do_not_silence_the_password_mail(client, fake, mails, monkeypatch):  # noqa: F811
    from server.core.config import settings

    for bucket in ("login", "password_reset", "email_to_address"):
        monkeypatch.setitem(settings.rate_limits, bucket, (100, 3600.0))
    account()
    for _ in range(12):
        Browser().post("/accounts/desktop-login", {"email": "max@example.com", "password": PASSWORD, "device_name": "Rig"})
    assert len([m for m in mails if "The name it gave" in m[2]]) == 10
    use_link(Browser(), reset_link(Browser(), mails))
    assert "password was changed" in mails[-1][1]


# ---------------------------------------------------------------- N2, N3, N5, N6

def test_a_session_that_ended_while_waiting_for_the_lock_does_nothing(client, fake, monkeypatch, no_limits):  # noqa: F811
    """A password reset committed just before the driver's row was locked (played here in the same transaction)."""
    from server.accounts import client_sign_in, identities
    from server.accounts.password_security import lock_driver
    from server.accounts.sessions import revoke_all_sessions_for_driver
    from server.api.v1 import auth_providers
    from server.core.models import DriverIdentity

    account()
    browser = Browser()

    def after_a_reset(db, driver_id):
        revoke_all_sessions_for_driver(db, driver_id)
        return lock_driver(db, driver_id)

    def with_reset(call):
        browser.password_sign_in()
        prepared = call(True)
        with monkeypatch.context() as patched:
            for module in (identities, auth_providers, client_sign_in):
                patched.setattr(module, "lock_driver", after_a_reset)
            return prepared()

    def link(_):
        back = fake.agree(linking(browser).json()["url"], DISCORD)
        return lambda: error(browser.arrive(back))

    started = Browser().post("/auth/client/start", {"device_name": "Rig"}).json()
    assert with_reset(link) == "session" and rows(DriverIdentity) == []
    assert refusal(with_reset(lambda _: lambda: browser.post("/auth/client/approve", {"code": started["code"]}))) == (403, "session_required")
    assert Browser().post("/auth/client/poll", {"poll_token": started["poll_token"]}).json()["status"] == "pending"
    browser.password_sign_in()
    browser.arrive(fake.agree(linking(browser).json()["url"], DISCORD))
    assert refusal(with_reset(lambda _: lambda: browser.delete("/auth/discord/link"))) == (403, "session_required") and len(rows(DriverIdentity)) == 1


@pytest.mark.parametrize("path", ["set-password", "change-password"])
def test_guessing_the_password_in_an_open_session(client, fake, monkeypatch, path):  # noqa: F811
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "session_password", (3, 900.0))
    account()
    browser = Browser()
    browser.password_sign_in()
    body = {"email": "max@example.com", "new_password": "a new password"}
    answers = [refusal(browser.post(f"/accounts/{path}", {**body, "current_password": "wrong"})) for _ in range(4)]
    assert answers == [(401, "wrong_password")] * 3 + [(429, None)]
    assert browser.post(f"/accounts/{path}", {**body, "current_password": PASSWORD}).status_code == 429 and browser.me() is not None


def test_a_foreign_bot_link_is_named(client, fake):  # noqa: F811
    holder = account()
    change("UPDATE drivers SET discord_user_id = :d WHERE id = :i", d=DISCORD["id"], i=holder)
    browser, other = Browser(), Browser()
    browser.sign_in(fake, "discord", {**DISCORD, "email": "me@example.com"})
    assert browser.get("/auth/pending").json()["bot_link"] is True
    other.sign_in(fake, "google")
    shown = other.get("/auth/pending").json()
    assert shown["stage"] == "existing_account" and shown["bot_link"] is False


def test_linking_replaces_the_session_of_this_browser(client, fake, no_limits):  # noqa: F811
    account()
    browser = Browser()
    browser.sign_in(fake, "google")
    browser.password_sign_in()
    before = browser.http.cookies.get("garage16_session")
    assert browser.post("/auth/pending/link").status_code == 200
    assert len(browser.get("/accounts/sessions").json()) == 1
    assert Browser().get("/accounts/me", headers={"Cookie": f"garage16_session={before}"}).status_code == 401


# ---------------------------------------------------------------- N10: two rules that had no test

def test_proving_with_the_service_account_of_another_driver(client, fake, no_limits):  # noqa: F811
    new_driver(fake, "google", {**GOOGLE, "sub": "2200000000002", "email": "other@example.com"}, name="Other")
    browser = new_driver(fake, "google")
    _later()
    url = browser.post("/auth/google/reauth").json()["url"]
    assert error(browser.arrive(fake.agree(url, {**GOOGLE, "sub": "2200000000002"}))) == "wrong_account"
    assert browser.get("/auth/identities").json()["proven"] is False


def test_joining_needs_a_fresh_sign_in(client, fake, no_limits):  # noqa: F811
    from server.core.models import DriverIdentity

    account()
    browser = Browser()
    browser.password_sign_in()
    _later()
    browser.sign_in(fake, "google")
    assert refusal(browser.post("/auth/pending/link")) == (403, "reauth_required") and rows(DriverIdentity) == []


# ---------------------------------------------------------------- the second review (K1-K6)

def test_somebody_else_had_access(client, fake, mails, no_limits):  # noqa: F811
    """K1: with the box ticked nothing the intruder left opens the account, and the owner is not locked out."""
    from server.core.models import AuditEvent, DriverIdentity

    account()
    intruder, owner = Browser(), Browser()
    intruder.password_sign_in()
    intruder.arrive(fake.agree(linking(intruder, "steam").json()["url"], OTHER_STEAM_ID))
    change("UPDATE drivers SET discord_user_id = '666'")
    copied = intruder.post("/accounts/rotate-token").json()["auth_token"]
    assert use_link(owner, reset_link(owner, mails), end_all_access=True).json()["status"] == "ok"
    assert Browser().sign_in(fake, "steam", OTHER_STEAM_ID).startswith("/account?auth=pending") and intruder.me() is None
    assert Browser().get("/accounts/me", headers={"Authorization": f"Bearer {copied}"}).status_code == 401
    body = mails[-1][2]
    assert "services and the Discord bot were unlinked, connected PCs" in body and "still works" not in body and "geht weiterhin" not in body
    assert [a.detail["service"] for a in rows(AuditEvent, kind="signin.unlinked")] == ["steam"] and rows(DriverIdentity) == []
    assert owner.password_sign_in(password="a new password").status_code == 200
    assert owner.get("/accounts/discord").json()["linked"] is False
    assert owner.arrive(fake.agree(linking(owner, "discord").json()["url"], DISCORD)) == "/account?auth=linked&provider=discord"


def test_everything_ended_for_a_driver_who_never_had_a_password(client, fake, mails, no_limits):  # noqa: F811
    new_driver(fake, "google")
    assert use_link(Browser(), reset_link(Browser(), mails), end_all_access=True).status_code == 200
    browser = Browser()
    assert browser.password_sign_in(password="a new password").status_code == 200 and browser.get("/auth/identities").json()["has_password"]
    assert reset_link(Browser(), mails), "and the mailbox stays the way back"


def test_without_the_box_the_services_stay(client, fake, mails, no_limits):  # noqa: F811
    new_driver(fake, "google")
    use_link(Browser(), reset_link(Browser(), mails))
    assert Browser().sign_in(fake, "google") == "/dashboard"


def test_strangers_do_not_block_somebody_who_is_signed_in(client, fake, mails, monkeypatch):  # noqa: F811
    """K3: wrong sign-ins from outside use up the address, not the driver's own actions; a reset frees the address, too."""
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "login", (100, 900.0))
    account()
    owner = Browser()
    owner.password_sign_in()
    assert [Browser().password_sign_in(password="wrong").status_code for _ in range(11)] == [401] * 10 + [429]
    assert linking(owner, current_password=PASSWORD).status_code == 200
    for path in ("change-password", "set-password"):
        assert owner.post(f"/accounts/{path}", {"email": "max@example.com", "current_password": PASSWORD, "new_password": PASSWORD}).status_code == 200
    assert owner.password_sign_in().status_code == 429
    use_link(Browser(), reset_link(Browser(), mails))
    assert Browser().password_sign_in(password="a new password").status_code == 200


def test_the_mail_names_ai_keys_and_what_it_cannot_know(client, fake, mails, no_limits):  # noqa: F811
    from server.core.database import SessionLocal
    from server.core.models import ApiKey

    driver_id = account()
    with SessionLocal() as db:
        db.add(ApiKey(driver_id=driver_id, key_hash="k", prefix="g16_"))
        db.commit()
    browser = Browser()
    browser.sign_in(fake, "google")
    browser.post("/auth/pending/send-code")
    for said in ("password, 1 AI key.", "a copied client token", "tick the box there", "Passwort, 1 KI-Schlüssel.", "setze dort den Haken"):
        assert said in mails[-1][2], said
    browser.post("/auth/pending/code", {"code": code_in(mails[-1])})
    assert "password, Google, 1 AI key." in mails[-1][2] and "a copied client token" in mails[-1][2]


def test_a_reset_that_ends_everything_says_so_before(client, fake, mails, no_limits):  # noqa: F811
    """K4: also a driver who simply never confirmed his address must know that his PC has to be connected again."""
    account(verified=False)
    token = reset_link(Browser(), mails)
    for said in ("linked sign-in services, the Discord bot, connected PCs and AI keys", "Discord-Bot, verbundene PCs und KI-Schlüssel"):
        assert said in mails[-1][2], said
    use_link(Browser(), token)
    assert "the Discord bot were unlinked" in mails[-1][2] and "Discord-Bot wurden getrennt" in mails[-1][2]
    reset_link(Browser(), mails)
    assert "never confirmed" not in mails[-1][2]


def test_a_code_replaces_the_session_of_the_same_account_only(client, fake, mails, no_limits):  # noqa: F811
    account()
    account("Other", "other@example.com")
    for email, ends in (("max@example.com", True), ("other@example.com", False)):
        browser = Browser()
        browser.password_sign_in(email)
        before = {"Cookie": f"garage16_session={browser.http.cookies.get('garage16_session')}"}
        browser.sign_in(fake, "google" if ends else "discord")
        browser.post("/auth/pending/send-code")
        assert browser.post("/auth/pending/code", {"code": code_in(mails[-1])}).status_code == 200
        assert (Browser().get("/accounts/me", headers=before).status_code == 401) is ends


def test_a_code_in_the_browser_signed_in_to_the_same_unconfirmed_account(client, fake, mails, no_limits):  # noqa: F811
    account(verified=False)
    browser = Browser()
    browser.password_sign_in()
    browser.sign_in(fake, "google")
    browser.post("/auth/pending/send-code")
    assert browser.post("/auth/pending/code", {"code": code_in(mails[-1])}).status_code == 200 and browser.me()["email_verified"]


def test_the_confirmation_mail_names_the_account_and_warns(client, fake, mails):  # noqa: F811
    account("Prepared", verified=False)
    body = next(m[2] for m in mails if "verify your email" in m[1])
    assert '"Prepared"' in body and "Only confirm if you made this account yourself" in body and "nur, wenn du dieses Konto selbst angelegt hast" in body


# ---------------------------------------------------------------- N9: row locks exist on PostgreSQL only

@pytest.mark.skipif(POSTGRES, reason="opt-in: runs on PostgreSQL already")
def test_at_the_same_moment_on_postgresql():
    """The races of the sign-in and the bot's /link in a child pytest on a database of its own."""
    admin_url = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
    if not admin_url:
        pytest.skip("row locks exist on PostgreSQL only — set GARAGE16_TEST_PG_ADMIN_URL (a PostgreSQL superuser URL)")
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = f"g16_signin_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "GARAGE16_DB_URL": make_url(admin_url).set(database=name).render_as_string(hide_password=False)}
        here = "tests/accounts/test_v110_"
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                               f"{here}sign_in_services.py::test_unlinking_both_at_the_same_moment_leaves_one",
                               f"{here}sign_in_services.py::test_two_answers_at_the_same_moment_sign_in_once",
                               f"{here}sign_in_services.py::test_the_same_form_sent_twice_at_once_makes_one_account",
                               f"{here}sign_in_services.py::test_one_discord_id_per_driver",
                               f"{here}client_sign_in.py::test_fetched_once_also_at_the_same_moment"],
                              env=env, capture_output=True, text=True, timeout=300, cwd=ROOT)
        assert done.returncode == 0 and "7 passed" in done.stdout, done.stdout[-3000:] + done.stderr[-1000:]
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
