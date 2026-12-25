"""V1.1, overlay "Next corner": what it says after a corner is what the lap analysis says about it."""
from __future__ import annotations

import pytest

from client.overlays.corners import parse
from client.overlays.next_corner import next_corner, result_text
from client.overlays.corners import Result
from tests.client.overlay_laps import PAIRS, Car, analysed, pair, reference_from, view_of


def _results(tmp_path, name, phase, **drive):
    lap, other = pair(name)
    reference, series_b = reference_from(tmp_path, other)
    car, view = Car(), view_of(reference)
    told, finished = {}, {}

    def take(state):
        view.take(state, state.et)
        result = view.corners.latest
        if result is not None and result.loss is None:
            told.setdefault(result.n, result)
        elif result is not None:
            finished.setdefault(result.n, result)
    for state in car.run_up(lap):
        take(state)
    for state in car.lap(lap, **drive):
        take(state)
    last_lap = list(view.corners.results)
    for index, state in enumerate(car.lap(lap)):
        take(state)
        if index > 100:
            break
    return lap, other, reference, series_b, view, told, finished, last_lap


@pytest.mark.parametrize("phase", [0.0, 0.37, 0.9])
@pytest.mark.parametrize("name", list(PAIRS))
def test_time_and_braking_point_per_corner_are_those_of_the_lap_analysis(tmp_path, name, phase):
    from server.analysis.corners import corner_analysis
    from server.analysis.telemetry_analysis import delta_calibration

    lap, other, reference, series_b, view, told, finished, _ = _results(tmp_path, name, phase)
    series_a = analysed(tmp_path, lap, "mine", phase)
    rate = delta_calibration(series_a, series_b, lap.lap_time, other.lap_time)["_rate"]
    table = corner_analysis(series_a, series_b, rate)
    assert len(table) == len(reference.corners) == len(finished) == 3
    worst_loss = worst_brake = 0.0
    for corner in table:
        result = finished[corner["n"]]
        worst_loss = max(worst_loss, abs(result.loss - corner["delta"]))
        worst_brake = max(worst_brake, abs(result.brake_diff - (corner["a"]["brake"] - corner["b"]["brake"])))
        assert abs(reference.corners[corner["n"] - 1].brake - corner["b"]["brake"]) <= 5.0
    print(f"{name}: loss off by at most {worst_loss * 1000:.0f} ms, braking point by {worst_brake:.1f} m; {[c['delta'] for c in table]}")
    assert worst_loss <= 0.05 and worst_brake <= 5.0
    for n, early in told.items():
        assert abs(early.brake_diff - finished[n].brake_diff) < 0.5, "the braking point told early is the final one"
    assert set(told) >= {1, 2}


def test_nothing_is_said_after_a_spin_in_the_pits_or_when_switched_on_mid_lap(tmp_path):
    lap, other = pair("close")
    reference, _ = reference_from(tmp_path, other)
    for change in ({"in_pits": True}, {}):
        car, view = Car(), view_of(reference)
        states = list(car.run_up(lap)) + list(car.lap(lap))
        if change:
            states = [s._replace(hidden=1) if 30.0 < s.lap_time < 31.0 else s for s in states]
        else:
            states = [s for s in states if not s.lap_time < 10.0]          # the overlays were switched on 10 s into the lap
        for state in states:
            view.take(state, state.et)
        assert view.corners.latest is None and not [r for r in view.corners.results if r]
    car, view = Car(), view_of(reference)
    for state in list(car.run_up(lap)) + list(car.lap(lap)):
        hole = 1900.0 < state.dist < 2100.0                                 # frames lost around the second corner
        if not hole:
            view.take(state, state.et)
    assert [r and r.n for r in view.corners.results] == [None, None]


def test_the_texts_and_the_corner_ahead():
    corners = parse([{"apex": 900.0, "brake": 800.0, "speed": 90.0, "gear": 3}, {"apex": 2100.0, "brake": None, "speed": 180.0, "gear": None}])
    assert [next_corner(corners, dist) for dist in (0.0, 899.0, 901.0, 2101.0)] == [0, 0, 1, 0]
    assert result_text(Result(3, 0.12, -8.0, 0.0)) == "Corner 3 · +0.12 s · braked 8 m too early"
    assert result_text(Result(3, -0.12, -8.0, 0.0)) == "Corner 3 · −0.12 s · braked 8 m earlier"
    assert result_text(Result(3, None, 12.0, 0.0)) == "Corner 3 · braked 12 m later"
    assert result_text(Result(3, 0.05, 2.0, 0.0)) == "Corner 3 · +0.05 s", "2 m is measurement"
    assert parse([{"apex": 1}]) == () == parse("nonsense") == parse(None)


def test_the_server_sends_the_corners_with_each_lap(client):
    from tests.helpers.synthetic_lap import make_lap
    from tests.helpers.v093 import headers, register, upload_df

    me = register(client, "Me")
    upload_df(client, me, make_lap(), vehicle_model="Ferrari 499P")
    answer = client.get("/api/v1/overlays/references", headers=headers(me),
                        params={"track_name": "Le Mans", "car_name": "499P Custom Team 2025 #397", "veh_file": "397_25_499P", "vehicle_model": "Ferrari 499P"})
    corners = parse(answer.json()["references"]["my_best"]["corners"])
    assert len(corners) >= 2 and all(c.gear == 4 and c.brake < c.apex and c.speed > 30 for c in corners), corners
