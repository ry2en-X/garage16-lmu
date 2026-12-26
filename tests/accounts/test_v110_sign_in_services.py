"""V1.1 C2: sign-in with Google, Discord and Steam against local imitations (tests/helpers/sign_in_services.py): the way
there and back, new accounts, accounts that exist already, linking, and the attempts to get into somebody else's account."""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
import sqlalchemy as sa

from tests.helpers.sign_in_services import SITE, FakeServices, install

API = "/api/v1"
STEAM_ID, OTHER_STEAM_ID = "76561198000000001", "76561198000000002"
GOOGLE = {"sub": "1100000000001", "email": "Max@Example.com", "email_verified": True, "name": "Max Google"}
DISCORD = {"id": "200000000000000001", "email": "max@example.com", "verified": True, "global_name": "Max Discord"}
PEOPLE = {"google": GOOGLE, "discord": DISCORD, "steam": STEAM_ID}
FORM = {"accept_terms": True, "confirm_min_age": True}
PASSWORD = "the right password"


@pytest.fixture()
def fake(monkeypatch):
    services = FakeServices()
    install(monkeypatch, services)
    yield services
    services.close()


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


@pytest.fixture()
def no_limits(monkeypatch):
    from server.core.config import settings

    for bucket in list(settings.rate_limits):
        monkeypatch.setitem(settings.rate_limits, bucket, (10_000, 3600.0))


class Browser:
    """A browser with its own cookies. Follows no redirect: the tests look at each step."""

    def __init__(self):
        from fastapi.testclient import TestClient

        from server.main import app

        self.http = TestClient(app, base_url=SITE, follow_redirects=False)

    def get(self, path, **kw):
        return self.http.get(API + path, **kw)

    def post(self, path, json=None, **kw):
        return self.http.post(API + path, json={} if json is None else json, **kw)

    def delete(self, path, json=None, **kw):
        return self.http.request("DELETE", API + path, json=json, **kw)

    def open(self, address):
        return self.http.get(address.removeprefix(SITE))

    def start(self, provider, **params):
        answer = self.get(f"/auth/{provider}/start", params=params)
        assert answer.status_code == 303, answer.text
        return answer.headers["location"]

    def sign_in(self, fake, provider, person=None, **params):
        """Start, agree at the service, come back. Returns where the website sends the browser, without its address."""
        back = fake.agree(self.start(provider, **params), person or PEOPLE[provider])
        return self.arrive(back)

    def arrive(self, back):
        answer = self.open(back)
        assert answer.status_code == 303, answer.text
        location = answer.headers["location"]
        assert location.startswith(SITE + "/"), location
        return location[len(SITE):]

    def me(self):
        answer = self.get("/accounts/me")
        return answer.json() if answer.status_code == 200 else None

    def password_sign_in(self, email="max@example.com", password=PASSWORD):
        return self.post("/accounts/login", {"email": email, "password": password})


def rows(model, **where):
    from server.core.database import SessionLocal

    with SessionLocal() as db:
        found = db.query(model).filter_by(**where).all()
        db.expunge_all()
        return found


def change(statement, **values):
    from server.core.database import engine

    with engine.begin() as conn:
        conn.execute(sa.text(statement), values)


def account(name="Max", email="max@example.com", *, verified=True, password=PASSWORD):
    """An account with a password, as the sign-up form makes it. Returns its id."""
    browser = Browser()
    driver = browser.post("/accounts/register", params={"display_name": name}).json()
    bearer = {"Authorization": f"Bearer {driver['auth_token']}"}
    assert browser.post("/accounts/set-password", {"email": email, "new_password": password}, headers=bearer).status_code == 200
    change("UPDATE drivers SET email_verified = :v, terms_version = :t WHERE id = :i", v=verified, i=driver["driver_id"], t=_terms())
    return driver["driver_id"]


def _terms():
    from server.api.v1.legal import TERMS_VERSION

    return TERMS_VERSION


def new_driver(fake, provider="google", person=None, name="Max"):
    """An account made with a service, signed in in the returned browser."""
    browser = Browser()
    assert browser.sign_in(fake, provider, person) == f"/account?auth=pending&provider={provider}"
    answer = browser.post("/auth/pending/signup", {"display_name": name, **FORM})
    assert answer.status_code == 200 and answer.json()["status"] == "signed_in", answer.text
    return browser


def code_in(mail):
    return re.search(r"^    ([A-Z2-9]{4}-[A-Z2-9]{4})$", mail[2], re.M).group(1)


def error(path):
    return parse_qs(urlsplit(path).query)["auth_error"][0]


def refusal(answer):
    return answer.status_code, answer.json().get("code")


# ---------------------------------------------------------------- not set up

def test_nothing_set_up_is_as_before(client, fake, monkeypatch):
    install(monkeypatch, fake, providers=())
    browser = Browser()
    assert browser.get("/auth/providers").json() == {"providers": [], "client_browser_sign_in": False}
    for path in ("/auth/google/start", "/auth/discord/callback", "/auth/steam/start", "/auth/nobody/start", "/auth/pending"):
        assert browser.get(path).status_code == 404, path
    assert browser.post("/auth/client/start").status_code == browser.post("/auth/client/poll", {"poll_token": "x" * 40}).status_code == 404
    assert fake.requests == []


def test_a_service_needs_both_values_and_half_of_it_is_reported(client, fake, monkeypatch):
    from server.core.config import settings, warn_about_questionable_client_facing_urls

    assert [p["id"] for p in Browser().get("/auth/providers").json()["providers"]] == ["google", "discord", "steam"]
    monkeypatch.setattr(settings, "google_client_secret", None)
    assert [p["id"] for p in Browser().get("/auth/providers").json()["providers"]] == ["discord", "steam"]
    assert Browser().get("/auth/google/start").status_code == 404
    said = "\n".join(warn_about_questionable_client_facing_urls(settings))
    assert "GARAGE16_GOOGLE_CLIENT_SECRET is missing" in said and "DISCORD" not in said


# ---------------------------------------------------------------- the way there and back

