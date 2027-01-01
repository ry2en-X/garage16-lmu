"""V1.2.1.1: a race with driver changes as one race. The point of all of it: two cars are never mixed, also when they are the
same model in the same livery, in the same race, at the same time."""

from __future__ import annotations

import random

import pytest

from server.analysis import team_races as rules
from server.core.database import SessionLocal
from server.core.models import Lap, TeamRace, TeamRacePart
from tests.helpers.v093 import headers, register
from tests.helpers.v106_wp6 import add_lap

SERVER, OTHER_SERVER = "a" * 16, "b" * 16
ZERO = 1_750_000_000
LAP = 100.0
CAR = {"track_name": "Le Mans", "car_model": "Ferrari 499P", "car_name": "499P Custom Team 2025 #397", "car_class": "Hypercar", "session_type": 10}


def drive(account, first, count, *, slot=7, server=SERVER, zero=ZERO, valid=True, **more):
    """Laps `first` .. of the race, back to back: lap n ends at n * 100 s of the session's clock. Returns their ids."""
    ids = []
    with SessionLocal() as db:
        for n in range(first, first + count):
            context = {"race_server": server, "slot": slot} if server else {"place": 1}
            lap = add_lap(db, account["driver_id"], **{**CAR, "lap_number": n, "lap_time": LAP, "started_at": (n - 1) * LAP,
                                                       "recorded_at": int(zero + n * LAP) + 2, "lap_context": context, "is_valid": valid, **more})
            ids.append(getattr(lap, "id", lap))
        db.commit()
    return ids


@pytest.fixture()
def team(client):
    people = [register(client, name) for name in ("Anna", "Bert", "Cleo", "Dora")]
    made = client.post("/teams", json={"name": "HyperMotion"}, headers=headers(people[0])).json()
    for person in people[1:]:
        assert client.post("/teams/join", json={"invite_code": made["invite_code"]}, headers=headers(person)).status_code == 200
    return made["id"], people


def _make(client, who, lap, team_id=None, name="24 h Le Mans", expect=201):
    resp = client.post("/api/v1/team-races", json={"lap_id": lap, "team_id": team_id, "name": name}, headers=headers(who))
    assert resp.status_code == expect, resp.text
    return resp.json().get("id")


def _join(client, who, race, lap):
    resp = client.post(f"/api/v1/team-races/{race}/parts", json={"lap_id": lap}, headers=headers(who))
    return resp.json()["status"] if resp.status_code == 201 else resp.json()["detail"]["code"] if isinstance(resp.json()["detail"], dict) else resp.status_code


def _read(client, who, race):
    resp = client.get(f"/api/v1/team-races/{race}", headers=headers(who))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_two_equal_cars_of_one_team_in_one_race_at_the_same_time(client, team):
    """Car 7: Anna, then Bert. Car 8, same model, livery and number, same server, same moment: Cleo, then Dora."""
    team_id, (anna, bert, cleo, dora) = team
    a, b = drive(anna, 1, 10), drive(bert, 11, 10)
    c, d = drive(cleo, 1, 10, slot=8), drive(dora, 11, 10, slot=8)
    seven, eight = _make(client, anna, a[3], team_id, "Car 7"), _make(client, cleo, c[0], team_id, "Car 8")
    assert _join(client, bert, seven, b[0]) == "in" and _join(client, dora, eight, d[9]) == "in"
    # everybody tries the other car, with every lap he has
    for who, race, laps in ((cleo, seven, c), (dora, seven, d), (anna, eight, a), (bert, eight, b)):
        assert {_join(client, who, race, lap) for lap in laps} == {"other_car"}
    assert [r["id"] for r in _read(client, dora, seven)["laps"]] == a + b
    assert [r["id"] for r in _read(client, anna, eight)["laps"]] == c + d


