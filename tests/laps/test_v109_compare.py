"""V1.0.9 (A2): a lap against the laps the server already knows (server/laps/lap_compare.py): track length and
path, sector times, car signals, near copies. Every rule with honest and with forged data; honest laps, also of
drivers far more consistent than people are, must stay silent. The laps are modelled (tests/helpers/driven_laps.py)."""
from __future__ import annotations

import itertools
from functools import lru_cache

import numpy as np
import pytest

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import lap_compare as lc
from server.laps import lap_trace
from tests.helpers.driven_laps import GT3, HYPERCAR, LAYOUTS, drive
from tests.helpers.v093 import lap_row, register, upload_df

ADMIN = {"X-Admin-Token": "test-admin-token"}
TRACK = "Short GP"


@lru_cache(maxsize=None)
def _drive(*args, **kw):
    return drive(*args, **kw)


def _trace(lap, df=None, sectors=None):
    df = lap.df if df is None else df
    return lap_trace.compute({c: df[c].to_numpy(dtype=float) for c in df}, tail=lap.tail_samples, sector_times=sectors or lap.sectors)


def _known(lap_id, driver_id, lap, *, cleared=False, reference=True, df=None, tank="car", **changed):
    trace = _trace(lap, df).stored
    car = {**trace["car"], **{k: v for k, v in changed.items() if k in ("rpm", "gear", "vmax", "hybrid")}}
    trace = {**trace, **{k: v for k, v in changed.items() if k not in car}, "car": car}
    return lc.Known(lap_id, driver_id, trace, reference, cleared, lap.car.tank if tank == "car" else tank)


def _refs(track=TRACK, car=HYPERCAR, drivers=(1, 2), laps=4, **changed):
    known = [_known(10 * d + n, d, _drive(track, car, d, n), **changed) for d in drivers for n in range(laps)]
    known.sort(key=lambda k: -k.lap_id)
    return lc.References(known, known)


def _codes(lap, refs, driver_id=3, df=None, sectors=None, tank="car"):
    found = lc.compare(_trace(lap, df, sectors), refs, driver_id=driver_id, sector_times=sectors or lap.sectors,
                       tank=lap.car.tank if tank == "car" else tank)
    return dict(found)


def _upload(client, account, lap, n, *, df=None, **changed):
    meta = {**lap.meta(), "lap_number": n, "recorded_at": 1_700_000_000 + 100 * n, "started_at": 100.0 * n, **changed}
    return lap_row(upload_df(client, account, lap.df if df is None else df, driven=False, **meta)["lap_id"])


def _found(lap):
    return [f["code"] for f in lap.validation["findings"] if f["severity"] != "info"]


# ---------------------------------------------------------------- honest laps

@pytest.mark.parametrize("track", sorted(LAYOUTS))
@pytest.mark.parametrize("car", [HYPERCAR, GT3], ids=lambda c: c.key)
def test_honest_laps_are_never_reported(track, car):
    refs = _refs(track, car)
    for driver, n in ((1, 20), (2, 21), (3, 22)):
        assert _codes(_drive(track, car, driver, n), refs, driver) == {}
    slow = _drive(track, car, 3, 23, pace=0.9)                    # a careful first visit
    assert slow.lap_time > 1.05 * _drive(track, car, 3, 22).lap_time and _codes(slow, refs) == {}


def test_a_whole_evening_through_the_real_endpoint_stays_valid(client):
    a, b = register(client, "Ana"), register(client, "Bo")
    laps = [_upload(client, account, _drive(TRACK, HYPERCAR, driver, n), n)
            for n in range(1, 7) for driver, account in ((1, a), (2, b))]
    assert [(lap.is_valid, lap.review_status, _found(lap)) for lap in laps] == [(True, None, [])] * 12
    # different cars on the same track, the same car on another one
    assert _found(_upload(client, a, _drive(TRACK, GT3, 1, 1), 20)) == []
    assert _found(_upload(client, a, _drive("Long GP", HYPERCAR, 1, 1), 21)) == []


# ---------------------------------------------------------------- near copies

