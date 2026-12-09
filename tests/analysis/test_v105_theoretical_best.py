"""V1.0.5 (F2): the stretch-by-stretch theoretical best no longer drifts faster with every lap driven.

Up to V1.0.4 it was the minimum of every 50 m stretch over ALL valid laps. Each stretch time carries
measurement noise, and the minimum of N noisy values lies below the truth by more the more laps
there are: live, 198 laps at Paul Ricard gave a "gain" of 8.55 s (the sector-based ideal: 0.13 s).

Checked here:
  * laps driven IDENTICALLY, only measurement noise at every mark: the gain stays small and does not
    grow from 5 to 200 laps (the old minimum grows far beyond a second with the same data)
  * a real gain — one lap clearly faster in one corner — is still found
  * a lap whose recording starts a few metres after the line is counted from the line
  * 10–25 mini-sectors, at the corners' braking points
  * real laps (Paul Ricard / Porsche 963): the figure lands near the sector-based ideal, the old
    method on the same data claims more than a second and a half
  * the views get lap NUMBERS, not database ids
"""
from __future__ import annotations

import numpy as np
import pytest

from server.analysis import lap_insights as li

STEP = 50.0
TRACK_M = 5000.0
V_MAX = 80.0             # m/s
DECEL, ACCEL = 25.0, 8.0  # m/s²
CORNERS = [(600.0, 25.0), (1300.0, 40.0), (1900.0, 30.0), (2600.0, 55.0), (3300.0, 28.0), (3900.0, 45.0), (4500.0, 35.0)]


def _true_time():
    """Time since the line at every metre of a lap driven to an envelope of braking / accelerating
    into and out of the corners."""
    d = np.arange(0.0, TRACK_M + 1.0, 1.0)
    v = np.full(d.shape, V_MAX)
    for apex, vmin in CORNERS:
        before = np.sqrt(vmin ** 2 + 2 * DECEL * np.clip(apex - d, 0, None))
        after = np.sqrt(vmin ** 2 + 2 * ACCEL * np.clip(d - apex, 0, None))
        v = np.minimum(v, np.where(d <= apex, before, after))
    t = np.concatenate(([0.0], np.cumsum(1.0 / ((v[1:] + v[:-1]) / 2.0))))
    return d, t


def _stored_corners():
    return [[apex, apex - (V_MAX ** 2 - vmin ** 2) / (2 * DECEL), round(vmin * 3.6, 1)] for apex, vmin in CORNERS]


def _lap(lap_id, d, t, *, rng, jitter_s=0.010, start_m=None, lap_number=None):
    """A stored lap as the endpoint hands it over: the profile has the time since the lap's FIRST
    sample (start_m after the line) at every 50 m, each mark with measurement noise; the official
    lap time is exact."""
    start = float(rng.uniform(0.0, 12.0)) if start_m is None else float(start_m)
    t0 = float(np.interp(start, d, t))
    marks = np.arange(STEP, TRACK_M, STEP)
    cum = np.interp(marks, d, t) - t0 + rng.normal(0.0, jitter_s, len(marks))
    lap_time = float(t[-1])
    return {"id": lap_id, "lap_time": round(lap_time, 3), "lap_number": lap_number or lap_id,
            "recorded_at": 1_700_000_000 + lap_id, "sector_times": None, "corners": _stored_corners(),
            "profile": {"step": STEP, "start": round(start, 1), "end": TRACK_M, "cum": [round(float(c), 3) for c in cum]}}


