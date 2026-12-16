"""V1.0.6 WP-11 (A2) — one session is the same session in the list (with any filter, any block size) and opened.

The cut between two sessions is made over ALL of the driver's laps; the filters (track, car, kind) narrow what is
shown afterwards. Before, the laps were filtered first, so Auto A / Auto B / Auto A became ONE session under
"Auto A" (10 laps in the list, 5 when opened).

  * the three cases of the audit (car, kind, track)
  * a random comparison with a plain reference (sort everything, cut with group_sessions, filter): the pages of the
    list (any block size, any limit) show exactly the reference sessions, once each, in order, and every one of them
    opened has exactly these laps — also for another driver (visible laps only)
  * the dashboard's "my sessions", the set-up notes and the training history mean the same session
  * a note made on the old (wrongly merged) session is still found
"""
from __future__ import annotations

import random

from tests.helpers.v093 import headers, register

START = 1_700_000_000
SESSIONS = "/telemetry/analysis/stints/sessions"
SESSION = "/telemetry/analysis/stints/session"


def _add(driver_id, rows):
    """rows: [(recorded_at, extra)] -> ids in the order given."""
    from server.core.database import SessionLocal
    from server.core.models import Lap

    ids = []
    with SessionLocal() as db:
        for n, (at, extra) in enumerate(rows, start=1):
            row = dict(driver_id=driver_id, track_name="Monza", car_name="499P #7", car_model="499P", session_type=10,
                       lap_number=n, lap_time=100.0 + n * 0.01, sector_times=[33.0, 33.0, 34.0], is_valid=True,
                       started_at=0.0, recorded_at=at, telemetry_hash=f"c{driver_id}-{n}-{at}-{len(ids)}",
                       telemetry_path="x.parquet")
            row.update(extra)
            lap = Lap(**row)
            db.add(lap)
            db.flush()
            ids.append(lap.id)
        db.commit()
    return ids


def _run(client, me, **params):
    pages, before = [], None
    for _ in range(80):
        q = dict(params)
        if before:
            q["before_id"] = before
        body = client.get(SESSIONS, params=q, headers=headers(me)).json()
        pages.append(body)
        if not body["has_more"]:
            break
        before = body["next_before_id"]
    return [s for p in pages for s in p["sessions"]]


def _laps(session):
    return [lap["id"] for lap in session["laps"]]


# ---------------------------------------------------------------------------------------- the audit's cases

def test_car_filter_does_not_merge_two_sessions_around_another_car(client):
    me = register(client, "Cut Car")
    a = {"car_name": "Car A #1", "car_model": "Car A"}
    b = {"car_name": "Car B #2", "car_model": "Car B"}
    rows = [(START + 60 * k, a) for k in range(5)] + [(START + 400 + 60 * k, b) for k in range(4)] \
        + [(START + 800 + 60 * k, a) for k in range(5)]
    ids = _add(me["driver_id"], rows)
    everything = _run(client, me)
    assert [_laps(s) for s in everything] == [ids[9:], ids[5:9], ids[:5]]
    only_a = _run(client, me, car_model="Car A")
    assert [_laps(s) for s in only_a] == [ids[9:], ids[:5]], "two sessions, not one of ten laps"
    for session in only_a:
        opened = client.get(SESSION, params={"lap_id": session["key_lap_id"]}, headers=headers(me)).json()
        assert [l["id"] for l in opened["laps"]] == _laps(session)
    assert only_a[0]["consistency"] == everything[0]["consistency"]


def test_kind_filter_does_not_merge_practice_around_a_qualifying(client):
    me = register(client, "Cut Kind")
    rows = [(START + 60 * k, {"session_type": 1}) for k in range(5)] + \
           [(START + 400 + 60 * k, {"session_type": 5}) for k in range(3)] + \
           [(START + 700 + 60 * k, {"session_type": 1}) for k in range(5)]
    ids = _add(me["driver_id"], rows)
    practice = _run(client, me, session_kind="practice")
    assert [_laps(s) for s in practice] == [ids[8:], ids[:5]]


