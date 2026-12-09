"""V1.0.5 WP-G: set-up diary (session notes), goals, training history — through the real app,
laps inserted straight into the database (no telemetry files are read by any of this)."""

from __future__ import annotations

import itertools

from tests.analysis.test_analysis_end_to_end import _headers, _register

T0 = 1_700_000_000
_hash = itertools.count(1)


def _laps(driver_id, times, start, *, first_no=1, track="Imola", car="Oreca 07", stype=1, valid=lambda i: True, temp=30.0):
    from server.core.database import SessionLocal
    from server.core.models import Lap

    ids = []
    with SessionLocal() as db:
        for i, t in enumerate(times):
            lap = Lap(driver_id=driver_id, track_name=track, car_name=f"{car} #7", car_model=car, car_class="Hypercar",
                      session_type=stype, lap_number=first_no + i, lap_time=t, sector_times=[t / 3, t / 3, t / 3],
                      is_valid=valid(i), client_claimed_valid=True, started_at=0.0, recorded_at=start + 95 * i,
                      track_temp=temp, telemetry_hash=f"h{next(_hash)}", telemetry_path="none")
            db.add(lap)
            db.flush()
            ids.append(lap.id)
        db.commit()
    return ids


def _team(client, owner, member):
    team = client.post("/teams", json={"name": "Notes Team"}, headers=_headers(owner))
    assert team.status_code in (200, 201), team.text
    joined = client.post("/teams/join", json={"invite_code": team.json()["invite_code"]}, headers=_headers(member))
    assert joined.status_code in (200, 201), joined.text


NOTE = "/api/v1/stints/session-note"


def test_a_note_is_written_read_changed_and_deleted_by_its_driver(client):
    me = _register(client, "Writer")
    ids = _laps(me["driver_id"], [92.0, 91.5, 91.8], T0)
    h = _headers(me)
    assert client.get(NOTE, params={"lap_id": ids[0]}, headers=h).json()["note"] is None
    put = client.put(NOTE, json={"lap_id": ids[1], "setup_name": "  Low   wing ", "text": "Rear ARB +1\r\nBrake bias 56"}, headers=h)
    assert put.status_code == 200, put.text
    assert put.json()["note"]["setup_name"] == "Low wing" and put.json()["note"]["text"] == "Rear ARB +1\nBrake bias 56"
    # any lap of the session finds it
    assert client.get(NOTE, params={"lap_id": ids[2]}, headers=h).json()["note"]["setup_name"] == "Low wing"
    client.put(NOTE, json={"lap_id": ids[0], "setup_name": "Hard tyres"}, headers=h)
    assert client.get(NOTE, params={"lap_id": ids[0]}, headers=h).json()["note"] == {
        **client.get(NOTE, params={"lap_id": ids[0]}, headers=h).json()["note"], "setup_name": "Hard tyres", "text": None}
    # empty name and text = delete
    assert client.put(NOTE, json={"lap_id": ids[0], "setup_name": " ", "text": ""}, headers=h).json()["note"] is None
    assert client.get(NOTE, params={"lap_id": ids[0]}, headers=h).json()["note"] is None
    client.put(NOTE, json={"lap_id": ids[0], "text": "again"}, headers=h)
    assert client.delete(NOTE, params={"lap_id": ids[2]}, headers=h).status_code == 204
    assert client.get(NOTE, params={"lap_id": ids[0]}, headers=h).json()["note"] is None


def test_a_note_stays_with_its_session_when_a_lap_is_added_later(client):
    me = _register(client, "Late")
    ids = _laps(me["driver_id"], [92.0, 91.5], T0)
    h = _headers(me)
    client.put(NOTE, json={"lap_id": ids[0], "setup_name": "Run 1"}, headers=h)
    more = _laps(me["driver_id"], [91.4], T0 + 95 * 2, first_no=3)
    assert client.get(NOTE, params={"lap_id": more[0]}, headers=h).json()["note"]["setup_name"] == "Run 1"
    # the next day is another session without a note
    other = _laps(me["driver_id"], [91.0], T0 + 86_400, first_no=1)
    assert client.get(NOTE, params={"lap_id": other[0]}, headers=h).json()["note"] is None


