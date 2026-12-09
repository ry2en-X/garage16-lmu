"""V1.0.5 WP-E: driver page in one answer, records grouped by track, readable track names, lap counts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from server.catalog.catalog import layout_label, track_display_name
from server.core.database import SessionLocal
from server.core.models import Lap
from tests.leaderboard.test_driver_progress import _register, _ts

URL = "/api/v1/public/drivers/{}"


def _add(driver_id, lap_time, track, car_model="963", car_class="Hypercar", livery="Penske #6", valid=True,
         review=None, uploaded=None, day="2026-11-01", n=[0]):
    n[0] += 1
    db = SessionLocal()
    try:
        lap = Lap(
            driver_id=driver_id, track_name=track, car_name=livery, car_class=car_class, car_model=car_model,
            session_type=10, lap_number=1, lap_time=lap_time, sector_times=[1, 1, 1], is_valid=valid,
            review_status=review, started_at=0.0, recorded_at=_ts(day), sample_count=10,
            telemetry_hash=f"v105-{n[0]}", telemetry_path="x",
        )
        if uploaded is not None:
            lap.uploaded_at = uploaded
        db.add(lap)
        db.commit()
    finally:
        db.close()


@pytest.mark.parametrize("raw,label", [
    ("Silverstone Grand Prix Circuit - WEC/ELMS", "WEC/ELMS"),
    ("Silverstone National Circuit", "National"),
    ("Circuit de la Sarthe Mulsanne", "Mulsanne"),
    ("Bahrain Paddock Circuit", "Paddock"),
    ("Circuit de la Sarthe", ""),
    ("Bahrain International Circuit", ""),
    ("Autodromo Nazionale Monza", ""),
    ("Nordschleife X", ""),
])
def test_layout_labels(raw, label):
    assert layout_label(raw) == label


def test_display_name_adds_the_layout_only_for_venues_with_several():
    assert track_display_name("Silverstone Grand Prix Circuit - WEC", 3) == "Silverstone · WEC"
    assert track_display_name("Silverstone Grand Prix Circuit - WEC", 1) == "Silverstone"
    assert track_display_name("Circuit de la Sarthe", 2) == "Circuit de la Sarthe (Le Mans)"


def test_catalog_sends_layout_names(client):
    d = _register(client, "Lay1")
    _add(d, 100.0, "Silverstone Grand Prix Circuit - WEC")
    _add(d, 101.0, "Silverstone National Circuit")
    venues = {v["venue"]: v for v in client.get("/api/v1/public/catalog/venues").json()}
    layouts = {x["track_name"]: x["layout"] for x in venues["Silverstone"]["layouts"]}
    assert layouts == {"Silverstone Grand Prix Circuit - WEC": "WEC", "Silverstone National Circuit": "National"}


def test_profile_one_answer_with_progress_and_counts(client):
    d = _register(client, "One1")
    _add(d, 100.0, "Monza")
    _add(d, 99.0, "Monza", day="2026-11-02")
    _add(d, 90.0, "Monza", valid=False)
    _add(d, 91.0, "Monza", review="held")
    plain = client.get(URL.format(d)).json()
    assert plain["progress"] is None
    body = client.get(URL.format(d), params={"include": "progress"}).json()
    assert body["progress"]["selected"] == {"track_name": "Monza", "car_model": "963"}
    assert [x["day"] for x in body["progress"]["days"]] == ["2026-11-01", "2026-11-02"]
    assert body["progress"]["combos"][0]["track_display"] == "Monza"
    # all 4 uploaded, 3 valid, 2 official
    assert (body["laps_all"], body["laps_valid"], body["total_laps"]) == (4, 3, 2)
    assert (body["tracks_driven"], body["cars_driven"]) == (1, 1)
    # the progress for a chosen combination
    other = client.get(URL.format(d), params={"include": "progress", "track": "Nowhere", "car_model": "x"}).json()
    assert other["progress"]["days"] == []


def test_records_grouped_by_track_last_driven_first_with_display_names(client):
    d = _register(client, "Grp1")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    old, mid, new = now - timedelta(days=9), now - timedelta(days=5), now - timedelta(days=1)
    _add(d, 95.0, "Silverstone Grand Prix Circuit - WEC", uploaded=old)
    _add(d, 80.0, "Autodromo Nazionale Monza", uploaded=mid)
    _add(d, 70.0, "Silverstone National Circuit", car_model="Oreca", car_class="LMP2 ELMS", uploaded=old)
    _add(d, 71.0, "Autodromo Nazionale Monza", car_model="Oreca", car_class="LMP2 ELMS", uploaded=mid)
    # a slower, newer lap on the WEC layout makes that track the last driven (no new record)
    _add(d, 99.0, "Silverstone Grand Prix Circuit - WEC", uploaded=new)
    recs = client.get(URL.format(d)).json()["personal_records"]
    # tracks in blocks, the block driven last first, Hypercar before LMP2 inside a block
    assert [(r["track_name"], r["car_class"]) for r in recs] == [
        ("Silverstone Grand Prix Circuit - WEC", "Hypercar"),
        ("Autodromo Nazionale Monza", "Hypercar"), ("Autodromo Nazionale Monza", "LMP2 ELMS"),
        ("Silverstone National Circuit", "LMP2 ELMS"),
    ]
    shown = {r["track_name"]: r["track_display"] for r in recs}
    assert shown["Silverstone Grand Prix Circuit - WEC"] == "Silverstone · WEC"
    assert shown["Silverstone National Circuit"] == "Silverstone · National"
    assert shown["Autodromo Nazionale Monza"] == "Monza"
    assert recs[0]["lap_time"] == 95.0 and recs[0]["class_best_time"] == 95.0
    assert recs[0]["car_model"] == "963" and recs[0]["car_name"] == "Penske #6"
