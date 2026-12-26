"""V1.0.9: the arithmetic behind the lap clock and the references with hand-computed numbers, at and just beside
every limit (the outcome tests are in test_v109_lap_time.py and test_v109_compare.py)."""
from __future__ import annotations

import numpy as np
import pytest

from server.laps import lap_compare as lc
from server.laps import lap_decision as ld
from server.laps.lap_trace import LapClock, lap_clock


def _lap(t, d, v=None):
    cols = {"t": np.array(t, dtype=float), "lap_dist": np.array(d, dtype=float)}
    return cols if v is None else {**cols, "speed": np.broadcast_to(np.array(v, dtype=float), len(t)).copy()}


def _values(clock):
    return tuple(round(x, 6) for x in (clock.measured, clock.shortest, clock.longest, clock.lead)) + (clock.end,)


def test_the_clock_with_a_flying_start_and_a_tail():
    # 10 s of samples, 20 m at 40 m/s before the first one, two samples after the line 0.25 s and 0.5 s later
    cols = _lap([2, 3, 11, 12, 12.25, 12.5], [20, 60, 380, 420, 420, 420], 40)
    assert _values(lap_clock(cols, 2)) == (10.5, 10.5, 10.75, 0.5, 4)
    assert _values(lap_clock(cols, 0)) == (11.0, 11.0, 11.0, 0.5, 6)
    assert _values(lap_clock(cols, 3))[4] == 3 and lap_clock(cols, 4) is None


def test_only_what_a_tail_has_beyond_0_6_seconds_is_added():
    t = [0, 5, 10, 10.5, 11.0, 11.6]
    assert _values(lap_clock(_lap(t, [0, 200, 400, 400, 400, 400], 40), 3)) == (11.0, 11.0, 11.5, 0.0, 3)
    # samples behind a reset of the distance are the next lap; one at exactly half the lap is not "still this lap"
    assert _values(lap_clock(_lap(t, [0, 200, 400, 400, 200, 5], 40), 3)) == (10.0, 10.0, 10.5, 0.0, 3)
    assert _values(lap_clock(_lap(t, [0, 200, 400, 400, 201, 5], 40), 3)) == (10.4, 10.4, 10.9, 0.0, 3)
    gap = _lap([0, 5, 10, 13], [0, 200, 400, 5], 40)                 # 3 s without a sample at the line: 1 s is allowed for
    assert _values(lap_clock(gap, 1)) == (10.0, 10.0, 11.0, 0.0, 3)


@pytest.mark.parametrize("speed,lead", [(5.0, 4.0), (4.9, 0.0)])
def test_the_metres_before_the_first_sample_need_a_moving_car(speed, lead):
    assert lap_clock(_lap([0, 10, 20], [20, 60, 100], speed)).lead == pytest.approx(lead)


def test_the_speed_at_the_start_is_the_median_of_the_first_0_3_seconds():
    t = [0, 0.1, 0.2, 0.3, 0.4, 10]
    assert lap_clock(_lap(t, [100, 1, 2, 3, 4, 5], [40, np.nan, 50, 60, 5, 5])).lead == pytest.approx(2.0)
    assert lap_clock(_lap(t, [0, 1, 2, 3, 4, 5], 50)).lead == 0.0 and lap_clock(_lap(t, [-5, 1, 2, 3, 4, 5], 50)).lead == 0.0
    assert lap_clock(_lap(t, [np.nan, 1, 2, 3, 4, 5], 50)).lead == 0.0
    short = {**_lap(t, [100, 1, 2, 3, 4, 5]), "speed": np.full(3, 50.0)}
    assert lap_clock(short).lead == 0.0, "a speed column of another length is not used"


def test_a_car_standing_at_the_start_leaves_the_beginning_open():
    t = [0, 1, 2, 3, 13]
    assert _values(lap_clock(_lap(t, [0, 0, 0, 1, 400], [0, 0, 1.0, 5, 40]))) == (13.0, 11.0, 13.0, 0.0, 5)
    assert _values(lap_clock(_lap(t, [0, 0, 0, 0, 0], 0))) == (13.0, 13.0, 13.0, 0.0, 5)
    assert lap_clock(_lap(t, [0, 1, 2, 3, 400], [1.0, 1.0, 1.0, 5, 40])).shortest == 13.0     # rolling, not standing