def test_limits_and_input_cleaning(client):
    me = _register(client, "Limits")
    ids = _laps(me["driver_id"], [92.0], T0)
    h = _headers(me)
    assert client.put(NOTE, json={"lap_id": ids[0], "setup_name": "x" * 81}, headers=h).status_code == 422
    assert client.put(NOTE, json={"lap_id": ids[0], "text": "x" * 2001}, headers=h).status_code == 422
    assert client.put(NOTE, json={"lap_id": 0, "text": "x"}, headers=h).status_code == 422
    ok = client.put(NOTE, json={"lap_id": ids[0], "setup_name": "a\x00b\x07c", "text": "t" * 2000}, headers=h)
    assert ok.status_code == 200 and ok.json()["note"]["setup_name"] == "abc"
    assert client.put(NOTE, json={"lap_id": ids[0], "text": "x"}).status_code in (401, 403)
    assert client.get(NOTE, params={"lap_id": 999999}, headers=h).status_code == 404


def test_only_the_driver_writes_and_only_team_mates_read(client):
    me, mate, stranger = _register(client, "Owner"), _register(client, "Mate"), _register(client, "Stranger")
    _team(client, me, mate)
    ids = _laps(me["driver_id"], [92.0, 91.5, 91.8], T0, valid=lambda i: i != 2)
    client.put(NOTE, json={"lap_id": ids[0], "setup_name": "Secret", "text": "wing 7"}, headers=_headers(me))
    # a team mate reads it (on a valid lap), but cannot write or delete it
    read = client.get(NOTE, params={"lap_id": ids[0]}, headers=_headers(mate)).json()
    assert read["note"]["setup_name"] == "Secret" and read["own"] is False
    assert client.put(NOTE, json={"lap_id": ids[0], "setup_name": "mine"}, headers=_headers(mate)).status_code == 403
    assert client.delete(NOTE, params={"lap_id": ids[0]}, headers=_headers(mate)).status_code == 403
    assert client.get(NOTE, params={"lap_id": ids[2]}, headers=_headers(mate)).status_code == 404   # an invalid lap
    # somebody else sees nothing, and cannot tell whether the lap exists
    assert client.get(NOTE, params={"lap_id": ids[0]}, headers=_headers(stranger)).status_code == 404
    assert client.put(NOTE, json={"lap_id": ids[0], "setup_name": "x"}, headers=_headers(stranger)).status_code == 404
    assert client.get(NOTE, params={"lap_id": ids[0]}, headers=_headers(me)).json()["note"]["setup_name"] == "Secret"


GOALS = "/api/v1/goals"


def test_goals_are_set_listed_changed_and_deleted(client):
    me = _register(client, "Goalie")
    _laps(me["driver_id"], [93.0, 92.4], T0)
    h = _headers(me)
    body = {"track_name": "Imola", "car_model": "Oreca 07", "target_time": 91.5}
    put = client.put(GOALS, json=body, headers=h)
    assert put.status_code == 200, put.text
    g = put.json()
    assert g["target_time"] == 91.5 and g["best"] == 92.4 and g["start_time"] == 92.4 and g["gap"] == 0.9
    assert g["progress_pct"] == 0.0 and g["reached"] is False
    _laps(me["driver_id"], [91.9], T0 + 86_400)
    listed = client.get(GOALS, headers=h).json()["goals"]
    assert len(listed) == 1 and listed[0]["best"] == 91.9 and listed[0]["progress_pct"] == 55.6
    # the same combination: replaced, not doubled; sector goals give the sum as the time
    again = client.put(GOALS, json={**body, "target_time": None, "sector_times": [30.0, 31.0, 30.0]}, headers=h).json()
    assert again["target_time"] == 91.0 and again["sector_times"] == [30.0, 31.0, 30.0]
    assert len(client.get(GOALS, headers=h).json()["goals"]) == 1
    assert client.delete(GOALS, params={"track_name": "Imola", "car_model": "Oreca 07"}, headers=h).status_code == 204
    assert client.get(GOALS, headers=h).json()["goals"] == []


def test_goal_validation_and_privacy(client):
    me, other = _register(client, "Goal1"), _register(client, "Goal2")
    h = _headers(me)
    base = {"track_name": "Imola", "car_model": "Oreca 07"}
    for bad in ({"target_time": 5}, {"target_time": 5000}, {"target_time": -1}, {}, {"sector_times": [30, 31]},
                {"sector_times": [30, 0, 30]}, {"target_time": 95.0, "sector_times": [30, 31, 30]},
                {"target_time": 90, "car_model": ""}):
        assert client.put(GOALS, json={**base, **bad}, headers=h).status_code == 422, bad
    client.put(GOALS, json={**base, "target_time": 91.0}, headers=h)
    assert client.get(GOALS, headers=_headers(other)).json()["goals"] == []     # private
    assert client.get(GOALS).status_code in (401, 403)