def test_track_filter_and_the_unfiltered_list_agree_with_the_opened_session(client):
    me = register(client, "Cut Track")
    rows = [(START + 60 * k, {"track_name": "Spa"}) for k in range(3)] + \
           [(START + 300 + 60 * k, {"track_name": "Monza"}) for k in range(3)] + \
           [(START + 600 + 60 * k, {"track_name": "Spa"}) for k in range(3)]
    ids = _add(me["driver_id"], rows)
    expected = [ids[6:], ids[3:6], ids[:3]]
    assert [_laps(s) for s in _run(client, me)] == expected
    assert [_laps(s) for s in _run(client, me, track_name="Spa")] == [ids[6:], ids[:3]]
    for want in expected:
        opened = client.get(SESSION, params={"lap_id": want[-1]}, headers=headers(me)).json()
        assert [l["id"] for l in opened["laps"]] == want, "opened = listed (before: Spa-Monza-Spa opened as 6 laps)"


# ---------------------------------------------------------------------------------------- random against a reference

def _reference(rows, track=None, car=None, kind=None):
    """rows: [{id, recorded_at, track_name, car_model, session_type}] of the visible laps -> the sessions (lists of
    ids) newest first, filtered AFTER the cut — written down plainly, without the code under test."""
    ordered = sorted(rows, key=lambda r: (r["recorded_at"], r["id"]))
    sessions = []
    for r in ordered:
        last = sessions[-1][-1] if sessions else None
        if last and last["track_name"] == r["track_name"] and last["car_model"] == r["car_model"] \
                and last["session_type"] == r["session_type"] and r["recorded_at"] - last["recorded_at"] <= 900:
            sessions[-1].append(r)
        else:
            sessions.append([r])
    ranges = {"practice": range(0, 5), "qualifying": range(5, 9), "race": range(10, 14)}

    def kind_of(t):
        return next((k for k, rg in ranges.items() if t in rg), "other")

    out = []
    for s in reversed(sessions):
        head = s[0]
        if track and head["track_name"] != track:
            continue
        if car and head["car_model"] != car:
            continue
        if kind and kind_of(head["session_type"]) != kind:
            continue
        out.append([r["id"] for r in s])
    return out


def _random_rows(rng, n):
    tracks, cars, types = ["Spa", "Monza"], ["499P", "Oreca"], [1, 5, 10]
    rows, at = [], START
    cur = (rng.choice(tracks), rng.choice(cars), rng.choice(types))
    for _ in range(n):
        if rng.random() < 0.18:
            cur = (rng.choice(tracks), rng.choice(cars), rng.choice(types))
        at += rng.choice([60, 100, 100, 120, 1200]) if rng.random() < 0.9 else 5000
        rows.append((at, {"track_name": cur[0], "car_model": cur[1], "car_name": cur[1] + " #1", "session_type": cur[2],
                          "is_valid": rng.random() > 0.15}))
    return rows


def test_random_laps_list_and_opened_sessions_equal_the_reference(client, monkeypatch):
    import server.api.v1.stints as stints

    rng = random.Random(1067)
    me, mate = register(client, "Cut Random"), register(client, "Cut Mate")
    team = client.post("/teams", json={"name": "Cut Team"}, headers=headers(me))
    client.post("/teams/join", json={"invite_code": team.json()["invite_code"]}, headers=headers(mate))
    rows = _random_rows(rng, 70)
    # laps uploaded in a shuffled order: ids interleaved against time
    order = list(range(len(rows)))
    rng.shuffle(order)
    ids_by_pos = dict(zip(order, _add(me["driver_id"], [rows[i] for i in order])))
    info = [{"id": ids_by_pos[i], "recorded_at": rows[i][0], "track_name": rows[i][1]["track_name"],
             "car_model": rows[i][1]["car_model"], "session_type": rows[i][1]["session_type"],
             "is_valid": rows[i][1]["is_valid"]} for i in range(len(rows))]
    cases = [{}, {"track_name": "Spa"}, {"car_model": "499P"}, {"session_kind": "race"}, {"session_kind": "practice"},
             {"track_name": "Monza", "car_model": "Oreca"}, {"car_model": "Oreca", "session_kind": "qualifying"}]
    for block in (6, 9, 1500):
        monkeypatch.setattr(stints, "MAX_LAPS_READ", block)
        for case in cases:
            for viewer, who, visible in ((me, me, False), (mate, me, True)):
                params = dict(case, limit=rng.choice([1, 2, 5, 50]))
                if viewer is mate:
                    params["driver_id"] = who["driver_id"]
                got = _run(client, viewer, **params)
                ref = _reference([i for i in info if i["is_valid"] or not visible], case.get("track_name"),
                                 case.get("car_model"), case.get("session_kind"))
                assert [_laps(s) for s in got] == ref, (block, case, viewer is mate)
                for session in got[:6]:
                    opened = client.get(SESSION, params={"lap_id": session["key_lap_id"]}, headers=headers(viewer)).json()
                    assert [l["id"] for l in opened["laps"]] == _laps(session), (block, case)


