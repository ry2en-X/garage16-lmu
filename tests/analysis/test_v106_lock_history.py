"""V1.0.6 WP-6: the lock-up spots per lap (laps.lock_spots, migration 0025) and the brake-balance hint's basis:
how often the SAME wheel locked at the SAME spot in the last five laps of this driver, track and car.

NULL = not computed is never "did not lock"; the hint (>= 3 of 5) only comes from computed values."""
from __future__ import annotations

import numpy as np
import pytest
import sqlalchemy as sa

from server.analysis import lock_history as lh
from server.analysis.distribution import lock_spots, wheel_events
from server.analysis.telemetry_analysis import load_lap
from server.core.database import SessionLocal
from server.core.models import Lap
from tests.helpers.v093 import headers, register, upload_df
from tests.helpers.v106_wp6 import add_driver, add_lap, lock_distance, slip_lap

CH = ["slip_ratio_fl", "slip_ratio_fr", "slip_ratio_rl", "slip_ratio_rr"]


def _write(tmp_path, df, name="x"):
    path = tmp_path / f"{name}.parquet"
    df.to_parquet(path, index=False)
    return path


# ---------------------------------------------------------------- the measurement

def test_a_locked_wheel_is_stored_where_it_locked_and_is_the_events_views_lock_up(tmp_path):
    df = slip_lap(lock_at=50.0)
    path = _write(tmp_path, df)
    spots = lh.spots_for_file(path)
    assert [s["wheel"] for s in spots] == ["fl"]
    assert spots[0]["at"] == pytest.approx(lock_distance(df, 50.0), abs=5.0)
    assert spots[0]["until"] > spots[0]["at"] and spots[0]["peak"] == pytest.approx(-50.0, abs=2.0)
    events = [e for e in wheel_events(load_lap(path, CH)) if e["type"] == "lockup"]
    assert [{k: e[k] for k in ("wheel", "at", "until", "peak")} for e in events] == spots, "one measurement, two views"


def test_no_lock_is_an_empty_list_and_no_slip_channels_is_none(tmp_path):
    assert lh.spots_for_file(_write(tmp_path, slip_lap(), "clean")) == []
    plain = slip_lap(with_slip=False)          # extended columns are zero: the tyre radius cannot be estimated
    assert lh.spots_for_file(_write(tmp_path, plain, "plain")) is None, "nothing measured is not 'nothing locked'"
    assert lock_spots(load_lap(_write(tmp_path, plain, "plain2"), CH)) is None


def test_an_unreadable_or_missing_file_gives_none_and_never_raises(tmp_path):
    assert lh.spots_for_file(tmp_path / "missing.parquet") is None
    bad = tmp_path / "bad.parquet"
    bad.write_bytes(b"not a parquet file")
    assert lh.spots_for_file(bad) is None


def test_an_unexpected_error_in_the_measurement_gives_none_and_a_warning(tmp_path, monkeypatch, caplog):
    from server.analysis import telemetry_analysis

    monkeypatch.setattr(telemetry_analysis, "load_lap", lambda *a, **k: (_ for _ in ()).throw(ValueError("odd file")))
    with caplog.at_level("WARNING", logger="garage16.lock_history"):
        assert lh.spots_for_file(tmp_path / "x.parquet") is None
    assert "could not be measured" in caplog.text


def test_wheelspin_does_not_end_up_in_the_spots_and_many_events_do_not_hide_a_lock(tmp_path):
    df = slip_lap(lock_at=50.0)
    t = df["t"].to_numpy(float)
    # wheelspin on the throttle at rl (fast rotation), long enough to be an event
    i = int(np.argmin(np.abs(t - 20.0)))
    v = df["speed"].to_numpy(float)
    df.loc[i:i + 20, "rotation_rl"] = (v[i:i + 21] * 1.5 / 0.34).astype(np.float32)
    df.loc[i:i + 20, "throttle"] = 1.0
    df.loc[i:i + 20, "brake"] = 0.0
    spots = lh.spots_for_file(_write(tmp_path, df))
    assert {s["wheel"] for s in spots} == {"fl"}


# ---------------------------------------------------------------- same spot