def test_the_same_without_lmus_word_by_the_clock_alone(client, team):
    """Older clients: nothing but the time tells the two cars apart. At the same moment it cannot be the same car, whatever the
    owner would say; afterwards nobody can know, so he has to confirm."""
    team_id, (anna, bert, cleo, dora) = team
    a, b = drive(anna, 1, 10, server=None), drive(bert, 11, 10, server=None)
    c, d = drive(cleo, 1, 10, server=None), drive(dora, 11, 10, server=None)
    race = _make(client, anna, a[0], team_id)
    assert _join(client, cleo, race, c[0]) == "simultaneous"
    assert _join(client, dora, race, d[0]) == "waiting" and _join(client, bert, race, b[0]) == "waiting"
    assert [r["id"] for r in _read(client, anna, race)["laps"]] == a, "nobody is in before the owner says so"
    parts = {p["driver"]["name"]: p for p in _read(client, anna, race)["parts"]}
    assert client.post(f"/api/v1/team-races/{race}/parts/{parts['Bert']['id']}/confirm", headers=headers(bert)).status_code == 403
    assert client.post(f"/api/v1/team-races/{race}/parts/{parts['Bert']['id']}/confirm", headers=headers(anna)).json() == {"status": "in"}
    refused = client.post(f"/api/v1/team-races/{race}/parts/{parts['Dora']['id']}/confirm", headers=headers(anna))
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "simultaneous", "Bert is in the car at that time"
    assert [r["id"] for r in _read(client, dora, race)["laps"]] == a + b


def test_what_is_driven_later_in_the_other_car_does_not_get_in(client, team):
    """Bert drives car 7, then without a pause car 8 (the same session for his PC), then car 7 again."""
    team_id, (anna, bert, *_rest) = team
    a, b = drive(anna, 1, 5), drive(bert, 6, 5)
    race = _make(client, anna, a[0], team_id)
    assert _join(client, bert, race, b[0]) == "in"
    drive(bert, 11, 5, slot=8)
    again = drive(bert, 16, 5)
    drive(bert, 1, 5, zero=ZERO + 86_400)                  # the next day, same server, same slot
    drive(bert, 21, 5, server=OTHER_SERVER)
    seen = _read(client, anna, race)
    assert [r["id"] for r in seen["laps"]] == a + b + again, "his later stint in this car belongs to it, nothing else"
    assert next(p for p in seen["parts"] if p["driver"]["name"] == "Bert")["left_out"] == {"other_car": 5}
    # by the clock alone it is the same: his old client's laps while Anna drives are left out
    with SessionLocal() as db:
        for row in db.query(Lap).all():
            row.lap_context = None
        db.query(TeamRacePart).update({"proven": False})
        db.query(TeamRace).update({"race_server": None, "slot": None})
        db.commit()
    both = drive(anna, 11, 3, server=None)
    seen = _read(client, anna, race)
    assert [r["driver_id"] for r in seen["laps"]].count(anna["driver_id"]) == 5 + len(both) - sum(
        n.get("simultaneous", 0) for n in [p["left_out"] for p in seen["parts"] if p["own"]])
    _assert_one_driver_at_a_time(seen)


def _assert_one_driver_at_a_time(seen):
    with SessionLocal() as db:
        laps = sorted((db.get(Lap, r["id"]) for r in seen["laps"]), key=lambda x: x.started_at)
        for before, after in zip(laps, laps[1:]):
            assert before.driver_id == after.driver_id or after.started_at >= before.started_at + before.lap_time - rules.TOGETHER_S


def test_whoever_tries_whatever(client, team):
    """Random races: three equal cars at the same time, drivers who change cars, old and new clients, and everybody tries to get
    every session of his into every race, and every owner confirms everything. Never two people in a car at once; never a lap LMU
    says is another car's; and a lap of another car only if somebody had to confirm it."""
    team_id, people = team
    rng = random.Random(1211)
    for turn in range(6):
        zero, server = ZERO + turn * 200_000, f"{turn:016x}"
        truth, sessions, races = {}, [], []
        for slot in (3, 4, 5):
            lap = 1
            while lap < 30:
                who, count = rng.choice(people), rng.randint(2, 9)
                busy = [s for s in sessions if s[0] is who and s[2] < lap + count and lap < s[3]]
                if not busy:                       # one person drives one car at a time
                    ids = drive(who, lap, count, slot=slot, server=server if rng.random() < 0.6 else None, zero=zero)
                    sessions.append((who, ids, lap, lap + count))
                    truth.update(dict.fromkeys(ids, slot))
                lap += count
        for who, ids, *_ in rng.sample(sessions, 4):
            races.append((_make(client, who, rng.choice(ids), team_id), who, truth[ids[0]]))
        tries = [(s, race) for s in sessions for race in races]
        rng.shuffle(tries)
        for (who, ids, *_), (race, _, _) in tries:
            assert _join(client, who, race, rng.choice(ids)) in {"in", "waiting", "already_in", *rules.REFUSED}
        for race, owner, slot in races:
            for stage in ("before", "after"):
                seen = _read(client, owner, race)
                _assert_one_driver_at_a_time(seen)
                with SessionLocal() as db:
                    row = db.get(TeamRace, race)
                    for lap in seen["laps"]:
                        known = db.get(Lap, lap["id"]).lap_context.get("slot")
                        assert row.slot is None or known is None or known == row.slot
                        if stage == "before" and row.slot is not None and lap["driver_id"] != owner["driver_id"]:
                            assert truth[lap["id"]] == slot
                for part in seen["parts"]:
                    if part["may_confirm"]:
                        answer = client.post(f"/api/v1/team-races/{race}/parts/{part['id']}/confirm", headers=headers(owner))
                        assert answer.status_code in (200, 409)