# ---------------------------------------------------------------------------------------- the other places

def _a_b_a(client, name):
    """Car A (30 laps, 29 minutes), Car B (2 laps), Car A (4 laps): no pause of 15 minutes anywhere."""
    me = register(client, name)
    a = {"car_name": "Car A #1", "car_model": "Car A"}
    b = {"car_name": "Car B #2", "car_model": "Car B"}
    rows = [(START + 60 * k, a) for k in range(30)] + [(START + 1800 + 60 * k, b) for k in range(2)] \
        + [(START + 1920 + 60 * k, a) for k in range(4)]
    return me, _add(me["driver_id"], rows)


def test_dashboard_notes_and_history_mean_the_same_session(client):
    me, ids = _a_b_a(client, "Cut Same")
    h = headers(me)
    mine = client.get("/api/v1/dashboard/sessions", headers=h).json()
    assert [s["key_lap_id"] for s in mine["sessions"]] == [ids[-1], ids[31], ids[29]]
    # notes: the sessions of the first and of the last lap are different ones; each takes its own note
    for lap, name in ((ids[0], "first"), (ids[-1], "last")):
        assert client.put("/api/v1/stints/session-note", json={"lap_id": lap, "setup_name": name}, headers=h).status_code == 200
    first = client.get("/api/v1/stints/session-note", params={"lap_id": ids[29]}, headers=h).json()
    last = client.get("/api/v1/stints/session-note", params={"lap_id": ids[32]}, headers=h).json()
    assert first["note"]["setup_name"] == "first" and last["note"]["setup_name"] == "last"
    assert first["session"]["started"] == START and last["session"]["started"] == START + 1920
    hist = client.get("/api/v1/training/history", params={"track_name": "Monza", "car_model": "Car A"}, headers=h).json()
    assert [(s["laps"], s["note"]["setup_name"]) for s in hist["sessions"]] == [(30, "first"), (4, "last")]


def test_a_note_made_on_the_merged_session_is_still_found(client):
    """Before the fix the history of Car A showed one session of 34 laps, its note kept the start of the first lap.
    The session of those first laps keeps it; the later one is a session of its own."""
    from server.core.database import SessionLocal
    from server.core.models import SessionNote

    me, ids = _a_b_a(client, "Cut Orphan")
    h = headers(me)
    with SessionLocal() as db:
        db.add(SessionNote(driver_id=me["driver_id"], track_name="Monza", car_model="Car A", session_type=10,
                           session_start=START, setup_name="old", text="made before"))
        db.commit()
    note = client.get("/api/v1/stints/session-note", params={"lap_id": ids[0]}, headers=h).json()["note"]
    assert note and note["setup_name"] == "old"
    hist = client.get("/api/v1/training/history", params={"track_name": "Monza", "car_model": "Car A"}, headers=h).json()
    assert [s["note"]["setup_name"] if s["note"] else None for s in hist["sessions"]] == ["old", None]


def test_history_and_notes_do_not_merge_two_sessions_around_another_track(client):
    me = register(client, "Cut Spa")
    h = headers(me)
    rows = [(START + 60 * k, {"track_name": "Spa"}) for k in range(30)] + [(START + 1800, {"track_name": "Monza"})] \
        + [(START + 1860 + 60 * k, {"track_name": "Spa"}) for k in range(4)]
    ids = _add(me["driver_id"], rows)
    hist = client.get("/api/v1/training/history", params={"track_name": "Spa", "car_model": "499P"}, headers=h).json()
    assert [s["laps"] for s in hist["sessions"]] == [30, 4], "two sessions (before: one of 34 laps)"
    assert client.get("/api/v1/stints/session-note", params={"lap_id": ids[-1]}, headers=h).json()["session"]["started"] \
        == START + 1860
    sessions = client.get("/api/v1/dashboard/sessions", headers=h).json()["sessions"]
    assert [s["key_lap_id"] for s in sessions] == [ids[-1], ids[30], ids[29]]
    sectors = client.get("/telemetry/analysis/lap-sectors", params={"lap_id": ids[-1]}, headers=h).json()
    assert [l["id"] for l in sectors["laps"]] == ids[31:]
    old = client.get("/telemetry/analysis/sessions", params={"track_name": "Spa"}, headers=h).json()
    assert [len(s["laps"]) for s in old["sessions"]] == [4, 30]
