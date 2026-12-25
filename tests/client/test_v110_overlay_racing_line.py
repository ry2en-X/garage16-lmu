"""V1.1, overlay "Racing line": metres and side against a line that was moved by a known amount."""
from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from client.overlays import reference as ref
from client.overlays.racing_line import offset_to_line
from tests.client.overlay_laps import Car, view_of
from tests.helpers.synthetic_lap import make_lap


def _moved(df, left):
    """The same lap, `left` metres (an array) to the left of it, in the true plan view (world not mirrored)."""
    x, z = df["pos_x"].to_numpy(dtype=float), df["pos_z"].to_numpy(dtype=float)
    dx, dz = np.gradient(x), np.gradient(z)
    length = np.maximum(np.hypot(dx, dz), 1e-9)
    return x - left * dz / length, z + left * dx / length


def _wave(s):
    return 0.4 + 2.0 * np.sin(s / 130.0)


def _reference(tmp_path, df, steering=True):
    from server.analysis.comparison import _compute_comparison
    from server.analysis.telemetry_analysis import load_lap

    path = tmp_path / "r.parquet"
    (df if steering else df.assign(steering=0.0)).to_parquet(path)
    series = load_lap(path, list(ref.CHANNELS))
    row = SimpleNamespace(lap_time=90.0, sector_times=[], client_version="1.1.0")
    answer = _compute_comparison(series, None, row, None, list(ref.CHANNELS), float(series.dist[0]), float(series.dist[-1]), ref.STEP_M, ref.MAX_POINTS)
    return ref.build(ref.compact(json.loads(json.dumps(answer)), {"lap_id": 1, "lap_time": 90.0}), float(df["lap_dist"].iloc[-1])), series


@pytest.mark.parametrize("mirrored", [False, True])
def test_metres_and_side_are_right(tmp_path, mirrored):
    true_line = make_lap(n=4500)
    reference, _ = _reference(tmp_path, make_lap(n=4500, world_mirrored=mirrored))
    assert reference.mirrored is mirrored and reference.x is not None
    s, t = true_line["lap_dist"].to_numpy(), true_line["t"].to_numpy()
    x, z = _moved(true_line, _wave(s))
    car, view = Car(track=float(s[-1])), view_of(reference)
    errors = []
    for moment in np.arange(0.0, 89.9, 0.02):
        at = float(np.interp(moment, t, s))
        state = car.frame(at, float(np.interp(moment, t, true_line["speed"])), pos=((-1 if mirrored else 1) * float(np.interp(moment, t, x)), float(np.interp(moment, t, z))))
        view.take(state, state.et)
        found = offset_to_line(reference, state.dist, state.pos_x, state.pos_z)
        assert found is not None, at
        errors.append(abs(found - _wave(at)))
    print(f"mirrored={mirrored}: off by at most {max(errors):.3f} m, mean {np.mean(errors):.3f} m")
    assert max(errors) <= 0.25


def test_it_is_the_analysis_offset_with_the_same_sign(tmp_path):
    from server.analysis.racing_line import line_offset

    reference, _ = _reference(tmp_path, make_lap(n=4500))
    xs, ys = np.array(reference.x), np.array(reference.y)
    right = _moved_grid(xs, ys, -1.5)
    server = line_offset(xs, ys, right[0], right[1], reference.step)
    ours = [offset_to_line(reference, reference.start + i * reference.step, right[0][i], right[1][i]) for i in range(20, len(xs) - 20)]
    assert np.allclose(ours, server[20:len(xs) - 20], atol=0.1) and np.median(ours) == pytest.approx(-1.5, abs=0.05)


def _moved_grid(x, y, left):
    dx, dy = np.gradient(x), np.gradient(y)
    length = np.maximum(np.hypot(dx, dy), 1e-9)
    return x - left * dy / length, y + left * dx / length


def test_no_line_without_a_decided_orientation_or_far_away(tmp_path):
    reference, _ = _reference(tmp_path, make_lap(n=4500), steering=False)
    assert reference.x is None and offset_to_line(reference, 100.0, 0.0, 100.0) is None, "left and right would be a guess"
    reference, _ = _reference(tmp_path, make_lap(n=4500))
    assert offset_to_line(reference, 100.0, 40.0, 100.0) is None
    old = replace(reference, x=None, y=None)
    assert offset_to_line(old, 100.0, 0.0, 100.0) is None
    stored = {"lap_id": 1, "lap_time": 90.0, "start": 0.0, "step": 2.0, "times": [i * 0.1 for i in range(20)], "channels": {},
              "x": [0.0] * 20, "y": [float(i) for i in range(20)]}
    assert ref.build(stored).x is None, "kept by an earlier version, without the orientation"


def test_the_window(tmp_path):
    from tests.client.test_v106_window import run_window
    from tests.client.test_v110_overlay_process import PROCESS

    run_window(tmp_path, PROCESS + """
        from client.overlays.shared import SPUN
        step(); save(OverlaySettings(shown=("racing_line",), source="my_best")); tell(settings_serial=1); step()
        overlays.loader.loaded = Loaded(None, moment.references, "ready")
        step(); step()
        item = overlays.windows["racing_line"].overlay
        text = lambda: item.canvas.itemcget(item.number, "text")
        assert alpha("racing_line") == 0.9 and text() == "0.8 m left", text()
        assert item.canvas.coords(item.mark)[0] < item.middle, "left of the line is shown left"
        step(pos_z=-1.25); step(pos_z=-1.25)
        assert text() == "1.2 m right" or text() == "1.3 m right", text()
        assert item.canvas.coords(item.mark)[0] > item.middle
        step(pos_z=0.05); step(pos_z=0.05); assert text() == "on the line"
        step(hidden=SPUN); assert alpha("racing_line") == 0.0
        step(pos_z=200.0); assert alpha("racing_line") == 0.0
        print("WINDOW-OK")
    """)