def _old_minimum_gain(laps):
    """What V1.0.4 computed: the fastest time of every 50 m stretch over all laps, summed."""
    segments = []
    for lap in laps:
        cum = [0.0] + lap["profile"]["cum"] + [lap["lap_time"]]
        segments.append(np.diff(cum))
    best = min(lap["lap_time"] for lap in laps)
    return best - float(np.min(np.array(segments), axis=0).sum())


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_measurement_noise_does_not_make_the_figure_grow_with_the_number_of_laps(seed):
    d, t = _true_time()
    rng = np.random.default_rng(seed)
    few = [_lap(i + 1, d, t, rng=rng) for i in range(5)]
    many = [_lap(i + 1, d, t, rng=rng) for i in range(200)]
    gain_few = li.theoretical_best(few)["gain"]
    gain_many = li.theoretical_best(many)["gain"]
    assert 0.0 <= gain_few <= 0.3 and 0.0 <= gain_many <= 0.3, (gain_few, gain_many)
    assert gain_many <= gain_few + 0.12, "does not grow with the number of laps"
    # the data really is noisy enough to show the old fault
    assert _old_minimum_gain(many) > 1.0 and _old_minimum_gain(many) > _old_minimum_gain(few) + 0.5


def test_only_the_fastest_laps_are_used():
    d, t = _true_time()
    rng = np.random.default_rng(7)
    laps = [_lap(i + 1, d, t * (1.0 + 0.001 * i), rng=rng) for i in range(30)]
    r = li.theoretical_best(laps)
    assert r["laps_used"] == 30, "laps with a profile"
    assert r["fastest_laps"] == 10, "at most ten, all within 1.5 % of the best"
    assert set(map(int, r["from_laps"])) <= set(range(1, 11))
    slow = [_lap(i + 1, d, t * (1.0 + 0.004 * i), rng=rng) for i in range(8)]
    assert li.theoretical_best(slow)["fastest_laps"] == 4, "1.5 % of the best: laps 1-4 (0 / 0.4 / 0.8 / 1.2 % slower)"


def test_a_real_gain_in_one_corner_is_still_found():
    d, t = _true_time()
    rng = np.random.default_rng(11)
    laps = [_lap(i + 1, d, t, rng=rng, jitter_s=0.008) for i in range(8)]
    # lap 9: 0.4 s faster through the third corner (around its apex), 0.6 s slower in the sixth —
    # 0.2 s slower over the lap, so it is NOT the best lap, but within 1.5 % of it
    apex3, apex6 = CORNERS[2][0], CORNERS[5][0]
    faster = t - 0.4 * np.clip((d - (apex3 - 40.0)) / 80.0, 0.0, 1.0) + 0.6 * np.clip((d - (apex6 - 40.0)) / 80.0, 0.0, 1.0)
    laps.append(_lap(9, d, faster, rng=rng, jitter_s=0.008))
    r = li.theoretical_best(laps)
    assert r["reference_lap_id"] != 9
    assert 0.3 <= r["gain"] <= 0.6, r["gain"]
    corner3 = [s for s in r["segment_best"] if s[2] <= apex3 < (s[3] or TRACK_M)]
    assert corner3 and corner3[0][0] == 9, "the mini-sector of corner 3 comes from lap 9"
    assert r["clear_gains"] >= 1
    corner6 = [s for s in r["segment_best"] if s[2] <= apex6 < (s[3] or TRACK_M)]
    assert corner6[0][0] != 9


def test_two_laps_of_the_same_pace_but_different_recording_starts_give_no_gain():
    d, t = _true_time()
    rng = np.random.default_rng(0)
    early = _lap(1, d, t, rng=rng, jitter_s=0.0, start_m=0.5)
    late = _lap(2, d, t, rng=rng, jitter_s=0.0, start_m=12.0)
    r = li.theoretical_best([early, late])
    assert abs(r["gain"]) < 0.01, r["gain"]
    # uncorrected, the late lap's first stretch would look ~0.15 s faster (12 m at 80 m/s)
    assert _old_minimum_gain([early, late]) > 0.1
    assert li.line_offset_s(late["profile"]) == pytest.approx(12.0 / V_MAX, abs=0.01)