def test_the_address_of_the_service(client, fake):
    """state, PKCE, nonce and scopes; the way back comes from GARAGE16_FRONTEND_URL, whatever Host says."""
    browser = Browser()
    seen = {}
    for provider in ("google", "discord", "steam"):
        answer = browser.get(f"/auth/{provider}/start", headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example"})
        assert "evil.example" not in answer.headers["location"] and answer.headers["cache-control"] == "no-store"
        cookie = answer.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie and "path=/api/v1/auth" in cookie
        seen[provider] = {k: v[0] for k, v in parse_qs(urlsplit(answer.headers["location"]).query).items()}
    for provider in ("google", "discord"):
        asked = seen[provider]
        assert asked["response_type"] == "code" and asked["code_challenge_method"] == "S256" and len(asked["code_challenge"]) == 43
        assert asked["redirect_uri"] == f"{SITE}/api/v1/auth/{provider}/callback" and len(asked["state"]) >= 43
    assert seen["google"]["scope"] == "openid email profile" and len(seen["google"]["nonce"]) == 43
    assert seen["discord"]["scope"] == "identify email" and "nonce" not in seen["discord"]
    assert seen["steam"]["openid.realm"] == SITE and seen["steam"]["openid.return_to"].startswith(f"{SITE}/api/v1/auth/steam/callback?state=")
    assert len({s.get("state") or s["openid.return_to"] for s in seen.values()}) == 3


def test_the_cookies_are_secure_on_the_live_server(client, fake, monkeypatch):
    from server.core.config import settings

    monkeypatch.setattr(settings, "require_https", True)
    answer = Browser().get("/auth/google/start", headers={"X-Forwarded-Proto": "https"})
    assert "secure" in answer.headers["set-cookie"].lower()


@pytest.mark.parametrize("provider", ["google", "discord"])
def test_a_new_driver_and_his_second_sign_in(client, fake, mails, provider):
    from server.core.models import AuditEvent, Driver, DriverIdentity

    browser = Browser()
    assert browser.sign_in(fake, provider, return_to="/leaderboard/monza?x=1") == f"/account?auth=pending&provider={provider}"
    assert browser.me() is None and rows(Driver) == [], "no account before the form"
    shown = browser.get("/auth/pending").json()
    assert (shown["stage"], shown["email"], shown["email_needed"]) == ("signup", "max@example.com", False)
    made = browser.post("/auth/pending/signup", {"display_name": "  Max   M ", "email": "other@example.com", **FORM})
    assert made.json() | {"driver_id": 0} == {"status": "signed_in", "created": True, "linked": False, "driver_id": 0,
                                              "display_name": "Max M", "return_to": "/leaderboard/monza?x=1"}
    me = browser.me()
    assert me["email"] == "max@example.com" and me["email_verified"] and not me["terms_required"], "the service's address, not the typed one"
    [driver], [identity] = rows(Driver), rows(DriverIdentity)
    assert driver.password_hash is None and driver.discord_user_id is None
    assert identity.provider == provider and identity.subject == (GOOGLE["sub"] if provider == "google" else DISCORD["id"])
    assert browser.get("/auth/pending").status_code == 404 and mails == []
    assert [(a.kind, a.detail["service"]) for a in rows(AuditEvent) if a.kind.startswith("signin")] == [("signin.created", provider)]

    again = Browser()
    assert again.sign_in(fake, provider) == "/dashboard" and again.me()["driver_id"] == driver.id
    assert len(rows(Driver)) == 1


def test_a_new_steam_driver_confirms_his_email_first(client, fake, mails):
    from server.core.models import Driver

    browser = Browser()
    browser.sign_in(fake, "steam")
    assert browser.get("/auth/pending").json()["email_needed"] is True
    assert browser.post("/auth/pending/signup", {"display_name": "Max", **FORM}).status_code == 400, "an address is needed"
    answer = browser.post("/auth/pending/signup", {"display_name": "Max", "email": " Max@Example.com ", **FORM})
    assert answer.json()["status"] == "code_sent" and rows(Driver) == [] and browser.me() is None, "no account before the code"
    assert mails[-1][0] == "max@example.com" and "Steam" in mails[-1][2] and browser.get("/auth/pending").json()["stage"] == "code"
    done = browser.post("/auth/pending/code", {"code": code_in(mails[-1]).lower().replace("-", " ")})
    assert done.json()["created"] is True and browser.me()["email_verified"] is True
    assert Browser().sign_in(fake, "steam") == "/dashboard"


@pytest.mark.parametrize("how", ["wrong", "missing", "twice", "used", "expired", "other browser", "other service", "no cookie"])
def test_a_state_counts_once_in_the_browser_that_got_it(client, fake, how):
    new_driver(fake)
    browser = Browser()
    back = fake.agree(browser.start("google"), GOOGLE)
    asked = len(fake.requests)
    if how == "wrong":
        back = re.sub(r"state=.*", "state=" + "A" * 43, back)
    elif how == "missing":
        back = back.split("&state=")[0]
    elif how == "twice":
        back += "&state=" + "A" * 43
    elif how == "used":
        assert browser.arrive(back) == "/dashboard"
        asked = len(fake.requests)
        browser.http.cookies.delete("garage16_session")
        browser.http.cookies.set("garage16_sign_in", "kept", domain="garage16.test", path="/api/v1/auth")
    elif how == "expired":
        change("UPDATE sign_in_flows SET expires_at = :t", t=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1))
    elif how == "other browser":
        browser = Browser()
        browser.start("google")
    elif how == "other service":
        back = back.replace("/google/callback", "/discord/callback")
    elif how == "no cookie":
        browser = Browser()
    assert error(browser.arrive(back)) == "state" and browser.me() is None
    assert len(fake.requests) == asked, "the service is not even asked"


def test_the_state_of_a_used_sign_in_is_refused_with_its_own_cookie(client, fake):
    new_driver(fake)
    browser = Browser()
    first = browser.start("google")
    cookie = browser.http.cookies.get("garage16_sign_in")
    assert browser.arrive(fake.agree(first, GOOGLE)) == "/dashboard"
    late = Browser()
    late.http.cookies.set("garage16_sign_in", cookie, domain="garage16.test", path="/api/v1/auth")
    assert error(late.arrive(fake.agree(first, GOOGLE))) == "state" and late.me() is None


def test_two_answers_at_the_same_moment_sign_in_once(client, fake):
    new_driver(fake)
    browser = Browser()
    address = browser.start("google")
    cookie = {"Cookie": f"garage16_sign_in={browser.http.cookies.get('garage16_sign_in')}"}
    backs = [fake.agree(address, GOOGLE) for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        ends = list(pool.map(lambda b: Browser().http.get(b.removeprefix(SITE), headers=cookie).headers["location"], backs))
    assert sorted(e.removeprefix(SITE).split("?")[0] for e in ends) == ["/account"] * 3 + ["/dashboard"]


@pytest.mark.parametrize("provider", ["google", "discord", "steam"])
def test_cancelled_at_the_service(client, fake, provider):
    browser = Browser()
    asked = {k: v[0] for k, v in parse_qs(urlsplit(browser.start(provider)).query).items()}
    back = (asked["openid.return_to"] + "&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0&openid.mode=cancel" if provider == "steam"
            else f"{asked['redirect_uri']}?error=access_denied&error_description=<script>&state={asked['state']}")
    assert browser.arrive(back) == f"/account?auth_error=cancelled&provider={provider}"
    assert fake.requests == [] and browser.get("/auth/pending").status_code == 404


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example", "/\\evil.example", "\\\\evil.example", "javascript:alert(1)",
                                    "/x\r\nSet-Cookie: a=b", "/x y", "evil", "/api/v1/accounts/logout", "/" + "x" * 400, "@evil.example"])