def test_same_spot_needs_the_same_wheel_and_middles_within_60_m():
    a = {"wheel": "fl", "at": 1000.0, "until": 1010.0}
    assert lh.same_spot(a, {"wheel": "fl", "at": 1040.0, "until": 1052.0})            # middles 1005 / 1046
    assert not lh.same_spot(a, {"wheel": "fl", "at": 1100.0, "until": 1110.0})        # 100 m apart
    assert not lh.same_spot(a, {"wheel": "fr", "at": 1000.0, "until": 1010.0})        # another wheel
    assert lh.same_spot({"wheel": "fl", "at": 1000.0}, {"wheel": "fl", "at": 1050.0}), "a spot without 'until' is a point"
    assert not lh.same_spot({"wheel": "fl"}, {"wheel": "fl", "at": 1.0}), "no position, no match"


# ---------------------------------------------------------------- the window

def _spot(wheel="fl", at=1000.0):
    return {"wheel": wheel, "at": at, "until": at + 8.0, "peak": -30.0}


def _history(db, lap):
    db.expire_all()
    return lh.history_for(db, db.get(Lap, lap.id))


def test_three_of_the_last_five_laps_at_the_same_spot(client):
    with SessionLocal() as db:
        d = add_driver(db)
        laps = [add_lap(db, d.id, lock_spots=[_spot()] if n in (0, 2, 4) else []) for n in range(5)]
        db.commit()
        h = _history(db, laps[4])
        assert h == {"laps": 5, "of": 5, "min": 3, "events": [{"wheel": "fl", "at": 1000.0, "count": 3}]}
        # the lap in the middle only looks back: laps 0..2, two of them locked
        assert _history(db, laps[2])["events"][0]["count"] == 2 and _history(db, laps[2])["laps"] == 3


def test_only_the_last_five_laps_count_the_sixth_is_out(client):
    with SessionLocal() as db:
        d = add_driver(db)
        laps = [add_lap(db, d.id, lock_spots=[_spot()] if n in (0, 1, 5) else []) for n in range(6)]
        db.commit()
        h = _history(db, laps[5])
        assert h["laps"] == 5 and h["events"][0]["count"] == 2, "laps 1..5 are the window: lap 0 (a lock) is the sixth back"


def test_other_track_other_car_other_driver_and_later_laps_are_not_in_the_window(client):
    with SessionLocal() as db:
        d, other = add_driver(db), add_driver(db, "Other")
        add_lap(db, d.id, track_name="Monza", lock_spots=[_spot()])
        add_lap(db, d.id, car_model="Z4", car_name="Z4 #2", lock_spots=[_spot()])
        add_lap(db, other.id, lock_spots=[_spot()])
        mine = add_lap(db, d.id, lock_spots=[_spot()])
        later = add_lap(db, d.id, lock_spots=[_spot()])
        db.commit()
        assert _history(db, mine) == {"laps": 1, "of": 5, "min": 3, "events": [{"wheel": "fl", "at": 1000.0, "count": 1}]}
        assert _history(db, later)["laps"] == 2


def test_the_car_is_the_model_or_without_one_the_car_name(client):
    with SessionLocal() as db:
        d = add_driver(db)
        a = add_lap(db, d.id, car_model=None, car_name="Old #1", lock_spots=[_spot()])
        b = add_lap(db, d.id, car_model=None, car_name="Old #1", lock_spots=[_spot()])
        add_lap(db, d.id, car_model=None, car_name="Old #2", lock_spots=[_spot()])
        c = add_lap(db, d.id, car_model=None, car_name="Old #1", lock_spots=[_spot()])
        db.commit()
        assert _history(db, c)["laps"] == 3 and _history(db, a)["laps"] == 1 and _history(db, b)["laps"] == 2


def test_not_computed_laps_are_not_in_the_window_and_not_counted_as_clean(client):
    with SessionLocal() as db:
        d = add_driver(db)
        add_lap(db, d.id, lock_spots=[_spot()])
        add_lap(db, d.id, lock_spots=None)          # not computed: skipped, not a clean lap
        add_lap(db, d.id, lock_spots=[_spot()])
        mine = add_lap(db, d.id, lock_spots=[_spot()])
        db.commit()
        h = _history(db, mine)
        assert h["laps"] == 3 and h["events"][0]["count"] == 3
        assert db.execute(sa.text("SELECT COUNT(*) FROM laps WHERE lock_spots IS NULL")).scalar() == 1, "SQL NULL, not JSON null"