def test_odd_first_samples():
    late = lap_clock(_lap([4, 5, 6, 16], [0, 0, 1, 400], [0, 0, 9, 40]))                      # the clock does not start at 0
    assert _values(late) == (12.0, 10.0, 12.0, 0.0, 4)
    unknown = lap_clock(_lap([0, 1, 2, 12], [0, 0, 1, 400], [np.nan, 0, 9, 40]))              # no speed in the first 0.3 s
    assert unknown.shortest == 10.0
    assert lap_clock(_lap([0, 1, 2], [0.5, 40, 80], 40)).lead == pytest.approx(0.0125)
    assert lap_clock(_lap([0, 1, 2], [np.inf, 40, 80], 40)).lead == 0.0
    assert lap_clock(_lap([np.nan, 1, 2], [0, 40, 80], 40)) is None
    assert lap_clock(_lap([0, 0.25, 0.5], [0, 10, 20], 40)).measured == 0.5
    no_distance = _lap([0, 1, 2, 2.5, 3], [np.nan, np.nan, np.nan, 0.4, 0.4], 40)
    assert lap_clock(no_distance, 2).measured == pytest.approx(2.4)


def test_three_samples_are_the_least():
    assert lap_clock(_lap([0, 1, 2], [0, 1, 2], 40)).measured == 2.0
    assert lap_clock(_lap([0, 1], [0, 1], 40)) is None
    assert lap_clock({"t": np.arange(4.0), "lap_dist": np.arange(3.0)}) is None
    assert lap_clock(_lap([0, 1, np.nan], [0, 1, 2], 40)) is None and lap_clock(_lap([5, 5, 5], [0, 1, 2], 40)) is None


def test_the_difference_is_zero_inside_the_open_range():
    clock = LapClock(90.0, 88.0, 91.0, 10)
    assert [clock.difference(x) for x in (87.5, 88.0, 89.0, 91.0, 91.5)] == [0.5, 0.0, 0.0, 0.0, -0.5]


def test_missing_seconds_move_the_whole_range():
    clock = LapClock(90.0, 89.0, 90.2, 10, 0.1)
    assert ld.time_difference(clock, 90.0) == 0.0 and ld.time_difference(clock, 88.0) == 1.0
    assert ld.time_difference(clock, 88.0, 0.5) == pytest.approx(1.5)
    assert ld.time_difference(clock, 90.4, 0.5) == 0.0 and ld.time_difference(clock, 91.5, 0.5) == pytest.approx(-1.0)
    assert ld.time_difference(LapClock(90.0, 90.0, 91.0, 10), 91.0, 0.25) == 0.0, "the open end stays open"
    assert ld.time_difference(clock, 0.5) == 88.5


def test_the_finding_names_time_measurement_difference_and_limit():
    clock = LapClock(90.12345, 90.12345, 90.12345, 10)
    [finding] = ld._lap_time(clock, 88.00049, 0.5, 0.25)
    assert finding.detail == {"lap_time": 88.0, "telemetry_s": 90.373, "difference_s": 2.373, "limit_s": 0.7}
    [finding] = ld._lap_time(clock, 88.45678, 0.5, 0.25)
    assert finding.detail == {"lap_time": 88.457, "telemetry_s": 90.373, "difference_s": 1.917, "limit_s": 0.5}
    exact = LapClock(90.5, 90.5, 90.5, 10)
    assert ld._lap_time(exact, 90.0625, 0.4375, 0.0) == [] and ld._lap_time(exact, 90.0625, 0.4374, 0.0) != []
    [finding] = ld._lap_time(exact, 90.0625, 0.4374, 0.0)
    assert finding.detail["limit_s"] == 0.437 and ld.time_difference(exact, 0.0) is None
    assert ld._lap_time(None, 90.0, 0.5, 0.0) == [] and ld._lap_time(exact, 80.0, 0.0, 0.0) == []


@pytest.mark.parametrize("time,coarse", [(207.0, True), (206.9998, True), (207.0004, True), (207.001, False), (206.999, False), (207.5, False)])
def test_what_counts_as_whole_seconds(time, coarse):
    assert ld.is_coarse(time) is coarse


# ---------------------------------------------------------------- the references