def test_mini_sectors_follow_the_braking_points_and_number_10_to_25():
    d, t = _true_time()
    rng = np.random.default_rng(3)
    laps = [_lap(i + 1, d, t, rng=rng) for i in range(4)]
    r = li.theoretical_best(laps)
    assert 10 <= r["segments"] <= 25 and r["aligned_to_corners"] is True
    starts = [s[2] for s in r["segment_best"]]
    for _apex, brake, _v in _stored_corners():
        assert round(brake / STEP) * STEP in starts, (brake, starts)
    assert sum(s[1] for s in r["segment_best"]) == pytest.approx(r["time"], abs=0.005)
    # without stored corners: equally long mini-sectors
    for lap in laps:
        lap["corners"] = None
    r = li.theoretical_best(laps)
    assert 10 <= r["segments"] <= 25 and r["aligned_to_corners"] is False
    lengths = {round((s[3] or TRACK_M) - s[2]) for s in r["segment_best"]}
    assert max(lengths) - min(lengths) <= STEP


def test_the_figure_names_lap_numbers_not_database_ids():
    d, t = _true_time()
    rng = np.random.default_rng(5)
    laps = [_lap(1900 + i, d, t, rng=rng, lap_number=i + 1) for i in range(3)]
    r = li.theoretical_best(laps)
    for lap_id, _s, _a, _b, number in r["segment_best"]:
        assert number == lap_id - 1899
    for lap_id in r["from_laps"]:
        assert r["laps"][lap_id]["lap_number"] == int(lap_id) - 1899
        assert r["laps"][lap_id]["recorded_at"] == 1_700_000_000 + int(lap_id)


def test_the_figure_is_never_slower_than_the_best_lap():
    d, t = _true_time()
    rng = np.random.default_rng(9)
    laps = [_lap(i + 1, d, t * (1.0 + 0.002 * i), rng=rng) for i in range(6)]
    r = li.theoretical_best(laps)
    assert r["time"] <= r["reference_lap_time"] + 1e-9 and r["gain"] >= 0


# ---------------------------------------------------------------- real laps