def _forge(df, kind, rng):
    df = df.copy()
    n = len(df)
    if kind == "noise":
        for column, sd in (("pos_x", 0.05), ("pos_z", 0.05), ("speed", 0.1), ("steering", 0.003)):
            df[column] += rng.normal(0, sd, n)
    elif kind == "more noise":
        for column, sd in (("pos_x", 0.15), ("pos_z", 0.15), ("speed", 0.2), ("steering", 0.01)):
            df[column] += rng.normal(0, sd, n)
    elif kind == "driven faster":
        df["t"], df["speed"] = df["t"] * 0.985, df["speed"] / 0.985
    elif kind == "start cut off":
        df = df.iloc[90:].reset_index(drop=True)
        df["t"] -= df["t"].iloc[0]
    elif kind == "every second sample":
        df = df.iloc[::2].reset_index(drop=True)
    elif kind == "one corner redone":
        part = df.index[n // 3:n // 2]
        df.loc[part, "speed"] *= 1.02
        df.loc[part, "pos_x"] += 0.6
    elif kind == "other speeds only at the end":
        part = df.index[int(0.75 * n):]
        df.loc[part, "speed"] *= 1.01
    return df


KINDS = ("unchanged", "noise", "more noise", "driven faster", "start cut off", "every second sample", "one corner redone",
         "other speeds only at the end")


@pytest.mark.parametrize("track", sorted(LAYOUTS))
@pytest.mark.parametrize("kind", KINDS)
def test_a_changed_copy_is_recognised(track, kind):
    original = _drive(track, HYPERCAR, 1, 1)
    refs = lc.References([_known(7, 1, original)])
    copy = _forge(original.df, kind, np.random.default_rng(5))
    other = _codes(original, refs, driver_id=2, df=copy)["telemetry_near_copy"]
    assert other["lap_id"] == 7 and other["own"] is False and other["share_pct"] >= 70
    assert _codes(original, refs, driver_id=1, df=copy)["telemetry_near_copy"]["own"] is True


def _similarities(track, car, driver, spread, laps=7):
    prints = [lap_trace.unpack(_trace(_drive(track, car, driver, n, spread=spread)).stored) for n in range(laps)]
    return [lc.similarity(a, b) for a, b in itertools.combinations(prints, 2)]


@pytest.mark.parametrize("track", sorted(LAYOUTS))
def test_two_honest_laps_keep_a_wide_distance_from_the_limit(track):
    """The margin (docs/QUALITY.md): a consistent driver, and one three times as consistent (line within about
    10 cm, corner speeds within 0.25 %, which people do not manage lap after lap)."""
    for car in (HYPERCAR, GT3):
        assert max(_similarities(track, car, 1, 1.0)) <= 0.15
        assert max(_similarities(track, car, 1, 0.3)) <= 0.45 < lc.COPY_SHARE


def test_laps_with_nothing_to_recognise_them_by_are_not_compared():
    lap = _drive(TRACK, HYPERCAR, 1, 1)
    own = lap_trace.unpack(_trace(lap).stored)
    steady = lap.df.copy()
    steady["speed"] = 50.0
    assert lc.similarity(lap_trace.unpack(_trace(lap, steady).stored), own) == 0.0
    flat = lap_trace.unpack(_trace(lap, steady).stored)
    assert lc.similarity(flat, flat) == 0.0
    assert lc.similarity((own[0], own[1][:10]), own) == 0.0 and lc.similarity((500, own[1]), own) == 0.0
    double = own[1].copy()
    double["v"] = own[1]["v"] * 1.5
    assert lc.similarity((own[0], double), own) == 0.0                 # another car, not a lap driven a little faster


def test_a_copy_through_the_real_endpoint_is_held_and_sets_no_record(client):
    a, b = register(client, "Original"), register(client, "Copier")
    lap = _drive(TRACK, HYPERCAR, 1, 1)
    first = _upload(client, a, lap, 1)
    df = _forge(lap.df, "driven faster", None)
    seconds = [round(s * 0.985, 4) for s in lap.sectors]
    copy = _upload(client, b, lap, 2, df=df, lap_time=round(sum(seconds), 4), sector_times=seconds)
    assert copy.lap_time < first.lap_time and copy.is_valid and copy.review_status == "held"
    [finding] = [f for f in copy.validation["findings"] if f["code"] == "telemetry_near_copy"]
    assert finding["detail"] == {"share_pct": 100, "lap_id": first.id, "own": False}
    # the driver's own older lap, sent again as a new and faster one
    own = _upload(client, a, lap, 3, df=_forge(df, "noise", np.random.default_rng(2)), lap_time=round(sum(seconds), 4), sector_times=seconds)
    assert own.review_status == "held" and "telemetry_near_copy" in _found(own)
    board = client.get("/leaderboard/car/Short%20GP/499P").json()
    assert [(r["driver_name"], r["lap_time"]) for r in board] == [("Original", first.lap_time)]


def test_a_held_lap_copied_again_is_still_a_copy(client):
    a = register(client, "Persistent")
    lap = _drive(TRACK, HYPERCAR, 1, 1)
    _upload(client, a, lap, 1)
    again = [_upload(client, a, lap, n, df=_forge(lap.df, "noise", np.random.default_rng(n))) for n in (2, 3)]
    assert [x.review_status for x in again] == ["held", "held"]


def test_garage16_running_twice_is_still_answered_with_the_first_lap(client):
    """Two copies of the client record the same lap at their own polls: one lap, no review (telemetry.py step 5b)."""
    me = register(client, "Twice")
    lap = _drive(TRACK, HYPERCAR, 1, 1)
    first = _upload(client, me, lap, 1)
    meta = {**lap.meta(), "lap_number": 1, "recorded_at": 1_700_000_102, "started_at": 100.01}
    answer = upload_df(client, me, lap.df.iloc[1:].reset_index(drop=True), driven=False, **meta)
    assert answer["duplicate_of"] == "same_lap" and answer["lap_id"] == first.id and answer["in_review"] is False
    with SessionLocal() as db:
        assert db.query(Lap).count() == 1


def test_the_same_bytes_are_reported_once(client):
    a, b = register(client, "First"), register(client, "Second")
    lap = _drive(TRACK, HYPERCAR, 1, 1)
    _upload(client, a, lap, 1)
    assert _found(_upload(client, b, lap, 1)) == ["telemetry_reused"]


# ---------------------------------------------------------------- the track

def test_a_lap_of_another_layout_is_reported():
    refs = _refs("Long GP")
    found = _codes(_drive(TRACK, HYPERCAR, 3, 1), refs)
    assert found["track_length_mismatch"]["length_m"] == pytest.approx(3670, abs=5)
    assert found["track_length_mismatch"]["usual_m"] == pytest.approx(7000, abs=5)
    assert found["track_path_mismatch"]["share_pct"] > 50


def test_the_right_length_at_the_wrong_place_is_reported():
    lap = _drive(TRACK, HYPERCAR, 3, 1)
    mirrored = lap.df.copy()
    mirrored["pos_x"] = -mirrored["pos_x"]
    assert set(_codes(lap, _refs(), df=mirrored)) == {"track_path_mismatch"}


def test_a_trimmed_file_is_reported_or_costs_the_time_it_hides(client):
    """The end is cut off and the time shortened with it: the file alone is consistent."""
    account = {d: register(client, f"Driver {d}") for d in (1, 2)}
    for d, n in itertools.product((1, 2), (1, 2)):
        assert _upload(client, account[d], _drive(TRACK, HYPERCAR, d, n), n).review_status is None
    lap = _drive(TRACK, HYPERCAR, 2, 9)
    body = lap.df.iloc[:len(lap.df) - lap.tail_samples]
    for seconds, code in ((1.5, "track_length_mismatch"), (0.45, "lap_time_mismatch")):
        cut = body[body["t"] <= body["t"].iloc[-1] - seconds]
        took = lap.lap_time - seconds - (0.15 if seconds < 1 else 0.0)           # 0.6 s gained by two halves of it
        held = _upload(client, account[2], lap, 30 + int(10 * seconds), df=cut, lap_time=took, tail_samples=0,
                       sector_times=[lap.sectors[0], lap.sectors[1], took - lap.sectors[0] - lap.sectors[1]])
        assert held.review_status == "held" and code in _found(held), held.validation["findings"]


def test_too_few_or_disagreeing_references_say_nothing():
    stranger = _drive("Long GP", HYPERCAR, 3, 1)
    assert _codes(stranger, _refs(drivers=(1,), laps=2)) == {}
    mixed = lc.References(sorted(_refs(drivers=(1,), laps=2).track + _refs("Endurance", drivers=(2,), laps=2).track,
                                 key=lambda k: -k.lap_id))
    assert _codes(stranger, mixed) == {}
    waiting = lc.References([lc.Known(k.lap_id, k.driver_id, k.trace, reference=False) for k in _refs().track])
    assert _codes(stranger, waiting) == {}, "held, invalid and undecided laps are no references"


def test_one_drivers_many_laps_do_not_decide_what_is_normal():
    """One account floods a track with 40 laps of another layout: the 5 newest of them count, against 10."""
    flood = [_known(1000 + n, 9, _drive("Long GP", HYPERCAR, 9, 1)) for n in range(40)]
    honest = _refs(drivers=(1, 2), laps=5).track
    refs = lc.References(sorted(flood + honest, key=lambda k: -k.lap_id))
    assert "track_length_mismatch" not in _codes(_drive(TRACK, HYPERCAR, 3, 1), refs)


@pytest.mark.parametrize("cleared,by,reported", [(False, 3, True), (True, 3, False), (False, 2, False)])
def test_after_a_track_update_one_confirmed_lap_is_enough(cleared, by, reported):
    """LMU changes a layout: every old lap agrees on the old length. The first new lap waits for the admin; once it
    is cleared (or another driver's new lap counts) the next ones are accepted. A driver's own unchecked laps are no proof."""
    old = _refs("Long GP").track
    new = [_known(900, by, _drive(TRACK, HYPERCAR, by, 1), cleared=cleared)]
    found = _codes(_drive(TRACK, HYPERCAR, 3, 5), lc.References(new + old))
    assert ("track_length_mismatch" in found) is reported and ("track_path_mismatch" in found) is reported


def test_the_first_lap_after_a_track_update_through_the_admin(client):
    me = register(client, "Updated")
    for n in (1, 2, 3):
        _upload(client, me, _drive("Long GP", HYPERCAR, 1, n), n)
    new = {"track": "Long GP"}
    first = _upload(client, me, _drive(TRACK, HYPERCAR, 1, 4), 4, **new)
    second = _upload(client, me, _drive(TRACK, HYPERCAR, 1, 5), 5, **new)
    assert (first.review_status, second.review_status) == ("held", "held")
    assert client.post(f"/admin/laps/{first.id}/review", json={"decision": "clear"}, headers=ADMIN).status_code == 200
    for n in range(6, 16):                       # more than one driver's share of the references
        # (short_distance is the older rule of track_limits.py about the driven metres; it is not about these)
        found = _found(_upload(client, me, _drive(TRACK, HYPERCAR, 1, n), n, **new))
        assert set(found) <= {"short_distance"}, found


# ---------------------------------------------------------------- the sectors

def test_wrong_sector_times_are_reported():
    lap, refs = _drive(TRACK, HYPERCAR, 3, 1), _refs()
    s1, s2, s3 = lap.sectors
    shifted = _codes(lap, refs, sectors=[s1 - 1.5, s2 + 1.5, s3])
    assert shifted["sector_times_mismatch"]["sector"] == 1
    assert shifted["sector_times_mismatch"]["difference_s"] == pytest.approx(1.5, abs=0.05)
    assert _codes(lap, refs, sectors=[s1, s2 - 1.5, s3 + 1.5])["sector_times_mismatch"]["sector"] == 2
    assert _codes(lap, refs, sectors=[s1 - 0.6, s2 + 0.6, s3]) == {}, "below twice the limit of the lap time"
    assert _codes(lap, refs, sectors=[s1, 0.0, 0.0]) == {}, "LMU gave no sector times"
    assert _codes(lap, _refs(drivers=(1,), laps=2), sectors=[s1 - 5, s2 + 5, s3]) == {}, "boundaries not learned yet"


def test_sector_boundaries_that_moved_are_accepted_from_a_witness():
    lap = _drive(TRACK, HYPERCAR, 3, 1)
    s1, s2, s3 = lap.sectors
    moved = [s1 - 3.0, s2 + 3.0, s3]
    own = _trace(lap, sectors=moved).stored
    assert "sector_times_mismatch" in _codes(lap, _refs(), sectors=moved)
    witness = _known(900, 2, _drive(TRACK, HYPERCAR, 2, 1), s1_m=own["s1_m"] + 10, s2_m=own["s2_m"])
    assert _codes(lap, lc.References([witness, *_refs().track]), sectors=moved) == {}


# ---------------------------------------------------------------- the car

def test_the_telemetry_of_another_car_is_reported():
    """A Hypercar lap sent as a GT3: gears, engine, tank and hybrid system give it away."""
    found = _codes(_drive(TRACK, HYPERCAR, 3, 1), lc.References([], _refs(car=GT3).car))
    signals = {s["signal"]: (s["value"], s["known"]) for s in found["car_signals_mismatch"]["signals"]}
    assert signals["hybrid"] == (1, 0) and signals["tank"] == (90.0, 104.0) and signals["rpm"][0] > 1.05 * signals["rpm"][1]


def test_a_higher_gear_counts_only_against_laps_that_were_as_fast():
    lap = _drive(TRACK, HYPERCAR, 3, 1)
    six = _refs(gear=6)
    assert _codes(lap, lc.References([], six.car))["car_signals_mismatch"]["signals"] == [{"signal": "gear", "value": 7, "known": 6}]
    slower = _refs(gear=6, vmax=70.0)                 # only short tracks so far: nobody needed the 7th gear
    assert _codes(lap, lc.References([], slower.car)) == {}


@pytest.mark.parametrize("change", [{"rpm": 7000}, {"tank": 75.0}, {"hybrid": False}])
def test_the_car_needs_enough_laps_of_two_drivers(change):
    lap = _drive(TRACK, HYPERCAR, 3, 1)
    assert "car_signals_mismatch" in _codes(lap, lc.References([], _refs(**change).car))
    assert _codes(lap, lc.References([], _refs(drivers=(1,), laps=8, **change).car)) == {}
    assert _codes(lap, lc.References([], _refs(laps=2, **change).car)) == {}


def test_a_car_changed_by_an_update_is_accepted_from_a_witness():
    lap = _drive(TRACK, HYPERCAR, 3, 1)
    old = _refs(rpm=7000, tank=75.0).car
    assert len(_codes(lap, lc.References([], old))["car_signals_mismatch"]["signals"]) == 2
    for witness in (_known(900, 2, _drive(TRACK, HYPERCAR, 2, 1)), _known(900, 3, _drive(TRACK, HYPERCAR, 3, 2), cleared=True)):
        assert _codes(lap, lc.References([], [witness, *old])) == {}
    own = [_known(900 + n, 3, _drive(TRACK, HYPERCAR, 3, n)) for n in range(2)]
    assert "car_signals_mismatch" in _codes(lap, lc.References([], own + old)), "his own unchecked laps move nothing"


def test_saving_fuel_and_a_missing_context_are_no_offence():
    refs = lc.References([], _refs().car)
    lap = _drive(TRACK, HYPERCAR, 3, 1)
    short_shift = lap.df.copy()
    short_shift["rpm"] *= 0.8
    short_shift["gear"] = np.minimum(short_shift["gear"], 5)
    assert _codes(lap, refs, df=short_shift, tank=None) == {}
    without = lap.df.drop(columns=["electric_motor_torque"])
    assert _codes(lap, refs, df=without) == {}


def test_the_car_through_the_real_endpoint(client):
    a, b, c = (register(client, name) for name in ("Ana", "Bo", "Cy"))
    for n in (1, 2, 3):
        _upload(client, a, _drive(TRACK, GT3, 1, n), n)
        _upload(client, b, _drive(TRACK, GT3, 2, n), n)
    forged = _drive(TRACK, HYPERCAR, 3, 1)
    lap = _upload(client, c, forged, 1, car_model=GT3.key, car_name="296 LMGT3 #1", car_class="GT3")
    assert lap.is_valid and lap.review_status == "held" and _found(lap) == ["car_signals_mismatch"]
    assert _found(_upload(client, c, _drive(TRACK, GT3, 3, 2), 2)) == []


# ---------------------------------------------------------------- references cannot be poisoned, cost, re-judging

def test_a_forged_lap_never_becomes_a_reference(client):
    a, b = register(client, "Honest"), register(client, "Forger")
    for n in (1, 2, 3):
        _upload(client, a, _drive(TRACK, HYPERCAR, 1, n), n)
    for n in range(1, 9):                       # held every time, so the 8th is judged like the first
        assert "track_length_mismatch" in _found(_upload(client, b, _drive("Long GP", HYPERCAR, 2, n), n, track=TRACK))
    assert _found(_upload(client, a, _drive(TRACK, HYPERCAR, 1, 4), 4)) == []


def test_the_number_of_queries_is_fixed_and_the_rows_are_bounded(client, monkeypatch):
    from sqlalchemy import event
    from server.core.database import engine

    me = register(client, "Many")
    for n in range(1, 9):
        _upload(client, me, _drive(TRACK, HYPERCAR, 1, n), n)
    for n in (1, 2):
        _upload(client, me, _drive("Long GP", HYPERCAR, 1, n), n)
    monkeypatch.setattr(lc, "RECENT_LAPS", 4)
    monkeypatch.setattr(lc, "CAR_LAPS", 4)
    monkeypatch.setattr(lc, "FASTEST_LAPS", 2)
    seen = []
    listener = lambda conn, cur, statement, *a: seen.append(statement)       # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        with SessionLocal() as db:
            refs = lc.load(db, TRACK, HYPERCAR.key)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len([s for s in seen if s.startswith("SELECT")]) == 5
    assert 4 <= len(refs.track) <= 6 and len(refs.car) == 4
    assert ["print" in k.trace for k in refs.car] == [False, False, True, True] and all(k.tank == 90.0 for k in refs.car)


def test_judging_a_stored_lap_again_compares_it_with_older_laps_only(client, capsys):
    """scripts/ops/revalidate_laps.py: the original stays the original, the copy stays the copy."""
    from scripts.ops import revalidate_laps

    a, b = register(client, "Original"), register(client, "Copier")
    lap = _drive(TRACK, HYPERCAR, 1, 1)
    first = _upload(client, a, lap, 1)
    copy = _upload(client, b, lap, 2, df=_forge(lap.df, "noise", np.random.default_rng(1)))
    assert revalidate_laps.main(["--apply"]) == 0
    capsys.readouterr()
    assert _found(lap_row(first.id)) == [] and lap_row(first.id).review_status is None
    assert _found(lap_row(copy.id)) == ["telemetry_near_copy"] and lap_row(copy.id).review_status == "held"


def test_a_crash_of_the_comparison_is_a_review_not_a_500(client, monkeypatch):
    def broken(*_a, **_kw):
        raise RuntimeError("no")

    me = register(client, "Crash")
    monkeypatch.setattr(lc, "load", broken)
    assert _found(_upload(client, me, _drive(TRACK, HYPERCAR, 1, 1), 1)) == ["check_failed"]


@pytest.mark.parametrize("stored", [None, {}, {"v": 99, "print": "AAAA", "mark0": 1}, {"v": 1}, {"v": 1, "mark0": 1, "print": "***"},
                                    {"v": 1, "mark0": "1", "print": "AAAA"}, {"v": 1, "mark0": 1, "print": "AAAA"}])
def test_an_unreadable_fingerprint_is_no_fingerprint(stored):
    assert lap_trace.unpack(stored) is None