def _known(values, driver=1, start=100, cleared=False):
    return [lc.Known(start - n, driver, {"v": 1, "end_m": v}, True, cleared) for n, v in enumerate(values)]


def _usual(known, value=None, driver_id=9, **kw):
    return lc.usual(known, lambda k: k.trace["end_m"], 50.0, value, driver_id, **kw)


def test_the_usual_value_needs_enough_laps_and_drivers():
    assert _usual(_known([1000, 1000, 1000])) == 1000.0 and _usual(_known([1000, 1000])) is None
    assert _usual(_known([1000] * 3), min_laps=4) is None and _usual(_known([1000] * 4), min_laps=4) == 1000.0
    assert _usual(_known([1000] * 4), min_drivers=2) is None
    assert _usual(_known([1000] * 2) + _known([1000] * 2, driver=2), min_drivers=2) == 1000.0


def test_three_quarters_must_agree_within_the_tolerance():
    assert _usual(_known([1000, 1000, 1000, 2000])) == 1000.0                            # exactly 75 %
    assert _usual(_known([1000, 1000, 2000])) is None                                     # 67 %
    assert _usual(_known([1000, 1000, 1000, 1050, 950])) == 1000.0
    assert _usual(_known([1000, 1000, 1000, 1051, 949])) is None                          # 60 %


def test_only_the_newest_five_laps_of_a_driver_count():
    flood = _known([2000] * 40, driver=1, start=100)
    others = _known([1000] * 5, driver=2, start=50) + _known([1000] * 5, driver=3, start=40) + _known([1000] * 5, driver=4, start=30)
    assert _usual(flood + others) == 1000.0                                               # 15 against 5
    assert _usual(_known([1000] * 5 + [2000] * 10)) == 1000.0, "his older laps do not count"
    assert _usual(_known([1000] * 4 + [2000] * 1 + [1000] * 10)) == 1000.0 and len(lc._basis(_known([1] * 6))) == 5


def test_a_witness_is_another_driver_or_a_cleared_lap():
    old = _known([1000] * 5, driver=1) + _known([1000] * 5, driver=2)
    assert _usual(old, value=1050.0) == 1000.0 and _usual(old, value=1200.0) == 1000.0
    for new, driver_id, accepted in ((_known([1250], driver=3, start=200), 9, True), (_known([1251], driver=3, start=200), 9, False),
                                     (_known([1250], driver=9, start=200), 9, False), (_known([1250], driver=9, start=200, cleared=True), 9, True)):
        assert _usual(new + old, value=1200.0, driver_id=driver_id) == (1200.0 if accepted else 1000.0)


@pytest.mark.parametrize("ends,speed,seconds", [(950.0, 50.0, 1.0), (949.9, 50.0, 0.0), (999.5, 50.0, 0.01), (1000.0, 50.0, 0.0), (1010.0, 50.0, 0.0),
                                                (975.0, 5.0, 5.0), (975.0, 4.9, 0.0), (975.0, None, 0.0), (None, 50.0, 0.0)])
def test_metres_missing_at_the_end_in_seconds(ends, speed, seconds):
    refs = lc.References(_known([1000] * 3))
    assert lc.missing_seconds({"end_m": ends, "end_mps": speed}, refs, 9) == pytest.approx(seconds)
    assert lc.missing_seconds({"end_m": ends, "end_mps": speed}, lc.References(), 9) == 0.0


def test_the_length_limit_is_50_metres():
    refs = lc.References(_known([1000] * 3))
    assert lc._length({"end_m": 950.0}, refs, 9) == [] and lc._length({"end_m": 1050.0}, refs, 9) == []
    assert lc._length({"end_m": 949.0}, refs, 9) == [("track_length_mismatch", {"length_m": 949, "usual_m": 1000})]


def _car(rpm=8000, gear=7, vmax=90.0, hybrid=True):
    return {"rpm": rpm, "gear": gear, "vmax": vmax, "hybrid": hybrid}


def _car_signals(own, tank=100.0, others=None, **known):
    laps = others or [lc.Known(10 * d + n, d, {"v": 1, "car": _car(**known)}, tank=100.0) for d in (1, 2) for n in range(3)]
    found = lc._car({"car": own}, lc.References([], laps), 9, tank)
    return [s["signal"] for s in found[0][1]["signals"]] if found else []


