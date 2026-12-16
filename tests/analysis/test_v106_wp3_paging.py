"""V1.0.6 WP-3 — older sessions and laps on demand.

  * /stints/sessions pages by before_id (next_before_id of the answer before): no session is cut at a block
    border or shown twice, also when the ids of a session's laps are interleaved with other sessions' (laps
    uploaded late); the filters (track, car, session kind) act in the database and reach sessions of any age
  * facets lists everything the driver has driven, however old
  * another driver's laps stay protected (valid and visible only; not a team mate: 404)
  * /laps: offset paging is stable, filter by car model and exact track, /laps/facets
  * /drivers/<id>/laps: offset and has_more
"""
from __future__ import annotations


from tests.helpers.v093 import headers, register

START = 1_700_000_000
SESSIONS = "/telemetry/analysis/stints/sessions"


def _add(driver_id, rows):
    """rows: [(recorded_at, extra)] -> ids in the order given (so ids can be interleaved against time)."""
    from server.core.database import SessionLocal
    from server.core.models import Lap

    ids = []
    with SessionLocal() as db:
        for n, (at, extra) in enumerate(rows, start=1):
            row = dict(driver_id=driver_id, track_name="Monza", car_name="499P #7", car_model="499P", session_type=10,
                       lap_number=n, lap_time=100.0 + n * 0.01, sector_times=[33.0, 33.0, 34.0], is_valid=True,
                       started_at=0.0, recorded_at=at, telemetry_hash=f"h{driver_id}-{n}-{at}-{len(ids)}",
                       telemetry_path="x.parquet")
            row.update(extra)
            lap = Lap(**row)
            db.add(lap)
            db.flush()
            ids.append(lap.id)
        db.commit()
    return ids


def _page_all(client, me, **params):
    """Follow next_before_id until nothing is left; returns the list of pages."""
    pages, before = [], None
    for _ in range(50):
        q = dict(params)
        if before:
            q["before_id"] = before
        body = client.get(SESSIONS, params=q, headers=headers(me)).json()
        pages.append(body)
        if not body["has_more"]:
            break
        before = body["next_before_id"]
    return pages


def _sessions(n, *, track="Monza", start=START, laps=3, **extra):
    """n sessions of `laps` laps each, 2 h apart (a pause > 15 min splits them), oldest first."""
    return [(start + 7200 * s + 100 * k, {"track_name": track, **extra}) for s in range(n) for k in range(laps)]


def test_pages_cover_every_session_once_and_in_order(client, monkeypatch):
    me = register(client, "Pager One")
    ids = _add(me["driver_id"], _sessions(7))
    pages = _page_all(client, me, limit=2)
    keys = [s["key_lap_id"] for p in pages for s in p["sessions"]]
    assert keys == [ids[3 * s + 2] for s in range(6, -1, -1)], "newest first, each session once"
    assert [len(p["sessions"]) for p in pages] == [2, 2, 2, 1]
    assert pages[0]["has_more"] is True and pages[-1]["has_more"] is False and pages[-1]["next_before_id"] is None
    # the laps of every session are complete
    for page in pages:
        for s in page["sessions"]:
            assert len(s["laps"]) == 3


def test_a_session_is_never_cut_at_a_full_block(client, monkeypatch):
    """The read window holds 7 laps; sessions have 3 laps — the window ends inside a session."""
    import server.api.v1.stints as stints

    monkeypatch.setattr(stints, "MAX_LAPS_READ", 7)
    me = register(client, "Block Border")
    ids = _add(me["driver_id"], _sessions(6))
    pages = _page_all(client, me, limit=50)
    keys = [s["key_lap_id"] for p in pages for s in p["sessions"]]
    assert keys == [ids[3 * s + 2] for s in range(5, -1, -1)]
    assert all(len(s["laps"]) == 3 for p in pages for s in p["sessions"]), "no session cut in two"
    assert len(pages) > 1 and all(p["has_more"] for p in pages[:-1])


def test_interleaved_ids_do_not_split_or_repeat_a_session(client, monkeypatch):
    """Laps uploaded late have high ids but old times: the old session's ids are mixed with the new one's."""
    import server.api.v1.stints as stints

    monkeypatch.setattr(stints, "MAX_LAPS_READ", 5)
    me = register(client, "Interleaved")
    old = [(START + 100 * k, {}) for k in range(4)]
    new = [(START + 90_000 + 100 * k, {}) for k in range(4)]
    # ids: old0, new0, old1, new1, old2, new2, old3, new3
    rows = [r for pair in zip(old, new) for r in pair]
    ids = _add(me["driver_id"], rows)
    pages = _page_all(client, me, limit=50)
    sessions = [s for p in pages for s in p["sessions"]]
    assert len(sessions) == 2
    assert [sorted(l["id"] for l in s["laps"]) for s in sessions] == [sorted(ids[1::2]), sorted(ids[0::2])]


