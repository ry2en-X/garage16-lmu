"""V1.2.1.1: the sample analysis for visitors, how many assistants are answered at once, the LMU version in the leaderboard."""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import AppSetting, Lap
from server.llm import places as llm_places
from server.main import app
from tests.helpers.v093 import clean_lap, headers, register, upload_df

HEAD = {"X-Admin-Token": "test-admin-token"}


def _urls(a, b):
    pair = {"lap_a": a, "lap_b": b}
    return [("/api/v1/analysis/compare", {**pair, "include": "health,events,corner_history"}), ("/api/v1/analysis/line", pair),
            ("/api/v1/analysis/track-surface", pair), ("/api/v1/analysis/distribution", {**pair, "channels": "speed"}), ("/api/v1/analysis/events", pair),
            (f"/api/v1/laps/{a}/analysis", {}), (f"/api/v1/laps/{b}/health", {}), ("/api/v1/analysis/corner-history", {"lap_id": a}),
            ("/api/v1/analysis/lap-sectors", {"lap_id": a})]


@pytest.fixture()
def laps(client):
    michael, other = register(client, "Michael"), register(client, "Other")
    mine = [upload_df(client, michael, clean_lap(), lap_time=90.0 + i, lap_number=i + 1, recorded_at=1_700_000_000 + 100 * i)["lap_id"] for i in range(3)]
    return michael, mine, upload_df(client, other, clean_lap(), lap_time=88.0)["lap_id"]


def _sample(client, *ids):
    return client.put("/api/v1/admin/sample", json={"laps": list(ids)}, headers=HEAD)