def test_another_race_and_another_combination_are_refused(client, team):
    team_id, (anna, bert, *_rest) = team
    race = _make(client, anna, drive(anna, 1, 5)[0], team_id)
    assert _join(client, bert, race, drive(bert, 6, 2, zero=ZERO + 7200)[0]) == "other_race"
    assert _join(client, bert, race, drive(bert, 6, 2, server=None, zero=ZERO + 7200)[0]) == "other_race"
    assert _join(client, bert, race, drive(bert, 6, 2, server=OTHER_SERVER)[0]) == "other_server"
    for more in ({"track_name": "Monza"}, {"car_model": "Porsche 963"}, {"session_type": 5}):
        assert _join(client, bert, race, drive(bert, 20, 2, **more)[0]) == "other_combination"
    assert _join(client, bert, race, drive(bert, 30, 2, car_name="499P Custom Team 2025 #398")[0]) == "waiting", "another number: ask"
    assert _join(client, anna, race, drive(anna, 6, 1)[0]) == "already_in"


def test_only_ones_own_session_and_only_in_ones_own_team(client, team):
    team_id, (anna, bert, *_rest) = team
    stranger = register(client, "Stranger")
    a, b, s = drive(anna, 1, 5), drive(bert, 6, 5), drive(stranger, 11, 5)
    race = _make(client, anna, a[0], team_id)
    assert _join(client, anna, race, b[0]) == 404, "not somebody else's laps, not even the owner"
    assert _join(client, stranger, race, s[0]) == 404
    for call in (client.get, client.delete):
        assert call(f"/api/v1/team-races/{race}", headers=headers(stranger)).status_code == 404
    assert client.get(f"/api/v1/team-races/{race}").status_code == 401
    assert client.get("/api/v1/team-races", headers=headers(stranger)).json() == {"races": [], "teams": []}
    _make(client, stranger, s[0], team_id, expect=404)
    _make(client, anna, b[0], team_id, expect=404)
    _make(client, anna, drive(anna, 30, 1, session_type=5)[0], team_id, expect=409)
    assert client.delete(f"/api/v1/team-races/{race}", headers=headers(bert)).status_code == 403


def test_the_race_reads_like_one_session(client, team):
    team_id, (anna, bert, *_rest) = team
    a = drive(anna, 1, 6)
    b = drive(bert, 8, 6, lap_time=98.0)                    # lap 7: half of it on each PC, nobody has it
    bad = drive(bert, 14, 1, valid=False, invalid_reason=["secret of Bert"])
    race = _make(client, anna, a[0], team_id)
    assert _join(client, bert, race, b[0]) == "in"
    seen = _read(client, anna, race)
    assert [r["id"] for r in seen["laps"]] == a + b + bad and "secret of Bert" not in str(seen)
    assert "secret of Bert" in str(_read(client, bert, race))
    assert [(s["reasons"], s["laps"]) for s in seen["stints"]] == [(["session_start"], 6), (["driver"], 7)]
    change = seen["driver_changes"]
    assert [(c["after_lap_id"], c["next_lap_id"], c["from"], c["to"]) for c in change] == [(a[-1], b[0], anna["driver_id"], bert["driver_id"])]
    assert change[0]["unrecorded_s"] == pytest.approx(102.0, abs=1)
    assert not any("gap_before" in r["flags"] for r in seen["laps"]), "the lap nobody has is the change itself"
    figures = {d["name"]: d for d in seen["drivers"]}
    assert figures["Anna"]["laps"] == 6 and figures["Bert"]["median"] == 98.0 and figures["Anna"]["driven_s"] == 600.0
    listed = client.get("/api/v1/team-races", headers=headers(bert)).json()
    assert listed["races"][0]["drivers"] == ["Anna", "Bert"] and listed["teams"] == [{"id": team_id, "name": "HyperMotion"}]
    assert [r["id"] for r in client.get("/api/v1/team-races", params={"lap_id": b[0]}, headers=headers(bert)).json()["races"]] == [race]
    later = drive(bert, 1, 1, zero=ZERO + 90_000)[0]
    assert client.get("/api/v1/team-races", params={"lap_id": later}, headers=headers(bert)).json()["races"] == []