def test_filters_act_in_the_database_and_reach_old_sessions(client, monkeypatch):
    import server.api.v1.stints as stints

    monkeypatch.setattr(stints, "MAX_LAPS_READ", 8)
    me = register(client, "Filterer")
    d = me["driver_id"]
    fuji = _add(d, _sessions(2, track="Fuji", start=START, car_name="Oreca #1", car_model="Oreca 07", session_type=1))
    _add(d, _sessions(12, track="Monza", start=START + 1_000_000))       # far newer, fills the first blocks
    body = client.get(SESSIONS, params={"track_name": "Fuji"}, headers=headers(me)).json()
    assert [s["key_lap_id"] for s in body["sessions"]] == [fuji[5], fuji[2]]
    assert body["has_more"] is False
    by_car = client.get(SESSIONS, params={"car_model": "Oreca 07"}, headers=headers(me)).json()
    assert len(by_car["sessions"]) == 2
    by_kind = client.get(SESSIONS, params={"session_kind": "practice"}, headers=headers(me)).json()
    assert {s["track_name"] for s in by_kind["sessions"]} == {"Fuji"}
    race = _page_all(client, me, session_kind="race", limit=50)
    assert sum(len(p["sessions"]) for p in race) == 12
    assert client.get(SESSIONS, params={"session_kind": "qualifying"}, headers=headers(me)).json()["sessions"] == []
    assert client.get(SESSIONS, params={"session_kind": "nonsense"}, headers=headers(me)).status_code == 422


def test_kind_other_is_what_no_other_kind_claims(client):
    me = register(client, "Odd Types")
    d = me["driver_id"]
    for i, st in enumerate([0, 4, 5, 8, 9, 10, 13, 14, 99]):
        _add(d, [(START + 10_000 * i, {"session_type": st})])
    def kinds(kind):
        body = client.get(SESSIONS, params={"session_kind": kind}, headers=headers(me)).json()
        return sorted(s["session_type"] for s in body["sessions"])
    assert kinds("practice") == [0, 4] and kinds("qualifying") == [5, 8] and kinds("race") == [10, 13]
    assert kinds("other") == [9, 14, 99]


def test_facets_list_all_combinations_not_only_the_first_block(client):
    me = register(client, "Facets")
    d = me["driver_id"]
    _add(d, _sessions(1, track="Fuji", car_name="Oreca #1", car_model="Oreca 07", session_type=5))
    _add(d, _sessions(5, track="Monza", start=START + 1_000_000))
    plain = client.get(SESSIONS, params={"limit": 1}, headers=headers(me)).json()
    assert "facets" not in plain, "old answer unchanged without facets=true"
    body = client.get(SESSIONS, params={"limit": 1, "facets": "true"}, headers=headers(me)).json()
    assert body["facets"] == [
        {"track_name": "Fuji", "car_model": "Oreca 07", "session_type": 5, "laps": 3},
        {"track_name": "Monza", "car_model": "499P", "session_type": 10, "laps": 15},
    ]


def test_answer_keeps_the_old_fields(client):
    me = register(client, "Compat")
    _add(me["driver_id"], _sessions(3))
    body = client.get(SESSIONS, headers=headers(me)).json()
    assert {"driver_id", "own", "sessions", "total", "drivers"} <= set(body)
    assert body["total"] == 3 and body["has_more"] is False
    assert body["sessions"][0]["session_type"] == 10


def test_a_cursor_that_is_not_the_drivers_gives_an_empty_page(client):
    me, other = register(client, "Cursor Me"), register(client, "Cursor Other")
    mine = _add(me["driver_id"], _sessions(2))
    theirs = _add(other["driver_id"], _sessions(2))
    body = client.get(SESSIONS, params={"before_id": theirs[-1]}, headers=headers(me)).json()
    assert body["sessions"] == [] and body["has_more"] is False and body["next_before_id"] is None
    assert client.get(SESSIONS, params={"before_id": 10_000_000}, headers=headers(me)).json()["sessions"] == []
    assert mine


