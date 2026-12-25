"""V1.1, overlay "Track limits": warnings where the driver lost laps himself, "does not count" only when LMU says so."""
from __future__ import annotations

import pytest

from client.overlays.shared import NOT_FROM_LINE, OUT_LAP, PITS, SPUN
from client.overlays.track_limits import place_ahead, why_not_counted
from server.api.v1.overlays import _place_of
from tests.client.overlay_laps import Car, pair, reference_from, view_of


def _finding(code, at, t, severity="review"):
    return {"code": code, "at": at, "t": t, "severity": severity}


def test_where_a_lap_was_lost():
    off = _finding("four_wheels_off", 900.0, 20.0)
    mark = _finding("game_invalidated", 1100.0, 23.0, "invalid")
    assert _place_of({"findings": [mark, off]}, False) == (900.0, True), "LMU reports late; the file shows where it was"
    assert _place_of({"findings": [mark]}, False) == (1100.0, False)
    assert _place_of({"findings": [mark, _finding("wheels_off", 900.0, 5.0, "info")]}, False) == (1100.0, False), "too long before"
    assert _place_of({"findings": [off]}, False) is None, "the lap was not lost"
    assert _place_of({"findings": [off]}, True) == (900.0, True), "invalidated by an admin"
    assert _place_of({"findings": [mark, _finding("pit_lane", None, None, "invalid")]}, False) is None
    assert _place_of({"findings": [_finding("lap_time_mismatch", 10.0, 1.0, "invalid")]}, False) is None
    assert _place_of({}, False) is None


def test_the_server_names_only_the_callers_own_places_on_this_layout(client):
    from server.core.database import SessionLocal
    from server.core.models import Lap
    from tests.helpers.synthetic_lap import make_lap
    from tests.helpers.v093 import headers, register, upload_df

    me, other = register(client, "Me"), register(client, "Other")

    def lost(who, number, at, track="Le Mans", valid=False, review=None):
        lap_id = upload_df(client, who, make_lap(), lap_number=number, track=track)["lap_id"]
        with SessionLocal() as db:
            lap = db.get(Lap, lap_id)
            lap.is_valid, lap.review_status = valid, review
            lap.validation = {"findings": [_finding("game_invalidated", at, 23.0, "invalid")]}
            db.commit()
    lost(me, 1, 700.0)
    lost(me, 2, 760.0)
    lost(me, 3, 2000.0, valid=True)                               # counted after all
    lost(me, 4, 1500.0, track="Monza")
    lost(other, 1, 300.0)
    answer = client.get("/api/v1/overlays/references", headers=headers(me), params={"track_name": "Le Mans", "car_name": "x"})
    assert answer.json()["track_limits"] == [{"at": 760.0, "exact": False, "laps": 2}]


def test_does_not_count_is_only_lmus_word(tmp_path):
    lap, other = pair("close")
    reference, _ = reference_from(tmp_path, other)
    car, view = Car(), view_of(reference)
    states = list(car.run_up(lap)) + list(car.lap(lap))
    for state in states:
        view.take(state, state.et)
        assert why_not_counted(view) is None
    last = states[-1]

    def told(**changes):
        state = last._replace(et=last.et + told.n, **changes)
        told.n += 1
        view.take(state, state.et)
        return why_not_counted(view)
    told.n = 1.0
    assert told(invalidated=1) == "LMU has declared it invalid"
    assert told(invalidated=1, steps=last.steps + 3) == "LMU has declared it invalid (track limits)"
    assert told(count_lap_flag=1) == "LMU does not count its time"
    assert told(count_lap_flag=0) == "LMU counts neither lap nor time"
    assert told(steps=last.steps + 3, penalties=1) is None, "steps and penalties alone are no verdict"
    assert told(invalidated=1, hidden=SPUN) is not None, "after a spin LMU's word is still true"
    for hidden in (PITS, OUT_LAP, NOT_FROM_LINE):
        assert told(invalidated=1, hidden=hidden) is None, hidden
    assert told(invalidated=1, lap_time=0.5) is None, "the flag of the lap before may still stand"


@pytest.mark.parametrize("exact, far, near", [(True, 250.0, 0.0), (False, 450.0, 50.0)])
def test_the_warning_comes_before_the_place(tmp_path, exact, far, near):
    lap, other = pair("close")
    reference, _ = reference_from(tmp_path, other)
    car, view = Car(), view_of(reference)
    view.use(view.references, extra={"track_limits": [{"at": 1500.0, "exact": exact, "laps": 2}, {"at": "x"}]})
    warned = []
    for state in list(car.run_up(lap)) + list(car.lap(lap)):
        view.take(state, state.et)
        found = place_ahead(view)
        if found:
            warned.append(state.dist)
            assert found[1] == 2 and found[0] == pytest.approx(1500.0 - state.dist)
    assert min(warned) == pytest.approx(1500.0 - far, abs=3.0) and max(warned) == pytest.approx(1500.0 - near, abs=3.0)
    view.take(state._replace(et=state.et + 1, dist=1400.0, hidden=SPUN), state.et + 1)
    assert place_ahead(view) is None


def test_a_place_right_after_the_line_is_warned_of_on_the_straight_before(tmp_path):
    lap, other = pair("close")
    reference, _ = reference_from(tmp_path, other)
    view = view_of(reference)
    view.use(view.references, extra={"track_limits": [{"at": 80.0, "exact": True, "laps": 1}]})
    car = Car()
    states = list(car.run_up(lap)) + list(car.lap(lap))
    for state in states:
        view.take(state, state.et)
    assert place_ahead(view) == (pytest.approx(80.0 + lap.length - states[-1].dist, abs=0.1), 1)


def test_the_window(tmp_path):
    from tests.client.test_v106_window import run_window
    from tests.client.test_v110_overlay_process import PROCESS

    run_window(tmp_path, PROCESS + """
        step(); save(OverlaySettings(shown=("track_limits",))); tell(settings_serial=1); step()
        overlays.loader.loaded = Loaded(None, moment.references, "ready")
        step()
        assert alpha("track_limits") == 0.0, "nothing to say"
        item = overlays.windows["track_limits"].overlay
        text = lambda which: item.canvas.itemcget(which, "text")
        overlays.loader.loaded = Loaded(None, moment.references, "ready", {"track_limits": [{"at": moment.state.dist + 118.0, "exact": True, "laps": 3}]})
        step(); step()
        assert alpha("track_limits") == 0.9 and text(item.head) == "Track limits in 120 m" and text(item.detail) == "3 laps lost here before"
        step(invalidated=1, lap_time=30.0)
        assert text(item.head) == "Lap does not count" and text(item.detail) == "LMU has declared it invalid"
        step()
        assert text(item.head) == "Track limits in 120 m", "back at once"
        print("WINDOW-OK")
    """)
