"""V1.1: driven laps per class/track/car and reference laps (server/api/v1/my_laps.py)."""

from __future__ import annotations

from sqlalchemy import event

from tests.analysis.test_analysis_end_to_end import _headers, _register
from tests.api.test_v105_notes_goals import T0, _laps

COUNTS = "/api/v1/drivers/me/lap-counts"
REF = "/api/v1/reference-laps"


def _set(lap_id, **fields):
    from server.core.database import SessionLocal
    from server.core.models import Lap

    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        for key, value in fields.items():
            setattr(lap, key, value)
        db.commit()


def _every_state(driver_id):
    """Every combination of valid and review state, on two tracks, two cars and one lap without class or model."""
    states = (None, "pending", "held", "cleared", "invalidated", "quarantined", "not_scored")
    n = 0
    for valid in (True, False):
        for review in states:
            track, car = ("Imola", "Oreca 07") if n % 3 else ("Fuji Speedway", "Porsche 963")
            lap = _laps(driver_id, [90.0 + n], T0 + 1000 * n, track=track, car=car, valid=lambda i, v=valid: v)[0]
            _set(lap, review_status=review)
            n += 1
    old = _laps(driver_id, [99.0], T0)[0]
    _set(old, car_model=None, car_class=None)
    return n + 1


def test_the_sum_of_the_driven_laps_is_the_profile(client):
    me = _register(client, "Counter")
    other = _register(client, "Other")
    total = _every_state(me["driver_id"])
    _laps(other["driver_id"], [80.0], T0)
    rows = client.get(COUNTS, headers=_headers(me)).json()["rows"]
    profile = client.get(f"/api/v1/public/drivers/{me['driver_id']}").json()
    sums = {k: sum(r[k] for r in rows) for k in ("valid", "invalid", "in_review", "not_scored")}
    assert sums == {"valid": profile["laps_accepted"], "invalid": profile["laps_invalid"],
                    "in_review": profile["laps_review"], "not_scored": profile["laps_not_scored"]}
    assert sum(sums.values()) == profile["laps_all"] == total
    assert all(sums.values())
    unnamed = [r for r in rows if r["car_class"] is None]
    assert len(unnamed) == 1 and unnamed[0]["car_model"].startswith("Oreca 07")


def test_the_driven_laps_take_one_query_and_are_private(client):
    from server.core import database

    me = _register(client, "Query")
    _every_state(me["driver_id"])
    statements = []

    def listener(conn, cursor, statement, *args):
        if "from laps" in statement.lower():
            statements.append(statement)

    event.listen(database.engine, "before_cursor_execute", listener)
    try:
        assert client.get(COUNTS, headers=_headers(me)).status_code == 200
    finally:
        event.remove(database.engine, "before_cursor_execute", listener)
    assert len(statements) == 1, statements
    assert client.get(COUNTS).status_code == 401


def test_a_reference_lap_is_set_replaced_listed_and_removed(client):
    me = _register(client, "Keeper")
    h = _headers(me)
    first, second = _laps(me["driver_id"], [92.0, 91.0], T0)
    elsewhere = _laps(me["driver_id"], [95.0], T0, track="Fuji Speedway")[0]
    assert client.get(REF, headers=h).json() == {"reference_laps": []}
    put = client.put(REF, json={"lap_id": first, "track_name": "Imola", "car_model": "Oreca 07"}, headers=h)
    assert put.status_code == 200, put.text
    assert put.json()["state"] == "ok" and put.json()["usable"] and put.json()["own"]
    assert client.put(REF, json={"lap_id": second}, headers=h).json()["lap_id"] == second
    client.put(REF, json={"lap_id": elsewhere}, headers=h)
    listed = client.get(REF, params={"track_name": "Imola", "car_model": "Oreca 07"}, headers=h).json()["reference_laps"]
    assert [r["lap_id"] for r in listed] == [second]
    assert len(client.get(REF, headers=h).json()["reference_laps"]) == 2
    # track and car must fit the lap
    for wrong in ({"track_name": "Fuji Speedway"}, {"car_model": "Porsche 963"}):
        assert client.put(REF, json={"lap_id": first, **wrong}, headers=h).status_code == 422
    stranger = _headers(_register(client, "Stranger"))
    assert client.get(REF, headers=stranger).json() == {"reference_laps": []}
    where = {"track_name": "Imola", "car_model": "Oreca 07"}
    assert client.delete(REF, params=where, headers=stranger).status_code == 204
    assert len(client.get(REF, headers=h).json()["reference_laps"]) == 2
    assert client.delete(REF, params=where, headers=h).status_code == 204
    assert [r["track_name"] for r in client.get(REF, headers=h).json()["reference_laps"]] == ["Fuji Speedway"]
    assert client.get(REF).status_code == 401


def test_only_a_lap_you_may_open_and_later_changes_are_states_not_errors(client):
    me, them = _register(client, "Viewer"), _register(client, "Owner")
    h = _headers(me)
    theirs = _laps(them["driver_id"], [90.0], T0)[0]
    bad = _laps(them["driver_id"], [89.0], T0, valid=lambda i: False)[0]
    assert client.put(REF, json={"lap_id": bad}, headers=h).status_code == 404
    assert client.put(REF, json={"lap_id": 987654}, headers=h).status_code == 404
    assert client.put(REF, json={"lap_id": theirs}, headers=h).json()["driver_name"] == "Owner"

    def one():
        entry = client.get(REF, headers=h).json()["reference_laps"][0]
        assert entry["usable"] is (entry["state"] == "ok")
        return entry

    _set(theirs, review_status="not_scored")
    assert one()["state"] == "not_official" and one()["lap_id"] == theirs
    _set(theirs, review_status=None, is_valid=False)
    assert one()["state"] == "not_visible" and one()["lap_id"] is None and one()["driver_name"] is None

    own = _laps(me["driver_id"], [93.0], T0, valid=lambda i: False)[0]
    assert client.put(REF, json={"lap_id": own}, headers=h).json()["state"] == "invalid"


def test_deleting_the_other_driver_leaves_a_note_and_export_and_deletion_cover_reference_laps(client):
    from server.core.database import SessionLocal
    from server.core.models import ReferenceLap

    me, them = _register(client, "Stays"), _register(client, "Leaves")
    h = _headers(me)
    theirs = _laps(them["driver_id"], [90.0], T0)[0]
    assert client.put(REF, json={"lap_id": theirs}, headers=h).status_code == 200
    assert client.delete("/api/v1/accounts/me", headers=_headers(them)).status_code == 204
    entry = client.get(REF, headers=h).json()["reference_laps"][0]
    assert entry["state"] == "deleted" and not entry["usable"] and entry["lap_id"] is None and entry["driver_name"] is None
    export = client.get("/api/v1/accounts/me/export", headers=h).json()["reference_laps"]
    assert [(r["track"], r["car_model"], r["lap_id"]) for r in export] == [("Imola", "Oreca 07", None)]
    assert client.delete("/api/v1/accounts/me", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.query(ReferenceLap).count() == 0