def test_a_lap_whose_own_spots_are_not_computed_has_no_history(client):
    with SessionLocal() as db:
        d = add_driver(db)
        add_lap(db, d.id, lock_spots=[_spot()])
        mine = add_lap(db, d.id, lock_spots=None)
        db.commit()
        assert _history(db, mine) is None


def test_a_lap_without_a_lock_has_an_empty_event_list_and_another_wheel_or_corner_is_another_event(client):
    with SessionLocal() as db:
        d = add_driver(db)
        add_lap(db, d.id, lock_spots=[_spot("fl", 1000.0), _spot("fr", 1000.0)])
        add_lap(db, d.id, lock_spots=[_spot("fl", 3000.0)])
        add_lap(db, d.id, lock_spots=[_spot("fl", 1030.0)])
        mine = add_lap(db, d.id, lock_spots=[_spot("fl", 1000.0), _spot("fr", 1000.0), _spot("fl", 3000.0)])
        clean = add_lap(db, d.id, lock_spots=[])
        db.commit()
        by = {(e["wheel"], e["at"]): e["count"] for e in _history(db, mine)["events"]}
        assert by == {("fl", 1000.0): 3, ("fr", 1000.0): 2, ("fl", 3000.0): 2}
        assert _history(db, clean)["events"] == []


def test_garbage_in_the_stored_values_is_skipped(client):
    with SessionLocal() as db:
        d = add_driver(db)
        add_lap(db, d.id, lock_spots={"not": "a list"})
        add_lap(db, d.id, lock_spots=["x", {"wheel": "fl"}, _spot()])
        mine = add_lap(db, d.id, lock_spots=[_spot(), "junk", {"wheel": "fl", "at": "far"}])
        db.commit()
        h = _history(db, mine)
        assert h["laps"] == 2 and h["events"] == [{"wheel": "fl", "at": 1000.0, "count": 2}]


# ---------------------------------------------------------------- upload, events endpoint, refresh

def _upload(client, me, seed, lock_at, n, **kw):
    return upload_df(client, me, slip_lap(seed=seed, lock_at=lock_at), lap_number=n, recorded_at=1_700_000_000 + n * 100, **kw)["lap_id"]


def _stored(lap_id):
    with SessionLocal() as db:
        return db.get(Lap, lap_id).lock_spots


def test_the_upload_stores_the_spots_none_without_slip_and_empty_without_a_lock(client):
    me = register(client, "Spots")
    locked = _upload(client, me, 1, 50.0, 1)
    clean = _upload(client, me, 2, None, 2)
    plain = upload_df(client, me, slip_lap(seed=3, with_slip=False), lap_number=3, recorded_at=1_700_000_300)["lap_id"]
    assert [s["wheel"] for s in _stored(locked)] == ["fl"]
    assert _stored(clean) == []
    assert _stored(plain) is None
    with SessionLocal() as db:
        assert db.execute(sa.text("SELECT COUNT(*) FROM laps WHERE id = :i AND lock_spots IS NULL"), {"i": plain}).scalar() == 1


def test_the_events_answer_carries_the_history_only_for_the_owner_and_changes_its_etag_when_it_grows(client):
    me = register(client, "Hist")
    ids = [_upload(client, me, n, 50.0 if n in (1, 2, 4) else None, n) for n in range(1, 5)]
    resp = client.get("/telemetry/analysis/events", params={"lap_a": ids[3]}, headers=headers(me))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    hist = body["lock_history"]
    assert hist["laps"] == 4 and hist["of"] == 5 and hist["min"] == 3
    assert [(e["wheel"], e["count"]) for e in hist["events"]] == [("fl", 3)]
    lockup = [e for e in body["wheels"]["a"] if e["type"] == "lockup"][0]
    assert hist["events"][0]["at"] == lockup["at"], "the history's entry is Lap 1's own lock-up (JS matches by wheel and start)"
    etag = resp.headers["etag"]
    assert client.get("/telemetry/analysis/events", params={"lap_a": ids[3]}, headers={**headers(me), "If-None-Match": etag}).status_code == 304
    # a lap computed later changes the answer, so the cached validator must not hold
    with SessionLocal() as db:
        db.get(Lap, ids[2]).lock_spots = [{"wheel": "fl", "at": lockup["at"], "until": lockup["until"], "peak": -40.0}]
        db.commit()
    again = client.get("/telemetry/analysis/events", params={"lap_a": ids[3]}, headers={**headers(me), "If-None-Match": etag})
    assert again.status_code == 200 and again.json()["lock_history"]["events"][0]["count"] == 4
    # somebody else looking at the lap does not learn about the owner's other laps
    stranger = register(client, "Other")
    assert client.get("/telemetry/analysis/events", params={"lap_a": ids[3]}, headers=headers(stranger)).json()["lock_history"] is None
    # ... and the compare answer embeds the same history
    cmp = client.get("/telemetry/analysis/compare", params={"lap_a": ids[3], "lap_b": ids[0], "include": "events"}, headers=headers(me))
    assert cmp.status_code == 200 and cmp.json()["included"]["events"]["lock_history"]["laps"] == 4