def test_a_visitor_opens_the_two_laps_and_nothing_else(client, laps):
    michael, (a, b, c), other = laps
    visitor = TestClient(app)
    answers = {url: client.get(url, params=params, headers=headers(michael)).status_code for url, params in _urls(a, b)}
    assert visitor.get("/api/v1/public/sample").json() == {"a": None, "b": None}
    assert {visitor.get(url, params=params).status_code for url, params in _urls(a, b)} == {401}, "without a choice: as before"
    assert _sample(client, a, b).json() == {"laps": [a, b]}
    assert visitor.get("/api/v1/public/sample", headers={"Cache-Control": "no-cache"}).json() == {"a": a, "b": b}
    assert {url: visitor.get(url, params=params).status_code for url, params in _urls(a, b)} == answers and 200 in answers.values()
    body = visitor.get("/api/v1/analysis/compare", params={"lap_a": a, "lap_b": b}).json()
    assert body["laps"]["a"]["driver_name"] == "Michael" and body["laps"]["a"]["review_note"] is None
    for one, two in ((a, c), (c, b), (other, a), (a, other), (c, other), (999_999, a)):
        for url, params in _urls(one, two)[:5]:
            answer = visitor.get(url, params=params)
            assert answer.status_code == 401, (url, one, two)
    extra = visitor.get("/api/v1/analysis/compare", params={"lap_a": a, "lap_b": b, "extra": str(other)})
    assert extra.status_code == 401
    for url in ("/api/v1/stints/sessions", "/api/v1/analysis/quick", "/api/v1/team-races", "/accounts/me", f"/api/v1/analysis/reference?lap_id={a}&kind=wr",
                "/api/v1/dashboard", "/api/v1/analysis/sessions"):
        assert visitor.get(url).status_code in (401, 404, 422), url
    assert visitor.get("/accounts/me").status_code == 401
    # an old cookie is no obstacle, a wrong token is still an error
    visitor.cookies.set("garage16_session", "gone")
    assert visitor.get("/api/v1/analysis/compare", params={"lap_a": a, "lap_b": b}).status_code == 200
    assert visitor.get("/api/v1/analysis/compare", params={"lap_a": a, "lap_b": b}, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_what_can_be_the_sample(client, laps):
    _michael, (a, b, c), other = laps
    assert _sample(client, a).status_code == 409 and _sample(client, a, a).status_code == 409
    assert _sample(client, a, other).json()["detail"]["message"] == "Both laps have to be from the same driver."
    assert client.put("/api/v1/admin/sample", json={"laps": [a, b]}).status_code == 403
    assert _sample(client, a, b).status_code == 200 and client.get("/api/v1/admin/sample", headers=HEAD).json() == {"laps": [a, b]}
    # a lap that stops counting ends the sample, and so does a broken setting
    client.patch(f"/api/v1/admin/laps/{b}/invalidate", json={"reason": "cut the track"}, headers=HEAD)
    assert client.get("/api/v1/admin/sample", headers=HEAD).json() == {"laps": []}
    assert TestClient(app).get(f"/api/v1/laps/{a}/analysis").status_code == 401
    assert _sample(client, a, b).status_code == 409 and _sample(client, a, c).status_code == 200
    with SessionLocal() as db:
        db.get(AppSetting, "sample_laps").value = "{broken"
        db.commit()
    assert client.get("/api/v1/admin/sample", headers=HEAD).json() == {"laps": []}
    assert _sample(client).json() == {"laps": []}


# ------------------------------------------------------------------------------------------------ assistants at once

@pytest.fixture()
def places(monkeypatch):
    monkeypatch.setattr(llm_places, "places", llm_places.LlmPlaces())
    return llm_places.places


def test_places_in_total_and_per_driver(places, monkeypatch):
    monkeypatch.setattr(settings, "llm_max_concurrent", 2)
    assert [places.take(1), places.take(1), places.take(2), places.take(3)] == [None, "driver", None, "server"]
    for driver, code, name in ((1, 429, "TOO_MANY_LLM_REQUESTS"), (3, 503, "LLM_BUSY")):
        with pytest.raises(HTTPException) as refused:
            asyncio.run(places.wait_for(driver, 0.0))
        assert refused.value.status_code == code and refused.value.detail["code"] == name and refused.value.headers["Retry-After"] == "10"
    places.give_back(1)
    asyncio.run(places.wait_for(3, 0.0))
    assert places.running == 2


def test_never_more_than_the_limit_are_answered_at_once(client, places, monkeypatch):
    """10 requests of five drivers at the same time: every one is answered, never more than two at once, never two of one driver;
    a waiting one keeps no database connection; the website goes on meanwhile."""
    from server.api.v1 import llm as llm_api

    monkeypatch.setattr(settings, "llm_max_concurrent", 2)
    client.put("/api/v1/admin/llm", json={"mode": "all"}, headers=HEAD)
    keys = []
    for i in range(5):
        account = register(client, f"Driver {i}")
        keys.append(client.post("/api/v1/accounts/llm/keys", json={"name": "x"}, headers=headers(account)).json()["key"])
    lock, running, most = threading.Lock(), {}, []

    def slow(db, driver, *args, **kw):
        driver_id = driver.id
        db.rollback()                          # SQLite lets one transaction in at a time; PostgreSQL does not need this
        with lock:
            running[driver_id] = running.get(driver_id, 0) + 1
            most.append((sum(running.values()), max(running.values())))
        time.sleep(0.15)
        with lock:
            running[driver_id] -= 1
        return {"ok": True}

    monkeypatch.setattr(llm_api.digest, "overview", slow)
    answers, health = [], []
    with TestClient(app) as live:
        def ask(key):
            answers.append(live.get("/api/v1/llm/overview", headers={"Authorization": f"Bearer {key}"}).status_code)

        threads = [threading.Thread(target=ask, args=(key,)) for key in keys * 2]
        for thread in threads:
            thread.start()
        time.sleep(0.2)
        began = time.monotonic()
        health.append(live.get("/api/v1/public/leaderboards/default").status_code)
        waited = time.monotonic() - began
        for thread in threads:
            thread.join()
    assert answers == [200] * 10 and health == [200] and waited < 1.0
    assert max(total for total, _ in most) == 2 and max(own for _, own in most) == 1 and places.running == 0


def test_a_place_is_given_back_after_an_error(client, places, monkeypatch):
    from server.api.v1 import llm as llm_api

    client.put("/api/v1/admin/llm", json={"mode": "all"}, headers=HEAD)
    key = client.post("/api/v1/accounts/llm/keys", json={"name": "x"}, headers=headers(register(client, "D"))).json()["key"]
    auth = {"Authorization": f"Bearer {key}"}
    assert client.get("/api/v1/llm/laps/99999", headers=auth).status_code == 404 and places.running == 0
    assert client.post("/api/v1/llm/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=auth).status_code == 200
    monkeypatch.setattr(llm_api.mcp, "handle", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        client.post("/api/v1/llm/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=auth)
    assert places.running == 0


# ------------------------------------------------------------------------------------------------ LMU version

def test_the_leaderboard_names_the_lmu_version_of_the_lap(client):
    me, other = register(client, "Me"), register(client, "Other")
    lap = upload_df(client, me, clean_lap(), lap_time=90.0)["lap_id"]
    upload_df(client, other, clean_lap(), lap_time=91.0)
    with SessionLocal() as db:
        db.get(Lap, lap).game_version = 1304
        db.commit()
    rows = client.get("/api/v1/public/leaderboards/car/Le Mans/397_25_499P").json() or client.get("/api/v1/public/leaderboards/class/Le Mans/Hypercar").json()
    assert [row["game_version"] for row in rows] == [1304, None]
    assert SimpleNamespace(**rows[0]).lap_id == lap
