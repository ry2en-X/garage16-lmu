"""V1.0.5 WP-G: the training history of one track + car model (server/analysis/training_history.py)."""

from __future__ import annotations

import types
from datetime import datetime, timezone

import pytest

from server.analysis import training_history as th

T0 = 1_700_000_000


def lap(i, time, *, start, valid=True, sectors=None, temp=None, car="Oreca 07", stype=1, track="Imola"):
    return {"id": i, "lap_number": i, "lap_time": time, "is_valid": valid, "recorded_at": start + int(time) * (i % 100),
            "session_type": stype, "track_name": track, "car_model": car,
            "sector_times": sectors if sectors is not None else [time * 0.3, time * 0.4, time * 0.3], "track_temp": temp}


def session(first_id, times, start, **kw):
    return [lap(first_id + n, t, start=start, **kw) for n, t in enumerate(times)]


def test_robust_spread_removes_the_trend_from_five_laps_on():
    falling = [100.0, 99.8, 99.6, 99.4, 99.2, 99.0]          # steadily faster: no inconsistency
    spread = th.robust_spread(falling)
    assert spread["detrended"] is True and spread["spread"] == 0.0
    noisy = [100.0, 100.4, 99.7, 100.2, 99.9, 100.1]
    assert th.robust_spread(noisy)["spread"] > 0.2


def test_fewer_than_three_pace_laps_have_no_consistency():
    assert th.robust_spread([90.0, 90.5]) is None
    assert th.robust_spread([90.0]) is None
    three = th.robust_spread([90.0, 90.2, 90.4])
    assert three["detrended"] is False and three["laps"] == 3


def test_a_session_has_best_median_consistency_temperature_and_sectors():
    rows = session(1, [92.0, 91.0, 91.5, 130.0, 91.2, 91.1], T0, temp=30.0)
    rows[0]["track_temp"] = 28.0
    rows[2]["sector_times"] = [None, 36.0, 27.0]               # a sector that was not recorded
    out = th.build_history(rows, "Oreca 07")
    assert len(out["sessions"]) == 1
    s = out["sessions"][0]
    assert s["laps"] == 6 and s["valid_laps"] == 6
    assert s["best"] == 91.0 and s["best_lap_id"] == 2
    assert s["median"] == 91.2                                  # the 130 s lap (out lap, spin) is not pace
    assert s["consistency"]["laps"] == 5
    assert s["track_temp"] == 30.0
    assert s["sectors"][0] == pytest.approx(27.3) and s["sectors"][1] == pytest.approx(36.0)   # None left out
    assert s["improvement"] is None and s["personal_best"] is True


def test_sessions_are_oldest_first_and_improvement_is_against_the_previous_one():
    rows = (session(1, [93.0, 92.8, 92.9], T0) + session(10, [92.0, 91.6, 91.8], T0 + 86_400)
            + session(20, [92.5, 92.1], T0 + 2 * 86_400))
    out = th.build_history(rows, "Oreca 07")["sessions"]
    assert [s["best"] for s in out] == [92.8, 91.6, 92.1]
    assert out[0]["improvement"] is None
    assert out[1]["improvement"]["best"] == pytest.approx(-1.2)
    assert out[2]["improvement"]["best"] == pytest.approx(0.5)
    assert [s["personal_best"] for s in out] == [True, True, False]
    assert out[2]["consistency"] is None                       # two laps: no consistency
    assert th.build_history(rows, "Oreca 07")["summary"]["best"] == 91.6


def test_other_cars_and_invalid_laps_do_not_count():
    rows = session(1, [92.0, 91.0, 90.0], T0)
    rows[2]["is_valid"] = False
    rows += session(10, [80.0], T0 + 86_400, car="Porsche 963")
    out = th.build_history(rows, "Oreca 07")
    assert out["sessions"][0]["best"] == 91.0 and out["summary"]["sessions"] == 1


def test_a_session_without_a_valid_lap_has_no_figures_and_does_not_break_the_chain():
    rows = session(1, [92.0, 92.1], T0) + session(10, [95.0], T0 + 86_400, valid=False) + session(20, [91.0], T0 + 2 * 86_400)
    out = th.build_history(rows, "Oreca 07")["sessions"]
    assert out[1]["best"] is None and out[1]["improvement"] is None
    assert out[2]["improvement"]["best"] == pytest.approx(-1.0)   # against the last session that has a best


def _note(start, **kw):
    base = dict(id=1, track_name="Imola", car_model="Oreca 07", session_type=1, session_start=start,
                setup_name="Low wing", text="more rear", updated_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
    return types.SimpleNamespace(**{**base, **kw})


def test_a_note_stays_with_its_session_when_laps_are_added_later():
    rows = session(1, [92.0, 91.5], T0)
    start = th.build_history(rows, "Oreca 07")["sessions"][0]["started"]
    note = _note(start)
    assert th.build_history(rows, "Oreca 07", [note])["sessions"][0]["note"]["setup_name"] == "Low wing"
    more = rows + [lap(3, 91.4, start=T0)]
    more[-1]["recorded_at"] = rows[-1]["recorded_at"] + 90                     # a later lap joins the session
    sessions = th.build_history(more, "Oreca 07", [note])["sessions"]
    assert len(sessions) == 1 and sessions[0]["laps"] == 3 and sessions[0]["note"]["text"] == "more rear"


def test_a_note_belongs_to_one_session_only():
    rows = session(1, [92.0, 91.5], T0) + session(10, [91.0, 90.8], T0 + 86_400)
    first = th.build_history(rows, "Oreca 07")["sessions"][0]["started"]
    out = th.build_history(rows, "Oreca 07", [_note(first), _note(first, session_type=10, id=2, text="race")])["sessions"]
    assert out[0]["note"]["text"] == "more rear" and out[1]["note"] is None


def test_goal_progress_runs_from_the_start_to_the_target():
    g = th.goal_status(91.0, None, 92.0, 94.0, [28.0, 36.0, 28.0])
    assert g["gap"] == 1.0 and g["reached"] is False and g["progress_pct"] == pytest.approx(66.7)
    # no sector goal: the gap is shared in proportion to the best sectors, and says so
    assert all(s["estimated"] for s in g["sectors"]) and sum(s["gap"] for s in g["sectors"]) == pytest.approx(1.0, abs=0.003)
    assert g["sectors"][1]["gap"] == pytest.approx(0.391, abs=0.001)
    assert g["ideal"] == 92.0 and g["ideal_gap"] == 1.0


def test_goal_with_sector_targets_gives_exact_sector_gaps():
    g = th.goal_status(90.0, [27.0, 36.0, 27.0], 92.0, 94.0, [28.0, 36.5, 27.5])
    assert [s["gap"] for s in g["sectors"]] == [1.0, 0.5, 0.5] and not any(s["estimated"] for s in g["sectors"])


def test_goal_reached_and_goal_without_laps():
    assert th.goal_status(92.0, None, 91.5, 94.0, [None, None, None])["progress_pct"] == 100.0
    none = th.goal_status(92.0, None, None, None, [None, None, None])
    assert none["gap"] is None and none["progress_pct"] is None and none["sectors"] is None
    assert th.goal_status(92.0, None, 93.0, 93.0, [None, 1.0, 1.0])["sectors"] is None   # a sector missing: no split
