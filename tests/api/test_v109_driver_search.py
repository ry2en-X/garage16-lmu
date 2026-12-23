"""V1.0.9: the driver search — signed-in drivers only; found with an official lap, everybody else by the
exact name; locked and deleted accounts never; nothing about email; wildcards are plain characters; a fixed
number of queries. SQLite always, PostgreSQL through scripts/dev/test_against_postgres.sh or the fixture below."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import event

from server.core import database, rate_limit
from server.core.database import SessionLocal
from server.core.models import Driver, Lap, Team, TeamMembership

URL = "/api/v1/drivers/search"


def _register(client, name):
    rate_limit.reset_all()
    response = client.post("/api/v1/accounts/register", params={"display_name": name})
    assert response.status_code == 200, response.text
    return response.json()


def _lap(driver_id, track="Autodromo Nazionale Monza", *, official=True, valid=True, review=None, when=1):
    with SessionLocal() as db:
        count = db.query(Lap).count()
        db.add(Lap(driver_id=driver_id, track_name=track, car_name="C", car_model="M", car_class="GT3", session_type=10,
                   lap_number=1, lap_time=100.0, sector_times=[30, 30, 40], is_valid=valid if official else False,
                   review_status=review, started_at=0, recorded_at=0, telemetry_hash=f"{count:064d}",
                   telemetry_path="/x", uploaded_at=dt.datetime(2026, 12, 1) + dt.timedelta(hours=when)))
        db.commit()


def _find(client, me, q, **params):
    response = client.get(URL, params={"q": q, **params}, headers={"Authorization": f"Bearer {me['auth_token']}"})
    assert response.status_code == 200, response.text
    return response.json()


def _names(client, me, q, **params):
    return [hit["display_name"] for hit in _find(client, me, q, **params)["results"]]


def test_signed_in_only(client):
    assert client.get(URL, params={"q": "ab"}).status_code == 401


def test_who_is_found_and_in_which_order(client):
    me = _register(client, "Seeker")
    for name in ("Hans Müller", "Müller Max", "Müllerin", "Mueller", "Müll Lapless", "Locked Müller", "Held Müller"):
        account = _register(client, name)
        if name in ("Hans Müller", "Müller Max", "Müllerin", "Mueller", "Locked Müller"):
            _lap(account["driver_id"])
        if name == "Held Müller":
            _lap(account["driver_id"], review="held")
            _lap(account["driver_id"], official=False)
        if name == "Locked Müller":
            with SessionLocal() as db:
                db.get(Driver, account["driver_id"]).is_locked = True
                db.commit()
    assert _names(client, me, "MÜLL") == ["Müller Max", "Müllerin", "Hans Müller"], "prefix before infix, umlauts in any case"
    assert _names(client, me, "müll lapless") == ["Müll Lapless"], "no official lap: only the exact name"
    assert _names(client, me, "Müll Laple") == []
    assert _names(client, me, "Held Müller") == ["Held Müller"] and _names(client, me, "Held M") == []
    assert _names(client, me, "Locked Müller") == []
    assert client.get("/api/v1/drivers/lookup", params={"display_name": "Locked Müller"},
                      headers={"Authorization": f"Bearer {me['auth_token']}"}).json() == []
    assert _names(client, me, "m") == [], "from two characters"


def test_a_hit_has_team_and_last_official_track_and_never_an_email(client):
    me = _register(client, "Seeker")
    other = _register(client, "Track Person")
    _lap(other["driver_id"], "Autodromo Nazionale Monza", when=1)
    _lap(other["driver_id"], "Circuit de la Sarthe", when=2)
    _lap(other["driver_id"], "Secret Test Track", official=False, when=3)
    with SessionLocal() as db:
        db.get(Driver, other["driver_id"]).email = "findme@example.org"
        team = Team(name="Night Shift", invite_code="x1")
        db.add(team)
        db.flush()
        db.add(TeamMembership(team_id=team.id, driver_id=other["driver_id"], role="owner"))
        db.commit()
    body = _find(client, me, "track per")
    hit, = body["results"]
    assert hit["last_track"] == "Circuit de la Sarthe" and hit["last_track_display"], "nothing unofficial shows"
    assert [t["name"] for t in hit["teams"]] == ["Night Shift"] and set(hit) == {
        "driver_id", "display_name", "teams", "last_track", "last_track_display"}
    assert _names(client, me, "findme") == [] and _names(client, me, "example.org") == []
    assert "findme@" not in str(body)


def test_wildcards_are_plain_characters(client):
    me = _register(client, "Seeker")
    for name in ("100% Ben", "under_score", "back\\slash", "plain name"):
        _lap(_register(client, name)["driver_id"])
    assert _names(client, me, "%%") == [] and _names(client, me, "__") == []
    assert _names(client, me, "0%") == ["100% Ben"] and _names(client, me, "r_s") == ["under_score"]
    assert _names(client, me, "k\\s") == ["back\\slash"]


def test_recently_active_limit_paging_and_a_deleted_driver(client):
    me = _register(client, "Seeker")
    accounts = [_register(client, f"Racer {n:02d}") for n in range(14)]
    for n, account in enumerate(accounts):
        _lap(account["driver_id"], when=n)
    first = _find(client, me, "")
    assert [h["display_name"] for h in first["results"]][:2] == ["Racer 13", "Racer 12"] and len(first["results"]) == 10
    assert first["has_more"] is True
    assert _names(client, me, "", offset=10) == ["Racer 03", "Racer 02", "Racer 01", "Racer 00"]
    assert len(_names(client, me, "racer")) == 10
    assert client.get(URL, params={"q": "racer", "limit": 500},
                      headers={"Authorization": f"Bearer {me['auth_token']}"}).status_code == 422
    from server.accounts.driver_lifecycle import delete_driver_rows

    with SessionLocal() as db:
        delete_driver_rows(db, db.get(Driver, accounts[13]["driver_id"]))
        db.commit()
    assert _names(client, me, "Racer 13") == [] and _names(client, me, "")[0] == "Racer 12"


def test_a_fixed_number_of_queries(client):
    me = _register(client, "Seeker")

    def count(n_before, n_after):
        for n in range(n_before, n_after):
            _lap(_register(client, f"Many {n}")["driver_id"])
        statements = []
        listener = lambda *args: statements.append(args[2])   # noqa: E731
        event.listen(database.engine, "before_cursor_execute", listener)
        try:
            assert len(_find(client, me, "many")["results"]) == min(n_after, 10)
        finally:
            event.remove(database.engine, "before_cursor_execute", listener)
        return len(statements)

    assert count(0, 1) == count(1, 9)


def test_its_own_rate_limit(client, monkeypatch):
    from server.core.config import settings

    me = _register(client, "Seeker")
    monkeypatch.setitem(settings.rate_limits, "driver_search", (3, 60.0))
    codes = [client.get(URL, params={"q": "ab"}, headers={"Authorization": f"Bearer {me['auth_token']}"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_the_drivers_page_has_a_title_and_is_not_in_the_sitemap(client):
    meta = client.get("/api/v1/public/page-meta", params={"path": "/drivers"}).json()
    assert meta["status"] == 200 and meta["title"] == "Drivers – Garage16"
    assert "/drivers</loc>" not in client.get("/api/v1/public/sitemap.xml").text