def test_training_history_in_one_answer_with_notes_and_goal(client):
    me = _register(client, "Trainer")
    h = _headers(me)
    s1 = _laps(me["driver_id"], [93.0, 92.8, 92.9], T0)
    s2 = _laps(me["driver_id"], [92.0, 91.6, 91.8, 91.7, 91.9], T0 + 86_400, first_no=1, temp=35.0)
    _laps(me["driver_id"], [80.0], T0 + 2 * 86_400, car="Porsche 963")
    client.put(NOTE, json={"lap_id": s2[0], "setup_name": "Low wing", "text": "rear ARB +1"}, headers=h)
    client.put(GOALS, json={"track_name": "Imola", "car_model": "Oreca 07", "target_time": 91.0}, headers=h)
    res = client.get("/api/v1/training/history", params={"track_name": "Imola", "car_model": "Oreca 07"}, headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert [s["best"] for s in body["sessions"]] == [92.8, 91.6]
    first, second = body["sessions"]
    assert second["best_lap_id"] == s2[1] and second["key_lap_id"] == s2[-1] and second["track_temp"] == 35.0
    assert second["improvement"]["best"] == -1.2 and first["note"] is None
    assert second["note"] == {**second["note"], "setup_name": "Low wing", "text": "rear ARB +1"}
    assert second["consistency"]["detrended"] is True and first["consistency"]["detrended"] is False
    assert body["goal"]["target_time"] == 91.0 and body["goal"]["gap"] == 0.6
    assert body["goal"]["sectors"] and all(s["estimated"] for s in body["goal"]["sectors"])
    assert {c["car_model"] for c in body["car_models"]} == {"Oreca 07", "Porsche 963"} and body["driver"]["own"] is True
    # no car given: the car with the most laps
    assert client.get("/api/v1/training/history", params={"track_name": "Imola"}, headers=h).json()["car_model"] == "Oreca 07"
    empty = client.get("/api/v1/training/history", params={"track_name": "Spa", "car_model": "x"}, headers=h).json()
    assert empty["sessions"] == [] and empty["goal"] is None


def test_a_team_mates_history_has_valid_laps_notes_and_no_goal(client):
    me, mate, stranger = _register(client, "H1"), _register(client, "H2"), _register(client, "H3")
    _team(client, me, mate)
    ids = _laps(me["driver_id"], [92.0, 90.0, 91.0], T0, valid=lambda i: i != 1)
    client.put(NOTE, json={"lap_id": ids[0], "setup_name": "Mine"}, headers=_headers(me))
    client.put(GOALS, json={"track_name": "Imola", "car_model": "Oreca 07", "target_time": 90.0}, headers=_headers(me))
    res = client.get("/api/v1/training/history", params={"track_name": "Imola", "car_model": "Oreca 07", "driver_id": me["driver_id"]},
                     headers=_headers(mate))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["sessions"][0]["best"] == 91.0 and body["sessions"][0]["note"]["setup_name"] == "Mine"
    assert body["goal"] is None and body["driver"]["own"] is False and body["valid_laps_only"] is True
    assert client.get("/api/v1/training/history", params={"track_name": "Imola", "driver_id": me["driver_id"]},
                      headers=_headers(stranger)).status_code == 404


def test_the_note_goes_to_the_llm_interface_and_the_account_export_and_deletion(client):
    from server.core.database import SessionLocal
    from server.core.models import Driver, SessionNote, TrackGoal
    from server.llm import digest

    me = _register(client, "Exporter")
    ids = _laps(me["driver_id"], [92.0, 91.5], T0)
    h = _headers(me)
    client.put(NOTE, json={"lap_id": ids[0], "setup_name": "Low wing", "text": "rear ARB +1"}, headers=h)
    client.put(GOALS, json={"track_name": "Imola", "car_model": "Oreca 07", "target_time": 91.0}, headers=h)
    stranger = _register(client, "Stranger2")
    with SessionLocal() as db:
        viewer = db.get(Driver, me["driver_id"])
        from server.core.models import Lap
        from server.analysis.training_history import notes_for_laps

        laps = [db.get(Lap, i) for i in ids]
        found = notes_for_laps(db, viewer.id, [], laps)
        assert found == [{"lap_ids": ids, "note": {"setup_name": "Low wing", "text": "rear ARB +1"}}]
        assert digest._session_note(db, viewer, ids[1]) == {"setup_name": "Low wing", "text": "rear ARB +1"}
        # a driver who is no team mate gets no note (the session itself is listed, the note is None)
        assert notes_for_laps(db, stranger["driver_id"], [], laps)[0]["note"] is None
    export = client.get("/api/v1/accounts/me/export", headers=h)
    assert export.status_code == 200, export.text
    body = export.json()
    assert body["session_notes"][0]["setup_name"] == "Low wing" and body["track_goals"][0]["target_time"] == 91.0
    assert client.delete("/api/v1/accounts/me", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.query(SessionNote).count() == 0 and db.query(TrackGoal).count() == 0


def test_the_training_page_has_its_own_title_and_a_404_for_too_long_addresses(client):
    from server.core.database import SessionLocal
    from server.api.v1.pages import page_meta_for

    _laps(_register(client, "Meta")["driver_id"], [92.0], T0, track="Imola")
    with SessionLocal() as db:
        assert page_meta_for(db, "/training")["title"] == "Training history – Garage16"
        assert page_meta_for(db, "/training/imola")["status"] == 200
        assert page_meta_for(db, "/training/imola/oreca-07")["status"] == 200
        assert page_meta_for(db, "/training/a/b/c")["status"] == 404


def test_the_stint_session_brings_the_note_along_with_include_note(client):
    """V1.0.5: /stints/session?include=note — the Stint Analyzer shows the note without a second request."""
    me = _register(client, "Stinter")
    ids = _laps(me["driver_id"], [92.0, 91.5, 91.8], T0)
    h = _headers(me)
    url = "/telemetry/analysis/stints/session"
    first = client.get(url, params={"lap_id": ids[0], "include": "note"}, headers=h)
    assert first.status_code == 200, first.text
    assert first.json()["session_note"] is None
    client.put(NOTE, json={"lap_id": ids[1], "setup_name": "Low wing", "text": "rear ARB +1"}, headers=h)
    body = client.get(url, params={"lap_id": ids[2], "include": "rule_sets,note"}, headers=h).json()
    assert body["session_note"]["setup_name"] == "Low wing" and body["session_note"]["text"] == "rear ARB +1"
    assert "session_note" not in client.get(url, params={"lap_id": ids[2]}, headers=h).json()   # without include: as before


def test_a_team_mate_sees_the_note_when_the_sessions_first_lap_was_invalid(client):
    """Review finding W2: the note keeps the start over all laps; a team mate's history starts at the
    first VALID lap — the note must still be found (and not the one of the session before)."""
    me, mate = _register(client, "W2a"), _register(client, "W2b")
    _team(client, me, mate)
    earlier = _laps(me["driver_id"], [93.0, 92.5], T0 - 4 * 3600)                       # a session hours before
    ids = _laps(me["driver_id"], [99.0, 92.0, 91.5], T0, first_no=1, valid=lambda i: i != 0)   # invalid out-lap
    client.put(NOTE, json={"lap_id": earlier[0], "setup_name": "Old"}, headers=_headers(me))
    client.put(NOTE, json={"lap_id": ids[0], "setup_name": "New"}, headers=_headers(me))
    body = client.get("/api/v1/training/history", params={"track_name": "Imola", "car_model": "Oreca 07", "driver_id": me["driver_id"]},
                      headers=_headers(mate)).json()
    notes = [(s["best"], (s.get("note") or {}).get("setup_name")) for s in body["sessions"]]
    assert notes == [(92.5, "Old"), (91.5, "New")], notes


def test_a_goal_set_before_the_first_lap_shows_the_same_progress_everywhere(client):
    """Review finding K4: /goals and the training history start the bar at the same place."""
    me = _register(client, "K4")
    h = _headers(me)
    assert client.put(GOALS, json={"track_name": "Imola", "car_model": "Oreca 07", "target_time": 90.0}, headers=h).status_code == 200
    _laps(me["driver_id"], [94.0, 93.0], T0)                 # first session: best 93.0
    _laps(me["driver_id"], [92.0, 91.8], T0 + 6 * 3600)      # later: best 91.8
    goal = client.get(GOALS, headers=h).json()["goals"][0]
    history = client.get("/api/v1/training/history", params={"track_name": "Imola", "car_model": "Oreca 07"}, headers=h).json()
    assert goal["progress_pct"] == history["goal"]["progress_pct"] == 40.0   # (93.0 - 91.8) / (93.0 - 90.0)