def test_a_lap_without_computed_spots_gets_null_not_zero(client):
    me = register(client, "Null")
    a = _upload(client, me, 1, 50.0, 1)
    b = _upload(client, me, 2, 50.0, 2)
    with SessionLocal() as db:
        db.get(Lap, b).lock_spots = None
        db.commit()
    assert client.get("/telemetry/analysis/events", params={"lap_a": b}, headers=headers(me)).json()["lock_history"] is None
    assert client.get("/telemetry/analysis/events", params={"lap_a": a}, headers=headers(me)).json()["lock_history"]["laps"] == 1


def test_history_errors_never_break_the_events_answer(client, monkeypatch):
    me = register(client, "Boom")
    a = _upload(client, me, 1, 50.0, 1)
    monkeypatch.setattr("server.api.v1.analysis.history_for", lambda db, lap: (_ for _ in ()).throw(RuntimeError("x")))
    resp = client.get("/telemetry/analysis/events", params={"lap_a": a}, headers=headers(me))
    assert resp.status_code == 200 and resp.json()["lock_history"] is None


def test_the_figures_refresh_fills_in_old_laps_and_leaves_unmeasurable_ones_null(client, tmp_path):
    from server.analysis.lap_insights import INSIGHTS_VERSION
    from server.ops.consistency import recompute_figures, stale_figure_ids

    me = register(client, "Refresh")
    locked = _upload(client, me, 1, 50.0, 1)
    plain = upload_df(client, me, slip_lap(seed=3, with_slip=False), lap_number=2, recorded_at=1_700_000_200)["lap_id"]
    with SessionLocal() as db:   # laps from before V1.0.6: older figures, no spots
        for lap_id in (locked, plain):
            lap = db.get(Lap, lap_id)
            lap.lap_stats = {**lap.lap_stats, "version": INSIGHTS_VERSION - 1}
            lap.lock_spots = None
        db.commit()
    with SessionLocal() as db:
        assert {locked, plain} <= set(stale_figure_ids(db)), "the version counter finds them"
        result = recompute_figures(db, batch=1)
        assert result["failed"] == 0
    assert [s["wheel"] for s in _stored(locked)] == ["fl"]
    assert _stored(plain) is None, "no slip channels: stays 'not computed'"
    with SessionLocal() as db:
        assert not {locked, plain} & set(stale_figure_ids(db))


def test_a_stored_value_is_not_wiped_when_a_later_measurement_is_impossible(client, monkeypatch):
    from server.ops import consistency

    me = register(client, "Keep")
    a = _upload(client, me, 1, 50.0, 1)
    before = _stored(a)
    assert before
    monkeypatch.setattr(consistency, "spots_for_file", lambda path: None)
    with SessionLocal() as db:
        consistency.recompute_figures(db, lap_ids=[a])
    assert _stored(a) == before


def test_the_data_export_lists_the_spots_and_deleting_the_account_removes_them(client):
    me = register(client, "Export")
    a = _upload(client, me, 1, 50.0, 1)
    export = client.get("/accounts/me/export", headers=headers(me)).json()
    assert export["lap_files"][0]["lock_spots"] == _stored(a)
    assert client.delete("/accounts/me", headers=headers(me)).status_code == 204
    with SessionLocal() as db:
        assert db.execute(sa.text("SELECT COUNT(*) FROM laps WHERE id = :i"), {"i": a}).scalar() == 0, "the spots go with the lap"