def test_the_limits_of_the_car_signals():
    assert _car_signals(_car()) == []
    assert _car_signals(_car(rpm=8400)) == [] and _car_signals(_car(rpm=8401)) == ["rpm"]
    assert _car_signals(_car(rpm=6000)) == [] and _car_signals(_car(rpm=5999)) == ["rpm"]
    assert _car_signals(_car(gear=8)) == ["gear"] and _car_signals(_car(gear=6)) == []
    assert _car_signals(_car(gear=8, vmax=91.0)) == ["gear"] and _car_signals(_car(gear=8, vmax=91.1)) == []
    assert _car_signals(_car(), tank=103.0) == [] and _car_signals(_car(), tank=104.0) == ["tank"] and _car_signals(_car(), tank=None) == []
    assert _car_signals(_car(hybrid=False)) == ["hybrid"] and _car_signals(_car(hybrid=None)) == []
    wide = [lc.Known(n, 1 + n % 2, {"v": 1, "car": _car(rpm=8000 if n % 2 else 5000)}, tank=100.0) for n in range(6)]
    assert _car_signals(_car(rpm=9000), others=wide) == [], "known laps far apart say nothing about the engine"


def _print(n=20, **changed):
    points = np.zeros(n, dtype=lc.lap_trace._PRINT)
    points["v"] = 3000 + 200 * (np.arange(n) % 10)
    points["z"] = 10000 * np.arange(n)
    for name, (rows, value) in changed.items():
        points[name][:rows] += value
    return 1, points


def test_a_mark_is_the_same_only_when_line_speed_and_steering_agree():
    own = _print()
    assert lc.similarity(own, own) == 1.0
    assert lc.similarity(own, _print(x=(10, 6))) == 1.0 and lc.similarity(own, _print(x=(10, 7))) == 0.5
    assert lc.similarity(own, _print(v=(5, 8))) == 1.0 and lc.similarity(own, _print(v=(5, 9))) == 0.75
    assert lc.similarity(own, _print(steer=(4, 40))) == 1.0 and lc.similarity(own, _print(steer=(4, 41))) == 0.8
    assert lc.similarity(own, _print(z=(20, 500))) == 1.0, "along the track is where the marks lie, not the line"
    assert lc.similarity(own, _print(15)) == 0.0 and lc.similarity(_print(18), _print(15)) == 1.0         # 75 % and 83 % overlap
    assert lc.similarity(_print(14), _print(14)) == 0.0


def test_the_copy_limit_and_which_lap_is_named():
    laps = [(lc.Known(5, 1, {}), _print(x=(7, 50))), (lc.Known(4, 2, {}), _print()), (lc.Known(3, 9, {}), _print())]
    assert lc._copy(_print(), laps, 9) == [("telemetry_near_copy", {"share_pct": 100, "lap_id": 3, "own": True})]
    assert lc._copy(_print(), laps[:1], 9) == [("telemetry_near_copy", {"share_pct": 65, "lap_id": 5, "own": False})]
    assert lc._copy(_print(), [(lc.Known(5, 1, {}), _print(x=(13, 50)))], 9) == [] and lc._copy(_print(), [], 9) == []


def _places(n=20, away=0, start=0):
    points = _print(n)[1].copy()
    points["x"][start:start + away] += 4100
    return 1, points


def test_the_limits_of_the_path():
    def found(own, laps, driver_id=9):
        return lc._path(own, laps, driver_id)

    here = [(lc.Known(50 - n, 1, {}), _places()) for n in range(4)]
    assert found(_places(away=1), here) == [] and found(_places(away=2), here) == [("track_path_mismatch", {"share_pct": 10})]
    assert found(_places(away=2), here[:2]) == []
    near = _places()
    near[1]["x"] += 4000
    assert found(near, here) == [], "40 m is still the same road"
    witness = (lc.Known(99, 2, {}), _places(away=20))
    assert found(_places(away=20), [witness, *here]) == []
    own_unchecked = (lc.Known(99, 9, {}), _places(away=20))
    assert found(_places(away=20), [own_unchecked, *here]) == [("track_path_mismatch", {"share_pct": 100})]
    apart = [(lc.Known(50 - n, 1, {}), _places(away=5, start=5 * n)) for n in range(4)]
    assert found(_places(away=20), apart) == [], "the known laps are all somewhere else: nothing to compare with"