def test_the_way_back_never_leaves_the_website(client, fake, target):
    new_driver(fake)
    assert Browser().sign_in(fake, "google", return_to=target) == "/dashboard"


def test_the_way_back_keeps_a_page_of_the_website(client, fake):
    new_driver(fake)
    assert Browser().sign_in(fake, "google", return_to="/account#connect=ABCD-EFGH") == "/account#connect=ABCD-EFGH"


@pytest.mark.parametrize("problem", ["500", "429", "400", "302", "down", "garbage", "a list", "huge", "cut off"])
def test_the_service_does_not_answer_as_it_should(client, fake, caplog, monkeypatch, problem):
    from server.accounts import sign_in_services

    browser = Browser()
    back = {p: None for p in ("google", "discord", "steam")}
    caplog.set_level(logging.DEBUG)
    for provider in back:
        address = fake.agree(browser.start(provider), PEOPLE[provider])
        if problem.isdigit():
            fake.status = int(problem)
        elif problem == "down":
            for name in ("GOOGLE_TOKEN", "DISCORD_TOKEN"):
                monkeypatch.setattr(sign_in_services, name, "http://127.0.0.1:9/x")
            if provider == "steam":
                continue
        else:
            fake.raw = {"garbage": b"<html>", "a list": b"[]", "huge": b"x" * 400_000, "cut off": b"{"}[problem]
        answer = browser.arrive(address)
        fake.status = fake.raw = None
        wanted = {"500": "unavailable", "429": "unavailable", "302": "unavailable", "down": "unavailable", "huge": "unavailable"}.get(problem, "refused")
        assert error(answer) == wanted, provider
        assert browser.me() is None and browser.get("/auth/pending").status_code == 404
    assert not any("/elsewhere" in path for path, _form in fake.requests), "a redirect is not followed: it would carry the secret"
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("garage16"))
    assert "Sign-in with" in ours and not any(secret in ours for secret in ("client-secret", "code-", "access-")), "no code, token or secret in the log"


def test_steam_not_reachable(client, fake, monkeypatch):
    from server.accounts import sign_in_services

    browser = Browser()
    address = browser.start("steam")
    monkeypatch.setattr(sign_in_services, "STEAM_LOGIN", "http://127.0.0.1:9/login")
    back = fake.steam_answer(parse_qs(urlsplit(address).query)["openid.return_to"][0], STEAM_ID, op_endpoint="http://127.0.0.1:9/login")
    assert error(browser.arrive(back)) == "unavailable"


@pytest.mark.parametrize("claims", [{"iss": "https://evil.example"}, {"aud": "another-client"}, {"aud": ["google-client", "another"]}, {"azp": "another"},
                                    {"exp": 1}, {"exp": None}, {"exp": True}, {"exp": "9999999999"}, {"nonce": "x"}, {"nonce": None},
                                    {"sub": None}, {"sub": ""}, {"sub": 5}, {"sub": "a b"}])
def test_an_id_token_for_somebody_or_something_else(client, fake, claims):
    new_driver(fake)
    fake.change_claims = claims
    browser = Browser()
    assert error(browser.sign_in(fake, "google")) == "refused" and browser.me() is None


# ---------------------------------------------------------------- Steam's answer

def _steam(browser):
    return parse_qs(urlsplit(browser.start("steam")).query)["openid.return_to"][0]


def test_a_made_up_steam_answer(client, fake, mails):
    """Every field right, but Steam never signed it."""
    browser = Browser()
    assert error(browser.arrive(fake.steam_answer(_steam(browser), STEAM_ID, by_steam=False))) == "refused"
    assert fake.requests[-1][1]["openid.mode"] == "check_authentication", "Steam itself was asked"


def test_a_real_steam_answer_with_another_id_put_in(client, fake):
    browser = Browser()
    back = fake.steam_answer(_steam(browser), STEAM_ID)
    assert error(browser.arrive(back.replace(STEAM_ID, OTHER_STEAM_ID))) == "refused"


def test_a_steam_answer_counts_once(client, fake):
    browser = Browser()
    first = fake.steam_answer(_steam(browser), STEAM_ID, response_nonce=(nonce := datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "abc"))
    cookie = browser.http.cookies.get("garage16_sign_in")
    assert browser.arrive(first).startswith("/account?auth=pending")
    thief = Browser()
    thief.http.cookies.set("garage16_sign_in", cookie, domain="garage16.test", path="/api/v1/auth")
    assert error(thief.arrive(first)) == "state", "the same answer again"
    other = Browser()
    assert error(other.arrive(fake.steam_answer(_steam(other), STEAM_ID, response_nonce=nonce))) == "refused", "the same nonce with another state"


@pytest.mark.parametrize("change_field", [
    {"return_to": "https://evil.example/api/v1/auth/steam/callback?state=x"}, {"op_endpoint": "https://evil.example/openid/login"},
    {"mode": "setup_needed"}, {"ns": "http://openid.net/signon/1.1"}, {"signed": "signed,op_endpoint,return_to,response_nonce,assoc_handle"},
    {"identity": f"https://steamcommunity.com/openid/id/{OTHER_STEAM_ID}"},
    {"response_nonce": "2020-01-01T00:00:00Zabc"}, {"response_nonce": "2999-01-01T00:00:00Zabc"}, {"response_nonce": "2026-13-99T00:00:00Zabc"},
    {"response_nonce": "abc"}, {"response_nonce": ""},
    *({"claimed_id": c, "identity": c} for c in (f"https://evil.example/openid/id/{STEAM_ID}", f"https://steamcommunity.com/openid/id/{STEAM_ID}/x",
                                                 f"https://steamcommunity.com/openid/id/{STEAM_ID}\n", f"https://steamcommunity.com.evil.example/openid/id/{STEAM_ID}",
                                                 "https://steamcommunity.com/openid/id/1", "https://steamcommunity.com/openid/id/7656119٣٣٣٣٣٣٣٣٣٣"))])
