"""V1.0.5 (F3): the lap comparison when a recording begins late.

Live case, Imola 1866 vs 1864: header −0.321 s (official), delta chart "net −0.170 s", corner table
"total −0.168 s". Lap 1864's telemetry begins 28.9 m after the line and its first samples run far too
fast (16 m in 0.069 s ≙ 830 km/h), so the comparison seemed to lose 0.15 s on the start/finish
straight — shown as "corner 1 · 29 m · +0.106 s" at 269 km/h flat out, with an apex hint there.

Rebuilt here from the reference laps (tests/helpers/reference_lap.py) with the line on an
accelerating straight, lap B cut and time-compressed at its start like 1864. Checked:
  (a) delta chart, "where the time is" (delta_facts) and the corner table all add up to the official
      difference; what the telemetry measured differently is reported as delta_calibration
  (b) the late, implausible start is flagged and left out of the comparison
  (c) no "corner" without a speed minimum inside the lap (the start/finish straight)
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from server.analysis import telemetry_analysis as ta
from server.analysis.comparison import _compute_comparison
from server.analysis.corners import _find_corners, corner_analysis, delta_facts
from tests.helpers import reference_lap as R

KEYS = ["speed", "brake", "throttle", "long_g"]
LINE_AT = 1000.0          # the line lies after corner 1 of the reference track, on the way out of it


def _from_line(corners) -> R.ReferenceLap:
    """A reference lap whose line lies on an accelerating straight (like Imola's)."""
    dense = R.simulate(R.TRACK_M + LINE_AT + 200.0, corners)
    t0 = float(np.interp(LINE_AT, dense.d, dense.t))
    keep = dense.d >= LINE_AT
    return R.ReferenceLap(length=R.TRACK_M, corners=[], t=dense.t[keep] - t0, d=dense.d[keep] - LINE_AT,
                          v=dense.v[keep], brake=dense.brake[keep], throttle=dense.throttle[keep], accel=dense.accel[keep])


def _late_start(df, start_m=29.0, squeeze_to_m=45.0, factor=0.3):
    """Lap 1864's fault: the recording begins at start_m (clock 0 there), and its first metres up to
    squeeze_to_m pass in `factor` of their real time."""
    df = df[df["lap_dist"] >= start_m].reset_index(drop=True).copy()
    t = df["t"].to_numpy(float)
    true = t - t[0]
    end = float(np.interp(squeeze_to_m, df["pos_z"].to_numpy(float), true))
    df["t"] = np.where(true <= end, true * factor, true - (1.0 - factor) * end)
    return df


def _series(tmp_path, name, df):
    path = tmp_path / f"{name}.parquet"
    df.to_parquet(path, index=False)
    ta.clear_lap_cache()
    return ta.load_lap(path, KEYS)


@pytest.fixture(scope="module")
def laps():
    return _from_line(R.LAP_A), _from_line(R.LAP_B)


def _row(lap):
    return SimpleNamespace(lap_time=round(lap.lap_time, 3), sector_times=[], client_version="1.0.4")


def test_a_late_implausible_start_is_flagged_and_left_out(tmp_path, laps):
    A, B = laps
    sa = _series(tmp_path, "a", R.record(A))
    sb = _series(tmp_path, "b", _late_start(R.record(B)))
    report = ta.start_report(sb)
    assert report["late"] and report["implausible"], report
    assert report["start_offset_m"] >= 28.0 and 40.0 <= report["clean_from_m"] <= 50.0, report
    clean = ta.start_report(sa)
    assert not clean["late"] and not clean["implausible"] and clean["clean_from_m"] == clean["start_offset_m"]
    lo, _hi = ta.common_range(sa, sb)
    assert lo == pytest.approx(sb.start) and lo >= 40.0


def test_header_delta_chart_facts_and_corner_table_show_the_same_total(tmp_path, laps):
    A, B = laps
    sa = _series(tmp_path, "a", R.record(A))
    sb = _series(tmp_path, "b", _late_start(R.record(B)))
    row_a, row_b = _row(A), _row(B)
    official = row_a.lap_time - row_b.lap_time
    lo, hi = ta.common_range(sa, sb)
    result = _compute_comparison(sa, sb, row_a, row_b, ["speed"], lo, hi, 2.0, 8000)
    cal = result["delta_calibration"]
    assert cal["applied"] and cal["official_s"] == pytest.approx(official, abs=0.001)
    assert abs(cal["residual_s"]) < 0.1 and "_rate" not in cal
    delta = [v for v in result["delta"] if v is not None]
    assert delta[-1] == pytest.approx(official, abs=0.002), "delta chart"
    assert result["delta_facts"]["net"] == pytest.approx(official, abs=0.002), "where the time is"
    corners = result["corners"]
    assert sum(c["delta"] for c in corners) == pytest.approx(official, abs=0.001 * len(corners) + 0.001), "corner table"
    for c in corners:
        assert sum(p["delta"] for p in c["phases"]) == pytest.approx(c["delta"], abs=0.004)
    assert result["start"]["b"]["implausible"] and not result["start"]["a"]["implausible"]


def test_without_the_fault_the_calibration_is_tiny_and_changes_nothing_visible(tmp_path, laps):
    A, B = laps
    sa = _series(tmp_path, "a", R.record(A))
    sb = _series(tmp_path, "b", R.record(B))
    cal = ta.delta_calibration(sa, sb, A.lap_time, B.lap_time)
    assert abs(cal["residual_s"]) < 0.02, cal


def test_a_large_residual_is_reported_not_spread(tmp_path, laps):
    A, B = laps
    sa = _series(tmp_path, "a", R.record(A))
    sb = _series(tmp_path, "b", R.record(B))
    row_a, row_b = _row(A), SimpleNamespace(lap_time=round(B.lap_time + 3.0, 3), sector_times=[], client_version=None)
    lo, hi = ta.common_range(sa, sb)
    result = _compute_comparison(sa, sb, row_a, row_b, ["speed"], lo, hi, 2.0, 8000)
    cal = result["delta_calibration"]
    assert cal["applied"] is False and cal["residual_s"] == pytest.approx(-3.0, abs=0.05)
    delta = [v for v in result["delta"] if v is not None]
    assert delta[-1] == pytest.approx(cal["measured_s"], abs=0.002), "the measured delta, unchanged"


def test_no_corner_on_the_start_finish_straight(tmp_path, laps):
    A, B = laps
    sa = _series(tmp_path, "a", R.record(A))
    sb = _series(tmp_path, "b", R.record(B))
    corners = corner_analysis(sa, sb)
    assert corners, "the real corners are found"
    assert all(c["apex"] > 150.0 for c in corners), [c["apex"] for c in corners]
    assert all(c["a"]["brake"] is not None for c in corners), "every corner has a braking zone"
    assert corners[0]["start"] == pytest.approx(ta.common_range(sa, sb)[0], abs=0.1), "the straight belongs to corner 1"
    # the old detection counted the edge: a speed trace rising from the line has its minimum at index 0
    grid = np.arange(0.0, 1000.0, 2.0)
    rising = np.minimum(200.0 + 0.2 * grid, 290.0)
    falling_then_rising = np.concatenate([np.linspace(290, 120, 150), np.linspace(120, 290, 350)])
    assert _find_corners(grid, rising, 2.0) == []
    assert len(_find_corners(grid, falling_then_rising, 2.0)) == 1


def test_delta_facts_take_the_calibration(tmp_path, laps):
    A, B = laps
    sa = _series(tmp_path, "a", R.record(A))
    sb = _series(tmp_path, "b", R.record(B))
    plain = delta_facts(sa, sb)
    lo, hi = ta.common_range(sa, sb)
    shifted = delta_facts(sa, sb, rate=0.1 / (hi - lo))
    assert shifted["net"] == pytest.approx(plain["net"] + 0.1, abs=0.001)
