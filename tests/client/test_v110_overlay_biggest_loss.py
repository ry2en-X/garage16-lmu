"""V1.1, overlay "Biggest time loss": after a lap the corner the lap analysis would name, or nothing."""
from __future__ import annotations

import pytest

from client.overlays.shared import SPUN
from tests.client.overlay_laps import PAIRS, Car, analysed, pair, reference_from, view_of


def _drive(view, car, laps, change=lambda state: state):
    for lap_index, lap in enumerate(laps):
        for state in (car.run_up(lap) if lap_index == 0 else ()):
            view.take(state, state.et)
        for state in car.lap(lap):
            state = change(state)
            view.take(state, state.et)
    for index, state in enumerate(car.lap(laps[-1])):          # over the line
        view.take(state, state.et)
        if index > 50:
            break


@pytest.mark.parametrize("name", list(PAIRS))
def test_it_names_the_corner_the_lap_analysis_names(tmp_path, name):
    from server.analysis.corners import corner_analysis
    from server.analysis.telemetry_analysis import delta_calibration

    lap, other = pair(name)
    reference, series_b = reference_from(tmp_path, other)
    series_a = analysed(tmp_path, lap, "mine", 0.37)
    rate = delta_calibration(series_a, series_b, lap.lap_time, other.lap_time)["_rate"]
    expected = max(corner_analysis(series_a, series_b, rate), key=lambda corner: corner["delta"])
    view, car = view_of(reference), Car()
    _drive(view, car, [lap])
    worst = view.corners.worst
    assert worst.n == expected["n"] and abs(worst.loss - expected["delta"]) <= 0.05, (worst, expected["n"], expected["delta"])
    assert abs(worst.brake_diff - (expected["a"]["brake"] - expected["b"]["brake"])) <= 5.0


def test_no_corner_after_a_lap_with_a_spin_or_one_not_seen_from_the_line(tmp_path):
    lap, other = pair("early")
    reference, _ = reference_from(tmp_path, other)
    view, car = view_of(reference), Car()
    _drive(view, car, [lap], lambda s: s._replace(hidden=SPUN) if s.lap_time > 60.0 else s)
    assert view.corners.worst is None
    view, car = view_of(reference), Car()
    for state in car.lap(lap):                                   # no run-up: the start of this lap was not seen
        view.take(state, state.et)
    for index, state in enumerate(car.lap(lap)):
        view.take(state, state.et)
        if index > 50:
            break
    assert view.corners.worst is None


def test_the_window(tmp_path):
    from tests.client.test_v106_window import run_window
    from tests.client.test_v110_overlay_process import PROCESS

    run_window(tmp_path, PROCESS + """
        from client.overlays.corners import Result
        from client.overlays.shared import PITS
        step(); save(OverlaySettings(shown=("biggest_loss",))); tell(settings_serial=1); step()
        overlays.loader.loaded = Loaded(None, moment.references, "ready")
        step(); step()
        assert alpha("biggest_loss") == 0.0, "no lap finished yet"
        item = overlays.windows["biggest_loss"].overlay
        overlays.view.corners.worst = Result(3, 0.31, -12.0, now[0]); step()
        assert alpha("biggest_loss") == 0.9
        assert item.canvas.itemcget(item.figures, "text") == "Corner 3  +0.31 s"
        assert item.canvas.itemcget(item.detail, "text") == "braked 12 m too early"
        step(hidden=PITS); assert alpha("biggest_loss") == 0.9, "the example"
        step(); assert alpha("biggest_loss") == 0.9
        for _ in range(80): step()
        assert alpha("biggest_loss") == 0.0, "gone after a while"
        overlays.view.corners.worst = Result(3, 0.02, -12.0, now[0]); step()
        assert alpha("biggest_loss") == 0.0
        print("WINDOW-OK")
    """)
