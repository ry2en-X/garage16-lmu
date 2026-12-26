"""V1.0.5 WP-E: default combination, period / team filters, sector bests and the theoretical best lap."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from server.core.database import SessionLocal
from server.core.models import Lap, Team, TeamMembership
from tests.leaderboard.test_driver_progress import _register, _ts

PUB = "/api/v1/public/leaderboards"
N = [0]


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _add(driver_id, lap_time, track="Monza", car_class="Hypercar", car_model="963", sectors=None, age_days=0.0,
         valid=True, review=None):
    N[0] += 1
    db = SessionLocal()
    try:
        db.add(Lap(
            driver_id=driver_id, track_name=track, car_name="Livery", car_class=car_class, car_model=car_model,
            session_type=10, lap_number=1, lap_time=lap_time, sector_times=sectors if sectors is not None else [30.0, 30.0, lap_time - 60.0],
            is_valid=valid, review_status=review, started_at=0.0, recorded_at=int(time.time() - age_days * 86400), sample_count=10,
            telemetry_hash=f"lb105-{N[0]}", telemetry_path="x", uploaded_at=_now() - timedelta(days=age_days),
        ))
        db.commit()
    finally:
        db.close()


def test_default_is_the_combination_with_most_drivers_then_laps_in_30_days(client):
    a, b, c = (_register(client, n) for n in ("Dflt1", "Dflt2", "Dflt3"))
    _add(a, 100.0, track="Fuji")                       # 1 driver, 1 lap — but the newest
    _add(a, 90.0, track="Imola", car_class="GT3")
    _add(b, 91.0, track="Imola", car_class="GT3")      # 2 drivers
    _add(c, 80.0, track="Spa", age_days=60)            # too old: 3 laps would win otherwise
    _add(c, 80.0, track="Spa", age_days=60)
    _add(c, 80.0, track="Spa", age_days=60)
    body = client.get(f"{PUB}/default").json()
    assert (body["track_name"], body["car_class"], body["drivers"], body["source"]) == ("Imola", "GT3", 2, "busiest")


def test_default_ties_go_to_more_laps_and_old_laps_fall_back_to_the_newest_combination(client):
    a, b = _register(client, "Tie1"), _register(client, "Tie2")
    _add(a, 100.0, track="Fuji", age_days=40)
    _add(b, 90.0, track="Imola", car_class="GT3", age_days=35)   # newest of the two, both outside 30 days
    body = client.get(f"{PUB}/default").json()
    assert body["source"] == "latest" and (body["track_name"], body["car_class"]) == ("Imola", "GT3")
    # inside the window: equal drivers (1) -> more laps wins
    _add(a, 99.0, track="Fuji", age_days=2)
    _add(a, 98.0, track="Fuji", age_days=1)
    _add(b, 97.0, track="Imola", car_class="GT3", age_days=1)
    body = client.get(f"{PUB}/default").json()
    assert body["track_name"] == "Fuji" and body["laps"] == 2 and body["source"] == "busiest"


def test_default_on_an_empty_server_and_it_ignores_unofficial_laps(client):
    empty = client.get(f"{PUB}/default").json()
    assert empty["source"] is None and empty["track_name"] is None
    a = _register(client, "Emp1")
    _add(a, 100.0, valid=False)
    _add(a, 101.0, review="held")
    assert client.get(f"{PUB}/default").json()["source"] is None
    assert client.get(f"{PUB}/default", params={"days": 0}).status_code == 422


def test_period_filter_keeps_only_recent_laps(client):
    a, b = _register(client, "Per1"), _register(client, "Per2")
    _add(a, 90.0, age_days=20)
    _add(a, 95.0, age_days=2)
    _add(b, 91.0, age_days=10)
    _add(b, 85.0, age_days=80)
    url = f"{PUB}/class/Monza/Hypercar"
    allrows = client.get(url).json()
    assert [r["lap_time"] for r in allrows] == [85.0, 90.0]
    d30 = client.get(url, params={"days": 30}).json()
    assert [(r["driver_name"], r["lap_time"]) for r in d30] == [("Per1", 90.0), ("Per2", 91.0)]
    d7 = client.get(url, params={"days": 7}).json()
    assert [(r["driver_name"], r["lap_time"]) for r in d7] == [("Per1", 95.0)]
    car = client.get(f"{PUB}/car/Monza/963", params={"days": 7}).json()
    assert [r["lap_time"] for r in car] == [95.0]


def test_team_filter_only_shows_the_teams_drivers(client):
    a, b, c = (_register(client, n) for n in ("Tm1", "Tm2", "Tm3"))
    for d, t in ((a, 90.0), (b, 91.0), (c, 80.0)):
        _add(d, t)
    db = SessionLocal()
    try:
        team = Team(name="T105", invite_code="ABC105X")
        db.add(team)
        db.flush()
        db.add_all([TeamMembership(team_id=team.id, driver_id=a, role="owner"), TeamMembership(team_id=team.id, driver_id=b, role="member")])
        db.commit()
        team_id = team.id
    finally:
        db.close()
    rows = client.get(f"{PUB}/class/Monza/Hypercar", params={"team_id": team_id}).json()
    assert [r["driver_name"] for r in rows] == ["Tm1", "Tm2"]
    assert client.get(f"{PUB}/class/Monza/Hypercar").json()[0]["driver_name"] == "Tm3"


def test_best_sectors_and_theoretical_best_per_driver(client):
    a, b = _register(client, "Sec1"), _register(client, "Sec2")
    _add(a, 90.0, sectors=[30.0, 30.0, 30.0])
    _add(a, 91.0, sectors=[29.5, 31.0, 30.5])          # better S1 on a slower lap
    _add(a, 89.0, sectors=[31.0, 29.0, 29.0], valid=False)   # invalid: never counts
    _add(b, 95.0, sectors=[31.5, None, 33.5])          # a null sector: no best for S2, no theoretical
    _add(b, 96.0, sectors=[0, 32.0, 0])                 # 0 is "not timed" as well
    rows = {r["driver_name"]: r for r in client.get(f"{PUB}/class/Monza/Hypercar").json()}
    assert rows["Sec1"]["best_sectors"] == [29.5, 30.0, 30.0]
    assert rows["Sec1"]["theoretical_best"] == 89.5
    assert rows["Sec2"]["best_sectors"] == [31.5, 32.0, 33.5]      # S2 from the second lap, S3 from the first
    assert rows["Sec2"]["theoretical_best"] is None   # 97.0 s would be slower than the 95.0 lap itself
    # the null sector of the ranked lap stays null in the row
    assert rows["Sec2"]["sector_times"] == [31.5, None, 33.5]


def test_theoretical_best_is_not_shown_when_a_sector_is_missing_or_implausible(client):
    a, b = _register(client, "Thr1"), _register(client, "Thr2")
    _add(a, 90.0, sectors=[30.0, None, 30.0])
    _add(b, 90.0, sectors=[40.0, 40.0, 40.0])           # sectors sum to 120 s: does not match the lap
    rows = {r["driver_name"]: r for r in client.get(f"{PUB}/class/Monza/Hypercar").json()}
    assert rows["Thr1"]["best_sectors"] == [30.0, None, 30.0] and rows["Thr1"]["theoretical_best"] is None
    assert rows["Thr2"]["theoretical_best"] is None


def test_on_a_class_board_the_sectors_come_from_the_car_of_the_best_lap_only(client):
    """Review finding K2: a driver with two models in one class — S1 of one car plus S2 of another is no lap
    any car could drive. The sector bests (and the theoretical best) use the model of the ranked lap."""
    a = _register(client, "TwoCars")
    _add(a, 90.0, car_model="963", sectors=[30.0, 30.0, 30.0])
    _add(a, 92.0, car_model="499P", sectors=[28.0, 28.0, 36.0])      # faster S1/S2, but another car
    row = {r["driver_name"]: r for r in client.get(f"{PUB}/class/Monza/Hypercar").json()}["TwoCars"]
    assert row["best_sectors"] == [30.0, 30.0, 30.0]
    assert row["theoretical_best"] == 90.0


def test_sector_bests_without_drivers_and_with_laps_that_have_no_sector_times(client):
    """The two guards of best_sectors_by_driver: no drivers -> nothing to read; a lap whose sector_times
    is not a list (an old upload without sectors) adds nothing — the driver keeps the bests of the others."""
    from server.laps.leaderboard_ranking import best_sectors_by_driver

    a = _register(client, "NoSectors")
    with SessionLocal() as db:
        assert best_sectors_by_driver(db, [], []) == {}
    _add(a, 91.0, sectors=[30.5, 30.5, 30.0])
    db = SessionLocal()
    try:
        db.add(Lap(driver_id=a, track_name="Monza", car_name="Livery", car_class="Hypercar", car_model="963",
                   session_type=10, lap_number=2, lap_time=90.5, sector_times=None, is_valid=True, started_at=0.0,
                   recorded_at=_ts("2026-11-02"), sample_count=10, telemetry_hash="lb105-nosectors", telemetry_path="x",
                   uploaded_at=_now()))
        db.commit()
    finally:
        db.close()
    with SessionLocal() as db:
        got = best_sectors_by_driver(db, [Lap.track_name == "Monza"], [a])
    assert got == {a: ([30.5, 30.5, 30.0], None)}