def test_a_steam_answer_for_somewhere_else(client, fake, change_field):
    """Signed by the service all the same: a foreign return_to, another service, an unsigned or strange SteamID, an old answer."""
    browser = Browser()
    return_to = _steam(browser)
    given = dict(change_field)
    back = fake.steam_answer(return_to, STEAM_ID, **given)
    assert error(browser.arrive(back)) == "refused" and browser.get("/auth/pending").status_code == 404


def test_a_steam_answer_of_another_sign_in(client, fake):
    """return_to with the state of the attacker's own sign-in, the address with the victim's."""
    attacker, victim = Browser(), Browser()
    foreign, own = _steam(attacker), _steam(victim)
    back = fake.steam_answer(foreign, STEAM_ID)
    assert error(victim.arrive(back.replace(foreign, own, 1))) == "refused" and victim.me() is None


def test_a_steam_parameter_sent_twice(client, fake):
    browser = Browser()
    back = fake.steam_answer(_steam(browser), STEAM_ID) + "&" + urlencode({"openid.claimed_id": f"https://steamcommunity.com/openid/id/{OTHER_STEAM_ID}"})
    assert error(browser.arrive(back)) == "refused"


def test_steams_older_http_form_of_the_id(client, fake):
    browser = Browser()
    claimed = f"http://steamcommunity.com/openid/id/{STEAM_ID}"
    assert browser.arrive(fake.steam_answer(_steam(browser), STEAM_ID, claimed_id=claimed, identity=claimed)).startswith("/account?auth=pending")


# ---------------------------------------------------------------- conditions for a new account

def test_terms_age_and_name(client, fake, no_limits):
    from server.core.models import Driver

    account("Taken", "taken@example.com")
    browser = Browser()
    browser.sign_in(fake, "google")
    for form in ({"accept_terms": False, "confirm_min_age": True}, {"accept_terms": True, "confirm_min_age": False}, {}):
        assert browser.post("/auth/pending/signup", {"display_name": "Max", **form}).status_code == 400
    assert browser.post("/auth/pending/signup", {"display_name": "TAKEN", **FORM}).status_code == 409
    assert browser.post("/auth/pending/signup", {"display_name": "Admin", **FORM}).status_code == 400
    assert len(rows(Driver)) == 1
    assert browser.post("/auth/pending/signup", {"display_name": "Max", **FORM}).status_code == 200


def test_a_closed_server_stays_closed(client, fake, monkeypatch, no_limits):
    from server.core.config import settings

    account(verified=True)
    monkeypatch.setattr(settings, "registration_secret", "only for friends")
    monkeypatch.setattr(settings, "open_registration", False)
    stranger = Browser()
    stranger.sign_in(fake, "steam")
    form = {"display_name": "Stranger", "email": "stranger@example.com", **FORM}
    assert stranger.post("/auth/pending/signup", form).status_code == 403
    assert stranger.post("/auth/pending/signup", form, headers={"X-Registration-Secret": "guessed"}).status_code == 403
    assert stranger.post("/auth/pending/signup", form, headers={"X-Registration-Secret": "only for friends"}).json()["status"] == "code_sent"


def test_sign_up_with_a_service_shares_the_limit_of_the_sign_up_form(client, fake, monkeypatch):
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "register", (1, 3600.0))
    new_driver(fake)
    browser = Browser()
    browser.sign_in(fake, "discord", {**DISCORD, "email": "second@example.com"})
    assert browser.post("/auth/pending/signup", {"display_name": "Second", **FORM}).status_code == 429


def test_the_limit_of_starts_ends_on_a_page_not_in_json(client, fake, monkeypatch):
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "auth_start", (1, 900.0))
    browser = Browser()
    browser.start("google")
    assert browser.start("google") == f"{SITE}/account?auth_error=too_many&provider=google"


@pytest.mark.parametrize("provider,person", [
    ("google", {**GOOGLE, "email_verified": False}), ("google", {**GOOGLE, "email_verified": "true"}), ("google", {**GOOGLE, "email_verified": None}),
    ("discord", {**DISCORD, "verified": False}), ("discord", {**DISCORD, "verified": 1}), ("discord", {"id": DISCORD["id"], "email": "max@example.com"}),
    ("discord", {**DISCORD, "email": None}), ("discord", {**DISCORD, "email": "max@example.com\r\nBcc: x@example.com"})])
def test_an_address_the_service_did_not_confirm_counts_for_nothing(client, fake, mails, provider, person):
    """Somebody enters the victim's address at Google or Discord and never confirms it there."""
    account()
    mails.clear()
    browser = Browser()
    browser.sign_in(fake, provider, person)
    shown = browser.get("/auth/pending").json()
    assert (shown["stage"], shown["email"], shown["email_needed"]) == ("signup", None, True), "treated like Steam, no hint at the account"
    assert refusal(browser.post("/auth/pending/send-code")) == (409, "no_mailbox") and mails == []


def test_the_form_does_not_tell_who_is_registered(client, fake, mails, no_limits):
    account()
    answers = []
    for email in ("max@example.com", "nobody@example.com"):
        browser = Browser()
        browser.sign_in(fake, "steam", OTHER_STEAM_ID)
        sent = browser.post("/auth/pending/signup", {"display_name": "New", "email": email, **FORM})
        shown = browser.get("/auth/pending").json()
        wrong = browser.post("/auth/pending/code", {"code": "AAAA-AAAA"})
        answers.append((sent.status_code, sent.json(), {k: v for k, v in shown.items() if k not in ("email", "expires_in")}, wrong.status_code, wrong.json()["code"]))
    assert answers[0] == answers[1]
    assert "links Steam to it" in mails[-2][2] and "new Garage16 account" in mails[-1][2], "only the mailbox learns it"


def test_a_name_taken_while_the_code_was_on_its_way(client, fake, mails, no_limits):
    browser = Browser()
    browser.sign_in(fake, "steam")
    browser.post("/auth/pending/signup", {"display_name": "Max", "email": "max@example.com", **FORM})
    code = code_in(mails[-1])
    account("Max", "faster@example.com")
    assert refusal(browser.post("/auth/pending/code", {"code": code})) == (409, "name_taken")
    shown = browser.get("/auth/pending").json()
    assert shown["stage"] == "signup" and shown["email_needed"] is False, "the address is confirmed, only another name is needed"
    assert browser.post("/auth/pending/signup", {"display_name": "Max 2", **FORM}).json()["status"] == "signed_in"


def test_an_email_taken_while_the_form_was_open(client, fake, no_limits):
    browser = Browser()
    browser.sign_in(fake, "google")
    account()
    assert refusal(browser.post("/auth/pending/signup", {"display_name": "Second", **FORM})) == (409, "existing_account")


