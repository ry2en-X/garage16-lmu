"""V1.1, overlay "Goal": the lap time the lap is heading for, against the goal of the website."""
from __future__ import annotations

import pytest

from client.overlays.target import goal_of
from client.overlays.view import View
from tests.client.overlay_laps import Car, pair, reference_from, view_of


def test_the_goal_comes_with_the_laps(client):
    from tests.helpers.v093 import headers, register

    me, other = register(client, "Me"), register(client, "Other")
    params = {"track_name": "Le Mans", "car_name": "499P", "veh_file": "397_25_499P", "vehicle_model": "Ferrari 499P"}

    def ask(who):
        return client.get("/api/v1/overlays/references", params=params, headers=headers(who)).json()
    car = ask(me)["car_model"]
    assert ask(me)["goal"] is None
    saved = client.put("/api/v1/goals", json={"track_name": "Le Mans", "car_model": car, "target_time": 207.5}, headers=headers(me))
    assert saved.status_code == 200, saved.text
    assert ask(me)["goal"] == {"target_time": 207.5} and ask(other)["goal"] is None


def test_the_forecast_ends_at_the_lap_time(tmp_path):
    lap, other = pair("late")
    reference, _ = reference_from(tmp_path, other)
    car, view = Car(), view_of(reference)
    states = list(car.run_up(lap)) + list(car.lap(lap))
    for state in states:
        view.take(state, state.et)
    heading = view.reference.lap_time + view.delta()
    assert heading == pytest.approx(lap.lap_time, abs=0.05)
    empty = View()
    assert goal_of(empty) is None
    empty.use({}, extra={"goal": {"target_time": "soon"}})
    assert goal_of(empty) is None


def test_the_window(tmp_path):
    from tests.client.test_v106_window import run_window
    from tests.client.test_v110_overlay_process import PROCESS

    run_window(tmp_path, PROCESS + """
        step(); save(OverlaySettings(shown=("target",), source="my_best")); tell(settings_serial=1); step()
        overlays.loader.loaded = Loaded(None, {}, "ready")
        step()
        assert alpha("target") == 0.0, "neither a lap nor a goal"
        item = overlays.windows["target"].overlay
        text = lambda which: item.canvas.itemcget(which, "text")
        overlays.loader.loaded = Loaded(None, moment.references, "ready", {"goal": {"target_time": 107.0}})
        for _ in range(4): step()
        assert alpha("target") == 0.9
        assert text(item.figures) == "1:47.14" and text(item.detail) == "Goal 1:47.000   +0.14 s", (text(item.figures), text(item.detail))
        overlays.loader.loaded = Loaded(None, moment.references, "ready", {"goal": {"target_time": 107.141 - 0.002}})
        for _ in range(4): step()
        assert text(item.detail).endswith("0.00 s") and item.canvas.itemcget(item.detail, "fill") == "#4CA771", "on the goal is not behind it"
        overlays.loader.loaded = Loaded(None, moment.references, "ready")
        for _ in range(4): step()
        assert text(item.detail) == "No goal for this track and car"
        overlays.loader.loaded = Loaded(None, {}, "ready", {"goal": {"target_time": 107.0}})
        for _ in range(4): step()
        assert text(item.figures) == "–" and text(item.detail) == "No reference lap yet"
        print("WINDOW-OK")
    """)