def test_two_pcs_that_recorded_the_same_car_count_every_lap_once(client, team):
    team_id, (anna, bert, *_rest) = team
    a = drive(anna, 1, 6)
    race = _make(client, anna, a[0], team_id)
    both = drive(bert, 1, 10)                               # Bert's PC recorded Anna's laps too, as his own
    assert _join(client, bert, race, both[8]) == "in"
    seen = _read(client, anna, race)
    assert [r["id"] for r in seen["laps"]] == a + both[6:] and seen["parts"][1]["left_out"] == {"recorded_twice": 6}


def test_own_stints_recorded_apart_become_one(client):
    anna, bert = register(client, "Anna"), register(client, "Bert")
    first, second = drive(anna, 1, 5, server=None, session_type=5), drive(anna, 1, 5, server=None, zero=ZERO + 3600, session_type=5)
    other = drive(anna, 1, 2, server=None, zero=ZERO + 9000, session_type=5, car_model="Porsche 963")
    run = _make(client, anna, first[0], name="Long run")
    assert _join(client, anna, run, second[0]) == "in" and _join(client, anna, run, second[1]) == "already_in"
    assert _join(client, anna, run, other[0]) == "other_combination"
    seen = _read(client, anna, run)
    assert [r["id"] for r in seen["laps"]] == first + second and [s["reasons"] for s in seen["stints"]] == [["session_start"], ["joined"]]
    assert client.get(f"/api/v1/team-races/{run}", headers=headers(bert)).status_code == 404
    # apart again: the laps are as they were
    part = seen["parts"][1]["id"]
    assert client.delete(f"/api/v1/team-races/{run}/parts/{part}", headers=headers(anna)).status_code == 200
    assert [r["id"] for r in _read(client, anna, run)["laps"]] == first
    assert client.delete(f"/api/v1/team-races/{run}", headers=headers(anna)).status_code == 200
    with SessionLocal() as db:
        assert db.query(Lap).count() == 12 and db.query(TeamRacePart).count() == 0


def test_leaving_the_team_and_deleting_account_or_team(client, team):
    team_id, (anna, bert, cleo, _dora) = team
    a, b = drive(anna, 1, 5), drive(bert, 6, 5)
    drive(cleo, 11, 5)
    race = _make(client, bert, b[0], team_id)
    assert _join(client, anna, race, a[0]) == "in"
    alone = _make(client, cleo, drive(cleo, 20, 1)[0], team_id, "Alone")
    assert client.delete(f"/teams/{team_id}/members/{bert['driver_id']}", headers=headers(bert)).status_code == 200
    seen = _read(client, anna, race)
    assert [r["id"] for r in seen["laps"]] == a and seen["race"]["own"] is True, "his laps left with him, the race goes on with Anna"
    assert client.get(f"/api/v1/team-races/{race}", headers=headers(bert)).status_code == 404
    assert client.delete("/accounts/me", headers=headers(cleo)).status_code in (200, 204)
    assert client.get(f"/api/v1/team-races/{alone}", headers=headers(anna)).status_code == 404
    assert client.get("/accounts/me/export", headers=headers(anna)).json()["team_races"][0]["name"] == "24 h Le Mans"
    assert client.delete(f"/teams/{team_id}", headers=headers(anna)).status_code in (200, 204)
    with SessionLocal() as db:
        assert db.query(TeamRace).count() == 0 and db.query(TeamRacePart).count() == 0 and db.query(Lap).filter(Lap.driver_id == anna["driver_id"]).count() == 5


def test_a_race_made_with_deleted_laps_is_empty_and_no_error(client, team):
    team_id, (anna, *_rest) = team
    race = _make(client, anna, drive(anna, 1, 3, server=None)[0], team_id)
    with SessionLocal() as db:
        db.query(Lap).delete()
        db.commit()
    seen = _read(client, anna, race)
    assert seen["laps"] == [] and seen["drivers"] == [] and seen["parts"][0]["laps"] == 0