def test_the_same_form_sent_twice_at_once_makes_one_account(client, fake, no_limits):
    from server.core.models import Driver, DriverIdentity

    browser = Browser()
    browser.sign_in(fake, "google")
    cookie = {"Cookie": f"garage16_sign_in_pending={browser.http.cookies.get('garage16_sign_in_pending')}"}
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda i: Browser().post("/auth/pending/signup", {"display_name": f"Max {i}", **FORM}, headers=cookie).status_code, range(4)))
    assert codes.count(200) == 1 and set(codes) <= {200, 404, 409}, codes
    assert len(rows(Driver)) == len(rows(DriverIdentity)) == 1


# ---------------------------------------------------------------- the email has an account already

def test_an_existing_account_is_never_joined_silently(client, fake, mails):
    from server.core.models import DriverIdentity

    account()
    mails.clear()
    for provider in ("google", "discord"):
        browser = Browser()
        assert browser.sign_in(fake, provider) == f"/account?auth=pending&provider={provider}"
        assert browser.me() is None and browser.get("/auth/pending").json()["stage"] == "existing_account"
    assert rows(DriverIdentity) == [] and mails == []


def test_joined_after_signing_in_as_always(client, fake, mails):
    driver_id = account()
    browser = Browser()
    browser.sign_in(fake, "google")
    assert browser.post("/auth/pending/link").status_code == 401
    assert browser.password_sign_in().status_code == 200
    answer = browser.post("/auth/pending/link")
    assert answer.json()["linked"] is True and "Google was linked" in mails[-1][2]
    assert Browser().sign_in(fake, "google") == "/dashboard"
    assert browser.password_sign_in().status_code == 200, "the password stays"
    again = Browser()
    again.sign_in(fake, "google")
    assert again.me()["driver_id"] == driver_id


def test_joined_with_another_service_of_the_account(client, fake):
    """The unfinished Discord sign-in survives the sign-in with Google."""
    new_driver(fake, "google")
    browser = Browser()
    browser.sign_in(fake, "discord")
    assert browser.sign_in(fake, "google") == "/dashboard"
    assert browser.post("/auth/pending/link").status_code == 200
    assert Browser().sign_in(fake, "discord") == "/dashboard"


def test_not_joined_to_somebody_elses_account(client, fake):
    """The attacker is signed in to his own account and holds a sign-in that belongs to the victim's."""
    from server.core.models import DriverIdentity

    account()
    account("Attacker", "attacker@example.com")
    browser = Browser()
    browser.sign_in(fake, "discord")
    browser.password_sign_in("attacker@example.com")
    assert refusal(browser.post("/auth/pending/link")) == (409, "other_account") and rows(DriverIdentity) == []


def test_joined_with_a_code_from_the_mailbox(client, fake, mails):
    driver_id = account()
    browser = Browser()
    browser.sign_in(fake, "discord")
    assert browser.post("/auth/pending/send-code").json()["status"] == "code_sent"
    to, _subject, body = mails[-1]
    assert to == "max@example.com" and "Whoever enters this code can sign in to YOUR account" in body and "DEINEM Konto" in body
    code = code_in(mails[-1])
    assert refusal(Browser().post("/auth/pending/code", {"code": code})) == (404, "no_pending"), "only in the browser that started"
    answer = browser.post("/auth/pending/code", {"code": code})
    assert answer.json()["linked"] is True and browser.me()["driver_id"] == driver_id
    assert Browser().password_sign_in().status_code == 200, "a confirmed account keeps its password"
    assert refusal(browser.post("/auth/pending/code", {"code": code})) == (404, "no_pending")


def test_guessing_the_code(client, fake, mails, no_limits):
    account()
    browser = Browser()
    browser.sign_in(fake, "discord")
    browser.post("/auth/pending/send-code")
    code = code_in(mails[-1])
    answers = [refusal(browser.post("/auth/pending/code", {"code": "AAAA-AAAA"})) for _ in range(5)]
    assert answers == [(400, "wrong_code")] * 4 + [(409, "code_ended")]
    assert refusal(browser.post("/auth/pending/code", {"code": code})) == (409, "code_ended"), "the right one is over, too"
    browser.post("/auth/pending/send-code")
    assert browser.post("/auth/pending/code", {"code": code}).status_code == 400, "an older code"
    assert browser.post("/auth/pending/code", {"code": code_in(mails[-1])}).status_code == 200


def test_codes_per_mailbox_are_limited(client, fake, mails):
    from server.core.rate_limit import reset_all

    account()
    reset_all()      # the confirmation mail of the account counts too since V1.1.2
    mails.clear()
    codes = []
    for person in range(4):
        browser = Browser()
        browser.sign_in(fake, "discord", {**DISCORD, "id": f"20000000000000001{person}"})
        codes.append(browser.post("/auth/pending/send-code").status_code)
    assert codes == [200, 200, 200, 429] and len(mails) == 3


def test_an_account_somebody_prepared_with_this_address(client, fake, mails, no_limits):
    """Pre-hijacking: the attacker signs up with the victim's address and waits. When the victim arrives with Google and
    proves the mailbox, nothing the attacker holds opens the account any more."""
    from server.core.models import Driver, DriverIdentity

    attacker = Browser()
    made = attacker.post("/accounts/register", params={"display_name": "Prepared"}).json()
    bearer = {"Authorization": f"Bearer {made['auth_token']}"}
    attacker.post("/accounts/set-password", {"email": "max@example.com", "new_password": PASSWORD}, headers=bearer)
    change("UPDATE drivers SET terms_version = :t, discord_user_id = '666'", t=_terms())
    attacker.password_sign_in()
    assert attacker.post("/auth/steam/link", {"current_password": PASSWORD}).status_code == 200
    address = attacker.post("/auth/steam/link", {"current_password": PASSWORD}).json()["url"]
    assert attacker.arrive(fake.agree(address, OTHER_STEAM_ID)) == "/account?auth=linked&provider=steam"

    victim = Browser()
    victim.sign_in(fake, "google")
    assert victim.get("/auth/pending").json()["stage"] == "existing_account"
    victim.post("/auth/pending/send-code")
    assert victim.post("/auth/pending/code", {"code": code_in(mails[-1])}).status_code == 200
    assert victim.me()["email_verified"] is True

    assert attacker.me() is None and attacker.password_sign_in().status_code == 401
    assert attacker.get("/accounts/me", headers=bearer).status_code == 401, "his PC"
    assert Browser().sign_in(fake, "steam", OTHER_STEAM_ID).startswith("/account?auth=pending"), "his Steam account"
    assert [i.provider for i in rows(DriverIdentity)] == ["google"] and rows(Driver)[0].discord_user_id is None