# Paul Ricard ELMS, Porsche 963, four of the fastest valid laps (live data, 27./30.11.2026): the time
# since the lap's first sample at every 100 m, read through the server's distance axis, and the
# first sample's distance after the line. The fifth-fastest lap (1588) starts 31 m after the line
# and has no stored profile (PROFILE_MAX_START_M), so it is left out as on the server.
RICARD = {
    1784: {"lap_time": 110.384, "sectors": [31.224, 33.197, 45.963], "start": 0.0, "cum": [
        1.494, 2.895, 4.216, 5.5, 6.79, 8.74, 11.295, 13.458, 15.371, 16.98, 18.457, 19.899, 21.927, 24.711,
        28.118, 31.328, 33.948, 36.112, 37.839, 39.433, 40.903, 42.291, 43.616, 44.888, 46.143, 47.361, 48.572,
        49.777, 51.45, 54.248, 57.491, 59.637, 61.379, 62.95, 64.401, 65.767, 67.1, 68.394, 69.69, 71.079,
        72.444, 73.799, 75.503, 77.604, 80.3, 82.448, 84.28, 86.933, 90.002, 92.095, 93.799, 95.334, 97.395,
        100.149, 103.669, 106.685, 108.62, 110.281]},
    1759: {"lap_time": 110.54, "sectors": [31.322, 33.314, 45.905], "start": 9.7, "cum": [
        1.338, 2.735, 4.061, 5.332, 6.62, 8.636, 11.245, 13.438, 15.302, 16.904, 18.357, 19.777, 21.823, 24.624,
        28.0, 31.275, 33.897, 36.056, 37.809, 39.397, 40.872, 42.254, 43.589, 44.869, 46.117, 47.341, 48.545,
        49.733, 51.349, 54.301, 57.574, 59.714, 61.446, 63.004, 64.453, 65.835, 67.151, 68.452, 69.751, 71.087,
        72.428, 73.76, 75.456, 77.662, 80.362, 82.534, 84.366, 87.079, 90.066, 92.066, 93.74, 95.248, 97.259,
        100.019, 103.823, 106.718, 108.64, 110.283]},
    1590: {"lap_time": 110.644, "sectors": [31.234, 33.126, 46.285], "start": 2.1, "cum": [
        1.45, 2.851, 4.174, 5.456, 6.724, 8.639, 11.258, 13.463, 15.363, 16.972, 18.439, 19.843, 21.914, 24.74,
        28.076, 31.298, 34.006, 36.132, 37.852, 39.437, 40.901, 42.276, 43.599, 44.888, 46.129, 47.347, 48.549,
        49.744, 51.344, 54.213, 57.414, 59.553, 61.285, 62.841, 64.291, 65.671, 66.983, 68.275, 69.586, 70.948,
        72.295, 73.613, 75.27, 77.686, 80.39, 82.542, 84.36, 87.05, 90.271, 92.269, 93.941, 95.471, 97.593,
        100.278, 103.881, 106.883, 108.842, 110.488]},
    1753: {"lap_time": 110.718, "sectors": [31.512, 33.256, 45.95], "start": 7.0, "cum": [
        1.378, 2.774, 4.111, 5.396, 6.65, 8.51, 11.199, 13.471, 15.401, 17.017, 18.503, 19.919, 21.96, 24.665,
        28.295, 31.492, 34.152, 36.298, 38.027, 39.633, 41.093, 42.482, 43.817, 45.094, 46.348, 47.574, 48.78,
        49.968, 51.519, 54.334, 57.655, 59.844, 61.597, 63.178, 64.625, 66.005, 67.332, 68.632, 69.951, 71.327,
        72.688, 74.031, 75.737, 77.961, 80.594, 82.749, 84.576, 87.283, 90.277, 92.3, 93.975, 95.49, 97.599,
        100.311, 104.035, 106.926, 108.855, 110.502]},
}
# [apex m, braking point m, min km/h], read from the speed trace of lap 1588
RICARD_CORNERS = [[650, 465, 124], [1320, 1170, 128], [1400, 1345, 105], [1500, 1450, 84], [1660, 1605, 122],
                  [3020, 2785, 93], [3900, 3810, 255], [4460, 4165, 126], [4800, 4685, 100], [5380, 5185, 121],
                  [5480, 5425, 71]]


def _ricard():
    return [{"id": k, "lap_time": v["lap_time"], "sector_times": v["sectors"], "corners": RICARD_CORNERS,
             "profile": {"step": 100.0, "start": v["start"], "end": 5800.0, "cum": v["cum"]}} for k, v in RICARD.items()]


def test_real_laps_land_near_the_sector_based_ideal():
    laps = _ricard()
    r = li.theoretical_best(laps)
    sector_gain = r["sector_ideal"]["gain"]
    assert sector_gain == pytest.approx(0.129, abs=0.001)
    assert sector_gain - 0.05 <= r["gain"] <= 0.4, r["gain"]
    assert r["reference_lap_id"] == 1784 and 10 <= r["segments"] <= 25
    assert _old_minimum_gain(laps) > 1.5, "the old minimum on the same four laps"


def test_real_laps_start_offsets_explain_the_early_marks():
    """Counted from the line, the four laps need the same 0.10-0.13 s from their last 100 m mark to the
    line (uncorrected 0.10-0.26 s): the correction is what the data says, not a guess."""
    rest = []
    for lap in _ricard():
        profile = lap["profile"]
        rest.append(lap["lap_time"] - profile["cum"][-1] - li.line_offset_s(profile))
    assert max(rest) - min(rest) < 0.03, rest
    raw = [lap["lap_time"] - lap["profile"]["cum"][-1] for lap in _ricard()]
    assert max(raw) - min(raw) > 0.15
