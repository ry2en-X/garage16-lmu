"""V1.0.5 — edge cases of the mini-sector split behind the theoretical best (lap_insights._section_marks)
and of theoretical_best() itself: unusable corners, corners too close together, too many corners, a
profile too short to halve, laps without lap time or profile."""
from __future__ import annotations

import numpy as np

from server.analysis import lap_insights as li


def _ok(bounds, count, min_len):
    assert bounds[0] == 0 and bounds[-1] == count and bounds == sorted(set(bounds))
    lengths = np.diff(bounds)
    assert len(lengths) <= li.THEO_SECTIONS_MAX
    return lengths


def test_unusable_corner_entries_are_skipped_and_a_corner_without_braking_point_uses_apex_minus_100():
    step, count = 10.0, 500                                   # 5 km, marks every 10 m
    corners = ["junk", [], ["x", 1.0], [1500.0], [3000.0, 2900.0]]
    bounds, aligned = li._section_marks(count, step, corners)
    assert aligned is True
    assert 140 in bounds                                      # apex 1500 m - 100 m -> mark 140
    assert 290 in bounds                                      # braking point 2900 m -> mark 290
    _ok(bounds, count, 10)


def test_corners_closer_than_a_mini_sector_are_merged():
    step, count = 10.0, 500
    corners = [[1000.0, 1000.0], [1050.0, 1050.0], [3000.0, 3000.0]]   # 100 and 105: only 5 marks apart
    bounds, _ = li._section_marks(count, step, corners)
    lengths = _ok(bounds, count, 10)
    assert min(lengths) >= 10
    assert not (100 in bounds and 105 in bounds)


def test_too_many_corners_are_merged_down_to_the_maximum_at_the_start_and_the_end():
    step, count = 10.0, 1000                                  # 10 km
    # 40 braking points; the first and the last mini-sector are the shortest ones -> j == 0 / j == last
    marks = [11] + [int(x) for x in np.linspace(40, 960, 38)] + [988]
    corners = [[m * step, m * step] for m in marks]
    bounds, aligned = li._section_marks(count, step, corners)
    assert aligned is True
    lengths = _ok(bounds, count, 10)
    assert len(lengths) == li.THEO_SECTIONS_MAX and min(lengths) >= 10


def test_a_profile_too_short_to_halve_keeps_fewer_mini_sectors():
    step, count = 10.0, 30                                    # 300 m: at most 3 mini-sectors of 100 m
    bounds, aligned = li._section_marks(count, step, None)
    assert aligned is False
    lengths = _ok(bounds, count, 10)
    assert len(lengths) < li.THEO_SECTIONS_MIN and min(lengths) >= 10


def test_one_corner_on_a_long_lap_is_halved_up_to_the_minimum():
    step, count = 10.0, 600
    bounds, aligned = li._section_marks(count, step, [[3000.0, 3000.0]])
    assert aligned is True
    lengths = _ok(bounds, count, 10)
    assert len(lengths) >= li.THEO_SECTIONS_MIN


def test_theoretical_best_without_usable_laps_and_without_profiles():
    assert li.theoretical_best([]) is None
    assert li.theoretical_best([{"id": 1, "lap_time": 0}, {"id": 2, "lap_time": None}]) is None
    laps = [{"id": 1, "lap_time": 91.0, "sector_times": [30.0, 31.0, 30.0], "lap_number": 3},
            {"id": 2, "lap_time": 91.2, "sector_times": [29.8, 31.2, 30.2], "lap_number": 4, "profile": None}]
    out = li.theoretical_best(laps)
    assert out["best_lap_id"] == 1 and "time" not in out                # no profile: no mini-sector figure
    assert out["sector_ideal"]["time"] == 90.8                          # 29.8 + 31.0 + 30.0
    assert out["laps"]["2"]["lap_number"] == 4                          # lap numbers named, not ids