def test_the_mail_server_is_down(client, fake, monkeypatch):
    from server.accounts import email_provider

    class Down:
        def send(self, **_kw):
            raise OSError("connection refused")

    monkeypatch.setattr(email_provider, "get_email_provider", lambda: Down())
    account()
    browser = Browser()
    browser.sign_in(fake, "google")
    assert refusal(browser.post("/auth/pending/send-code")) == (503, "mail_failed")


def test_leaving_it(client, fake):
    from server.core.models import SignInFlow

    browser = Browser()
    browser.sign_in(fake, "google")
    assert browser.delete("/auth/pending").status_code == 200 and browser.get("/auth/pending").status_code == 404
    assert rows(SignInFlow, kind="pending") == [] and browser.delete("/auth/pending").status_code == 200


# ---------------------------------------------------------------- locked drivers

def test_a_locked_driver_gets_in_nowhere(client, fake, mails, no_limits):
    driver_id = new_driver(fake, "google").me()["driver_id"]
    waiting = Browser()
    waiting.sign_in(fake, "discord")
    waiting.post("/auth/pending/send-code")
    change("UPDATE drivers SET is_locked = :yes WHERE id = :i", yes=True, i=driver_id)
    browser = Browser()
    assert browser.sign_in(fake, "google") == "/account?auth_error=locked&provider=google" and browser.me() is None
    assert refusal(waiting.post("/auth/pending/code", {"code": code_in(mails[-1])})) == (403, "locked") and waiting.me() is None


# ---------------------------------------------------------------- linking on the account page

def linking(browser, provider="discord", **body):
    return browser.post(f"/auth/{provider}/link", body)


def test_link_and_unlink(client, fake, mails, no_limits):
    from server.core.models import AuditEvent, DriverIdentity

    account()
    browser, elsewhere = Browser(), Browser()
    browser.password_sign_in()
    elsewhere.password_sign_in()
    assert browser.arrive(fake.agree(linking(browser).json()["url"], DISCORD)) == "/account?auth=linked&provider=discord"
    ways = browser.get("/auth/identities").json()
    assert ways["has_password"] and ways["proven"] and [(i["provider"], i["can_unlink"]) for i in ways["linked"]] == [("discord", True)]
    assert [p["id"] for p in ways["can_link"]] == ["google", "steam"]
    assert refusal(linking(browser)) == (409, "provider_linked")
    assert "Discord was linked" in mails[-1][2] and "Discord wurde mit" in mails[-1][2]
    assert browser.delete("/auth/discord/link").json()["status"] == "unlinked"
    assert "Discord was unlinked" in mails[-1][2] and rows(DriverIdentity) == []
    assert browser.me() is not None and elsewhere.me() is None, "other browsers may have come in through it"
    assert [a.kind for a in rows(AuditEvent) if a.kind.startswith("signin")] == ["signin.linked", "signin.unlinked"]
    assert refusal(browser.delete("/auth/discord/link")) == (404, "not_linked")


def test_a_session_left_open_is_not_enough_to_change_the_ways_in(client, fake, no_limits):
    account()
    browser = Browser()
    browser.password_sign_in()
    change("UPDATE sessions SET reauth_at = :t", t=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=11))
    assert refusal(linking(browser)) == (403, "reauth_required")
    assert refusal(linking(browser, current_password="wrong")) == (401, "wrong_password")
    assert linking(browser, current_password=PASSWORD).status_code == 200


def test_guessing_the_password_there_is_limited_like_signing_in(client, fake, monkeypatch):
    from server.core.config import settings

    monkeypatch.setitem(settings.rate_limits, "session_password", (3, 900.0))
    account()
    browser = Browser()
    browser.password_sign_in()
    assert [linking(browser, current_password="wrong").status_code for _ in range(4)] == [401, 401, 401, 429]
    assert linking(browser, current_password=PASSWORD).status_code == 429


def test_a_pcs_token_cannot_change_the_ways_in(client, fake):
    made = client.post(f"{API}/accounts/register", params={"display_name": "Old"}).json()
    bearer = {"Authorization": f"Bearer {made['auth_token']}"}
    browser = Browser()
    assert refusal(browser.post("/auth/google/link", headers=bearer)) == (403, "session_required")
    assert refusal(browser.delete("/auth/google/link", headers=bearer)) == (403, "session_required")
    assert browser.post("/auth/google/link").status_code == 401


def test_a_window_of_the_desktop_app_has_proven_nothing(client, fake):
    account()
    made = Browser()
    made.password_sign_in()
    token = made.post("/accounts/rotate-token").json()["auth_token"]
    opened = made.post("/accounts/app-session", headers={"Authorization": f"Bearer {token}"}).json()["session_token"]
    window = Browser()
    window.http.cookies.set("garage16_session", opened, domain="garage16.test", path="/")
    assert window.me() is not None and refusal(linking(window)) == (403, "reauth_required")