def test_a_team_mates_older_sessions_show_valid_laps_only_and_facets_do_not_leak(client):
    owner, mate, stranger = register(client, "Own Er"), register(client, "Mate Er"), register(client, "Stranger Er")
    team = client.post("/teams", json={"name": "Paging Team"}, headers=headers(owner))
    client.post("/teams/join", json={"invite_code": team.json()["invite_code"]}, headers=headers(mate))
    rows = _sessions(3, laps=3)
    ids = _add(owner["driver_id"], rows)
    # one invalid lap in the oldest session, one lap of a secret track that is invalid, one quarantined
    from server.core.database import SessionLocal
    from server.core.models import Lap
    secret = _add(owner["driver_id"], [(START + 5_000_000, {"track_name": "Secret Ring", "is_valid": False})])
    quarantined = _add(owner["driver_id"], [(START + 6_000_000, {"track_name": "Held Ring", "review_status": "quarantined"})])
    with SessionLocal() as db:
        db.get(Lap, ids[0]).is_valid = False
        db.commit()
    first = client.get(SESSIONS, params={"driver_id": owner["driver_id"], "limit": 1, "facets": "true"}, headers=headers(mate)).json()
    assert first["own"] is False
    assert {f["track_name"] for f in first["facets"]} == {"Monza"}, "invalid / quarantined laps leave no trace"
    older = client.get(SESSIONS, params={"driver_id": owner["driver_id"], "before_id": first["next_before_id"]},
                       headers=headers(mate)).json()
    oldest = older["sessions"][-1]
    assert ids[0] not in [l["id"] for l in oldest["laps"]] and len(oldest["laps"]) == 2
    # an invalid lap cannot be used as the cursor of another driver
    probe = client.get(SESSIONS, params={"driver_id": owner["driver_id"], "before_id": secret[0]}, headers=headers(mate)).json()
    assert probe["sessions"] == []
    probe = client.get(SESSIONS, params={"driver_id": owner["driver_id"], "before_id": quarantined[0]}, headers=headers(mate)).json()
    assert probe["sessions"] == []
    assert client.get(SESSIONS, params={"driver_id": owner["driver_id"], "facets": "true"}, headers=headers(stranger)).status_code == 404
    own_facets = client.get(SESSIONS, params={"facets": "true"}, headers=headers(owner)).json()["facets"]
    assert {f["track_name"] for f in own_facets} == {"Monza", "Secret Ring", "Held Ring"}


def test_my_laps_page_by_offset_filter_and_facets(client):
    me = register(client, "Lap Lister")
    d = me["driver_id"]
    _add(d, [(START + 10 * i, {}) for i in range(7)])
    fuji = _add(d, [(START + 1000 + 10 * i, {"track_name": "Fuji Speedway", "car_name": "Oreca #1", "car_model": "Oreca 07"})
                    for i in range(2)])
    # one upload batch: every lap has the same uploaded_at — the id breaks the tie, so pages are stable
    from server.core.database import SessionLocal
    from server.core.models import Lap
    from sqlalchemy import update
    with SessionLocal() as db:
        db.execute(update(Lap).values(uploaded_at=db.get(Lap, fuji[0]).uploaded_at))
        db.commit()
    seen = []
    for offset in range(0, 9, 4):
        seen += [l["id"] for l in client.get("/api/v1/laps", params={"limit": 4, "offset": offset}, headers=headers(me)).json()]
    assert len(seen) == 9 and len(set(seen)) == 9, "no lap twice, none skipped"
    only = client.get("/api/v1/laps", params={"car_model": "Oreca 07"}, headers=headers(me)).json()
    assert sorted(l["id"] for l in only) == sorted(fuji)
    exact = client.get("/api/v1/laps", params={"track_name": "Fuji Speedway", "exact": "true"}, headers=headers(me)).json()
    assert len(exact) == 2
    facets = client.get("/api/v1/laps/facets", headers=headers(me)).json()["facets"]
    assert {(f["track_name"], f["car_model"]): f["laps"] for f in facets} == {("Fuji Speedway", "Oreca 07"): 2, ("Monza", "499P"): 7}
    assert client.get("/api/v1/laps/facets").status_code in (401, 403)


def test_driver_laps_offset_and_has_more_for_other_drivers_valid_laps_only(client):
    owner, other = register(client, "Lapper"), register(client, "Looker")
    ids = _add(owner["driver_id"], [(START + 10 * i, {"lap_time": 100.0 + i}) for i in range(6)])
    from server.core.database import SessionLocal
    from server.core.models import Lap
    with SessionLocal() as db:
        db.get(Lap, ids[1]).is_valid = False
        db.commit()
    url = f"/api/v1/drivers/{owner['driver_id']}/laps"
    first = client.get(url, params={"limit": 2}, headers=headers(other)).json()
    second = client.get(url, params={"limit": 2, "offset": 2}, headers=headers(other)).json()
    third = client.get(url, params={"limit": 2, "offset": 4}, headers=headers(other)).json()
    assert [first["has_more"], second["has_more"], third["has_more"]] == [True, True, False]
    got = [l["id"] for p in (first, second, third) for l in p["laps"]]
    assert got == [ids[0], ids[2], ids[3], ids[4], ids[5]], "the invalid lap is not shown to another driver"
    mine = client.get(url, params={"limit": 50}, headers=headers(owner)).json()
    assert len(mine["laps"]) == 6 and mine["has_more"] is False