def test_another_website_cannot_start_or_undo_a_link(client, fake):
    account()
    browser = Browser()
    browser.password_sign_in()
    for headers in ({"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"}):
        assert browser.post("/auth/discord/link", headers=headers).status_code == 403
        assert browser.delete("/auth/discord/link", headers=headers).status_code == 403
        assert browser.post("/auth/pending/link", headers=headers).status_code == 403
    assert browser.post("/auth/discord/link", headers={"Origin": SITE, "Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_the_attackers_discord_is_not_linked_to_the_victims_account(client, fake):
    """Linking CSRF: the attacker starts at his account, agrees, and gets the victim to open the address that comes back."""
    from server.core.models import DriverIdentity

    account()
    account("Attacker", "attacker@example.com")
    attacker, victim = Browser(), Browser()
    attacker.password_sign_in("attacker@example.com")
    victim.password_sign_in()
    victim.start("google")
    back = fake.agree(linking(attacker).json()["url"], DISCORD)
    assert error(victim.arrive(back)) == "state" and rows(DriverIdentity) == []


@pytest.mark.parametrize("change_session", ["signed out", "another driver", "another session"])
def test_the_link_belongs_to_the_session_that_asked(client, fake, change_session):
    from server.core.models import DriverIdentity

    account()
    account("Other", "other@example.com")
    browser = Browser()
    browser.password_sign_in()
    back = fake.agree(linking(browser).json()["url"], DISCORD)
    if change_session == "signed out":
        browser.post("/accounts/logout")
    else:
        browser.password_sign_in("other@example.com" if change_session == "another driver" else "max@example.com")
    assert browser.arrive(back) == "/account?auth_error=session&provider=discord&purpose=link" and rows(DriverIdentity) == []


def test_a_service_linked_to_another_driver_stays_there(client, fake, no_limits):
    owner = new_driver(fake, "discord").me()["driver_id"]
    account("Second", "second@example.com")
    browser = Browser()
    browser.password_sign_in("second@example.com")
    assert error(browser.arrive(fake.agree(linking(browser).json()["url"], DISCORD))) == "already_linked"
    again = Browser()
    again.sign_in(fake, "discord")
    assert again.me()["driver_id"] == owner


def test_the_last_way_in_stays(client, fake, monkeypatch, no_limits):
    browser = new_driver(fake, "google")
    assert browser.get("/auth/identities").json()["linked"][0]["can_unlink"] is False
    assert refusal(browser.delete("/auth/google/link")) == (409, "last_way")
    browser.arrive(fake.agree(linking(browser, "steam").json()["url"], STEAM_ID))
    install(monkeypatch, fake, providers=("google", "discord"))
    assert refusal(browser.delete("/auth/google/link")) == (409, "last_way"), "Steam is switched off, so it is no way in"
    assert browser.delete("/auth/steam/link").status_code == 200, "a service that is off can be unlinked"


@pytest.mark.parametrize("_round", range(3))
def test_unlinking_both_at_the_same_moment_leaves_one(client, fake, no_limits, _round):
    from server.core.models import DriverIdentity

    browser = new_driver(fake, "google")
    browser.arrive(fake.agree(linking(browser, "steam").json()["url"], STEAM_ID))
    cookie = {"Cookie": f"garage16_session={browser.http.cookies.get('garage16_session')}"}
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda p: Browser().delete(f"/auth/{p}/link", headers=cookie).status_code, ("google", "steam")))
    assert codes == [200, 409] and len(rows(DriverIdentity)) == 1


# ---------------------------------------------------------------- accounts without a password

def _later():
    change("UPDATE sessions SET reauth_at = :t", t=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=11))


def test_deleting_an_account_without_a_password_needs_the_service_again(client, fake, mails):
    from server.core.models import Driver, DriverIdentity

    browser = new_driver(fake, "google")
    _later()
    assert refusal(browser.delete("/accounts/me")) == (403, "reauth_required") and len(rows(Driver)) == 1
    url = browser.post("/auth/google/reauth", {"return_to": "/account?delete=1"}).json()["url"]
    assert error(browser.arrive(fake.agree(url, {**GOOGLE, "sub": "another"}))) == "wrong_account"
    assert browser.delete("/accounts/me").status_code == 403
    url = browser.post("/auth/google/reauth", {"return_to": "/account?delete=1"}).json()["url"]
    assert browser.arrive(fake.agree(url, GOOGLE)) == "/account?delete=1"
    assert browser.get("/auth/identities").json()["proven"] is True
    assert browser.delete("/accounts/me").status_code == 204 and rows(Driver) == rows(DriverIdentity) == []
    assert Browser().sign_in(fake, "google").startswith("/account?auth=pending"), "the Google account is free again"


def test_proving_with_a_service_that_is_not_linked(client, fake):
    browser = new_driver(fake, "google")
    assert refusal(browser.post("/auth/discord/reauth")) == (404, "not_linked")


def test_a_password_can_be_set_later(client, fake, mails, no_limits):
    browser = new_driver(fake, "google")
    _later()
    body = {"email": "max@example.com", "new_password": PASSWORD}
    assert refusal(browser.post("/accounts/set-password", body)) == (403, "reauth_required")
    browser.arrive(fake.agree(browser.post("/auth/google/reauth").json()["url"], GOOGLE))
    assert browser.post("/accounts/set-password", body).status_code == 200
    assert browser.me()["email_verified"] is True and "password of your Garage16 account was changed" in mails[-1][2]
    assert Browser().password_sign_in().status_code == 200
    assert browser.delete("/auth/google/link").status_code == 200, "now the service is not the last way"


def test_forgot_password_helps_when_the_service_is_gone(client, fake, mails, monkeypatch, no_limits):
    new_driver(fake, "google")
    install(monkeypatch, fake, providers=())
    browser = Browser()
    browser.post("/accounts/password-reset/request", {"email": "max@example.com"})
    token = re.search(r"token=(\S+)", mails[-1][2]).group(1)
    assert browser.post("/accounts/password-reset/confirm", {"token": token, "new_password": PASSWORD}).status_code == 200
    assert browser.password_sign_in().status_code == 200
    assert "Signing in with Google still works" in mails[-1][2] and "Google geht weiterhin" in mails[-1][2]


def test_a_password_reset_ends_a_link_under_way(client, fake, mails, no_limits):
    """Somebody has the account open and is just linking his Discord while the owner resets the password."""
    from server.core.models import DriverIdentity

    account()
    thief = Browser()
    thief.password_sign_in()
    back = fake.agree(linking(thief).json()["url"], DISCORD)
    owner = Browser()
    owner.post("/accounts/password-reset/request", {"email": "max@example.com"})
    token = re.search(r"token=(\S+)", mails[-1][2]).group(1)
    owner.post("/accounts/password-reset/confirm", {"token": token, "new_password": "a new password"})
    assert "auth_error" in thief.arrive(back) and rows(DriverIdentity) == []


def test_an_old_account_with_only_a_client_token_stays_as_it_was(client, fake):
    made = client.post(f"{API}/accounts/register", params={"display_name": "Old"}).json()
    bearer = {"Authorization": f"Bearer {made['auth_token']}"}
    assert client.delete(f"{API}/accounts/me", headers=bearer).status_code == 204


# ---------------------------------------------------------------- the Discord bot

def test_the_bots_link_signs_nobody_in(client, fake, mails):
    from server.core.models import DriverIdentity

    driver_id = account(email="other@example.com")
    change("UPDATE drivers SET discord_user_id = :d WHERE id = :i", d=DISCORD["id"], i=driver_id)
    browser = Browser()
    assert browser.sign_in(fake, "discord").startswith("/account?auth=pending") and browser.me() is None
    assert browser.get("/auth/pending").json()["stage"] == "existing_account"
    assert refusal(browser.post("/auth/pending/signup", {"display_name": "Second", **FORM})) == (409, "existing_account"), "no second driver with one Discord id"
    assert rows(DriverIdentity) == []
    browser.password_sign_in("other@example.com")
    assert browser.post("/auth/pending/link").status_code == 200, "after signing in as always"


def test_one_discord_id_per_driver(client, fake, no_limits):
    from server.accounts.discord_link import failed_attempts, redeem_account_link_code
    from server.core.database import SessionLocal

    failed_attempts.clear()
    first = account()
    account("Second", "second@example.com")
    browser, second = Browser(), Browser()
    browser.password_sign_in()
    second.password_sign_in("second@example.com")
    change("UPDATE drivers SET discord_user_id = '999' WHERE id = :i", i=first)
    assert error(browser.arrive(fake.agree(linking(browser).json()["url"], DISCORD))) == "discord_mismatch"
    browser.delete("/accounts/discord")
    old_code = browser.post("/accounts/discord/link-code").json()["code"]
    assert browser.arrive(fake.agree(linking(browser).json()["url"], DISCORD)) == "/account?auth=linked&provider=discord"
    code = browser.post("/accounts/discord/link-code").json()["code"]
    with SessionLocal() as db:
        assert not redeem_account_link_code(db, old_code, "999").ok, "a code from before the link"
        refused = redeem_account_link_code(db, code, "999")
        assert not refused.ok and "different Discord account" in refused.message
        assert redeem_account_link_code(db, code, DISCORD["id"]).ok


def test_the_bots_discord_id_of_another_driver_is_not_linked(client, fake):
    holder = account()
    account("Second", "second@example.com")
    change("UPDATE drivers SET discord_user_id = :d WHERE id = :i", d=DISCORD["id"], i=holder)
    browser = Browser()
    browser.password_sign_in("second@example.com")
    assert error(browser.arrive(fake.agree(linking(browser).json()["url"], DISCORD))) == "already_linked"


# ---------------------------------------------------------------- data

def test_no_secret_is_stored_or_logged(client, fake, mails, caplog, no_limits):
    from server.core.database import Base, engine

    caplog.set_level(logging.DEBUG)
    account()
    secrets = []
    for provider in ("google", "discord", "steam"):
        browser = Browser()
        address = browser.start(provider)
        asked = parse_qs(urlsplit(address).query)
        secrets += asked.get("state") or [asked["openid.return_to"][0].split("state=")[1]]
        secrets.append(browser.http.cookies.get("garage16_sign_in"))
        browser.arrive(fake.agree(address, PEOPLE[provider]))
        secrets.append(browser.http.cookies.get("garage16_sign_in_pending"))
        if provider != "steam":
            browser.post("/auth/pending/send-code")
            secrets += [code_in(mails[-1]), code_in(mails[-1]).replace("-", "")]
    started = Browser().post("/auth/client/start", {"device_name": "Rig"}).json()
    secrets += [started["poll_token"], started["code"], started["code"].replace("-", "")]
    secrets += fake.issued + [form["code_verifier"] for _path, form in fake.requests if "code_verifier" in form] + ["google-client-secret", "discord-client-secret"]
    assert len(secrets) > 20 and all(secrets)
    with engine.connect() as conn:
        stored = "\n".join(str(tuple(row)) for table in Base.metadata.sorted_tables for row in conn.execute(table.select()))
    log = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith(("garage16", "uvicorn")))
    for secret in secrets:
        assert secret not in stored and secret not in log


def test_the_access_log_shows_no_code(client):
    from server.main import _RedactLlmKey

    for path in ("/api/v1/auth/google/callback?code=SECRET&state=SECRET", "/api/v1/auth/steam/start?return_to=SECRET"):
        for record in (logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "GET", path, "1.1", 303), None),
                       logging.LogRecord("uvicorn.access", 20, "", 0, f'"GET {path} HTTP/1.1"', None, None)):
            assert _RedactLlmKey().filter(record) is True
            assert "SECRET" not in record.getMessage() and "?REDACTED" in record.getMessage() and "HTTP/1.1" in record.getMessage()
    record = logging.LogRecord("uvicorn.access", 20, "", 0, "%s %d", ("/api/v1/llm/mcp/k/g16_abc?x=1", 200), None)
    _RedactLlmKey().filter(record)
    assert record.getMessage() == "/api/v1/llm/mcp/k/REDACTED?x=1 200"


def test_export_and_deletion(client, fake, mails, no_limits):
    from server.core.models import ClientSignIn, DriverIdentity, SignInFlow

    browser = new_driver(fake, "google")
    linking(browser, "discord")
    started = Browser().post("/auth/client/start", {"device_name": "Rig"}).json()
    assert browser.post("/auth/client/approve", {"code": started["code"]}).status_code == 200
    other = Browser()
    other.sign_in(fake, "discord")
    exported = browser.get("/accounts/me/export").json()
    assert [(s["service"], s["user_id"]) for s in exported["sign_in_services"]] == [("google", GOOGLE["sub"])]
    assert exported["client_sign_ins"][0]["device_name"] == "Rig" and started["code"] not in str(exported)
    assert browser.delete("/accounts/me").status_code == 204
    assert rows(DriverIdentity) == rows(ClientSignIn) == rows(SignInFlow, email="max@example.com") == []
    assert [f for f in rows(SignInFlow) if f.driver_id] == []


def test_deleting_the_account_in_the_browser(client):
    """Before V1.1 a 500: the session that asked was updated after its row had been deleted."""
    from server.core.models import Driver

    account()
    browser = Browser()
    browser.password_sign_in()
    assert browser.delete("/accounts/me").status_code == 204 and rows(Driver) == []


def test_unfinished_sign_ins_are_removed(client, fake):
    from server.accounts.identities import sweep_cycle
    from server.core.models import ClientSignIn, SignInFlow

    browser = Browser()
    browser.sign_in(fake, "google")
    Browser().post("/auth/client/start")
    sweep_cycle()
    assert len(rows(SignInFlow)) == 2 and len(rows(ClientSignIn)) == 1, "nothing is over yet"
    change("UPDATE sign_in_flows SET expires_at = :t", t=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1))
    sweep_cycle()
    assert [f.kind for f in rows(SignInFlow)] == ["start"], "the email goes at once, a used nonce is kept a while"
    old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
    change("UPDATE sign_in_flows SET expires_at = :t", t=old)
    change("UPDATE client_sign_ins SET expires_at = :t", t=old)
    sweep_cycle()
    assert rows(SignInFlow) == rows(ClientSignIn) == []


def test_an_account_with_a_service_is_no_unconfirmed_sign_up(client, fake, mails, no_limits):
    from server.accounts.driver_lifecycle import prune_unverified_signups
    from server.core.database import SessionLocal

    browser = new_driver(fake, "google")
    assert browser.post("/accounts/set-password", {"email": "new@example.com", "new_password": PASSWORD}).status_code == 200
    with SessionLocal() as db:
        assert prune_unverified_signups(db, 7, now=datetime.now(timezone.utc) + timedelta(days=30)) == 0
    assert browser.me()["email"] == "new@example.com"
