"""V1.1, overlays: the shared area, the live position and the delta — against the server's own comparison."""
from __future__ import annotations

import math
import multiprocessing
import time
from types import SimpleNamespace

import numpy as np
import pytest

from client.lmu.structs import TelemInfoV01
from client.overlays import reference as ref
from client.overlays.live import LiveLap
from client.overlays.shared import NOT_FROM_LINE, OUT_LAP, PITS, REVERSED, SPUN, STATE_FIELDS, Area
from client.overlays.view import View
from client.telemetry.reader import Frame
from tests.helpers.lmu_session import LENGTH, Drive
from tests.helpers.reference_lap import Corner, record, simulate


@pytest.fixture
def area():
    made = Area.create()
    yield made
    made.close()


class Feed:
    """Stands in for the parser of a Drive: every frame goes to LiveLap, every state is kept."""

    def __init__(self):
        self.live, self.states, self.type = LiveLap(), [], Area.create()
        self.view = View()

    def feed(self, frame):
        values = self.live.feed(frame)
        if values is not None:
            self.states.append(self.type.state.type._make(values))
            self.view.take(self.states[-1], self.states[-1].et)

    def take_gaps(self):
        return []

    @property
    def last(self):
        return self.states[-1]


def _feed(**options):
    feed = Feed()
    feed.type.close()
    return feed, Drive(feed, **options)


# ---------------------------------------------------------------------------- the shared area

def test_a_torn_or_unfinished_block_is_never_handed_out(area):
    assert area.control.read() is None, "nothing written yet"
    area.control.write(1, 2, 3, 0, 1, 0)
    other = Area(area.name)
    assert other.control.read().settings_serial == 2
    memory, offset = area._memory, 2048
    memory[offset + 14:offset + 15] = b"\x55"                         # changed without the writer's counter
    assert other.control.read() is None and other.control.discarded >= 1
    area.control.write(2, 2, 3, 0, 1, 0)
    assert other.control.read().beat == 2, "the next write heals it"
    counter = area.control.counter()
    memory[offset:offset + 8] = (counter + 1).to_bytes(8, "little")   # the writer stopped in the middle
    assert other.control.read() is None
    other.close()


def _write_for_ever(name, stop):
    area, number, size = Area(name), 0, len(STATE_FIELDS)
    while not stop.is_set():
        number = (number + 1) % 200
        area.state.write(*[number] * size)


def test_two_processes_at_full_speed_never_mix_two_states(area):
    context = multiprocessing.get_context("spawn")
    stop = context.Event()
    writer = context.Process(target=_write_for_ever, args=(area.name, stop))
    writer.start()
    try:
        seen, until = 0, time.monotonic() + 20
        while seen < 20000 and time.monotonic() < until:
            state = area.state.read()
            if state is not None:
                assert len(set(state)) == 1, state
                seen += 1
        assert seen >= 5000 and area.state.discarded > 0, (seen, area.state.discarded)
    finally:
        stop.set()
        writer.join(10)
        if writer.is_alive():
            writer.kill()


# ---------------------------------------------------------------------------- when a comparison would be wrong

def test_a_lap_counts_from_the_line_and_the_clock_is_exact():
    feed, drive = _feed(dist=LENGTH - 500)
    drive.drive(400)
    assert feed.last.hidden == NOT_FROM_LINE and math.isnan(feed.last.lap_time)
    drive.drive(1100)
    assert feed.last.hidden == 0
    assert feed.last.dist == pytest.approx(drive.dist, abs=0.5), "with every frame, although LMU refreshes it 5 times a second"
    assert feed.last.lap_time == pytest.approx(drive.et - drive.crossings[drive.lap], abs=0.02)


def test_pit_lane_out_lap_and_garage_are_hidden():
    feed, drive = _feed(dist=LENGTH - 500)
    drive.drive(1000)
    drive.in_pits = True
    drive.drive(100, 20)
    assert feed.last.hidden & PITS
    drive.in_pits = False
    drive.drive(500)
    assert feed.last.hidden & OUT_LAP and not feed.last.hidden & PITS
    drive.drive(LENGTH)
    assert feed.last.hidden == 0, "the next lap from the line counts again"
    drive.to_garage()
    drive.in_pits = False
    drive.drive(800)
    assert feed.last.hidden & NOT_FROM_LINE and feed.last.hidden & OUT_LAP and math.isnan(feed.last.lap_time)


def test_spin_reversing_restart_and_a_hole_in_the_data_are_hidden():
    def driven():
        feed, drive = _feed(dist=LENGTH - 500)
        drive.drive(1500)
        assert feed.last.hidden == 0
        return feed, drive

    feed, drive = driven()
    drive.tele.local_vel.x = 80.0
    drive.drive(20)
    drive.tele.local_vel.x = 0.0
    drive.drive(300)
    assert feed.last.hidden == SPUN, "until the end of the lap"
    drive.drive(LENGTH)
    assert feed.last.hidden == 0

    feed, drive = driven()
    drive.dist -= 20
    drive.drive(5, 2)
    assert feed.last.hidden & REVERSED

    feed, drive = driven()
    serial = feed.last.context_serial
    drive.et = 5.0
    drive.drive(50)
    assert feed.last.context_serial == serial + 1 and feed.last.hidden == NOT_FROM_LINE

    feed, drive = driven()
    drive.drive(200, frames=False)
    drive.drive(50)
    assert feed.last.hidden == NOT_FROM_LINE


def test_old_data_is_not_shown():
    feed, drive = _feed(dist=LENGTH - 500)
    drive.drive(1000)
    view = feed.view
    assert view.on_track
    view.now += 0.5
    assert view.on_track
    view.now += 1.0
    assert not view.on_track and view.delta() is None


# ---------------------------------------------------------------------------- the delta is the LapTime Analyzer's

TRACK = 5200.0
SLOW = [Corner(900, 95), Corner(1900, 150), Corner(3000, 80), Corner(4300, 120)]
FAST = [Corner(930, 98), Corner(1890, 160), Corner(3030, 82), Corner(4320, 118)]


def _drive_live(lap, phase, scoring_every=10):
    """The lap as the game shows it: a run-up, then the lap itself, frame by frame at 50 Hz, asked for at 60 Hz."""
    live, out = LiveLap(), []
    tele = TelemInfoV01()
    session = SimpleNamespace(track_name=b"Test", session=5, lap_dist=TRACK)
    begin = 1000.0
    kind = Area.create()
    times = np.concatenate((np.arange(-4.0, 0.0, 0.02), np.arange(0.0, lap.lap_time, 0.02))) + phase * 0.02
    raw = 0.0
    for index, moment in enumerate(times):
        if moment < 0:
            dist, speed = TRACK + moment * float(lap.v[0]), float(lap.v[0])
        else:
            dist, speed = float(np.interp(moment, lap.t, lap.d)), float(np.interp(moment, lap.t, lap.v))
        if index % scoring_every == 0:
            raw = dist
        tele.elapsed_time, tele.local_vel.z, tele.lap_number = begin + moment, -speed, 2 if moment >= 0 else 1
        scoring = SimpleNamespace(lap_dist=raw, in_pits=False, last_lap_time=0.0, count_lap_flag=2)
        for _ in range(2):                                            # asked twice for the same moment
            values = live.feed(Frame(telemetry=tele, scoring=scoring, session=session))
            if values is not None:
                out.append(kind.state.type._make(values))
    kind.close()
    return out


def _answer(tmp_path, lap, name, phase):
    """What GET /analysis/compare?lap_a=… answers for a recorded lap, and the loaded series for the server's own delta."""
    import json

    from server.analysis.comparison import _compute_comparison
    from server.analysis.telemetry_analysis import load_lap

    path = tmp_path / f"{name}.parquet"
    record(lap, phase=phase).to_parquet(path)
    series = load_lap(path, list(ref.CHANNELS))
    row = SimpleNamespace(lap_time=lap.lap_time, sector_times=[], client_version="1.1.0")
    result = _compute_comparison(series, None, row, None, list(ref.CHANNELS), float(series.dist[0]), float(series.dist[-1]), ref.STEP_M, ref.MAX_POINTS)
    return json.loads(json.dumps(result)), series


@pytest.mark.parametrize("phase", [0.0, 0.37, 0.9])
@pytest.mark.parametrize("mine, other", [(SLOW, FAST), (FAST, SLOW)])
def test_the_live_delta_is_the_one_of_the_lap_analysis(tmp_path, mine, other, phase):
    from server.analysis.telemetry_analysis import common_range, delta_calibration, delta_series

    lap, reference_lap = simulate(TRACK, mine), simulate(TRACK, other)
    answer, series_b = _answer(tmp_path, reference_lap, "reference", 0.37)
    _, series_a = _answer(tmp_path, lap, "mine", phase)
    built = ref.build(ref.compact(answer, {"lap_id": 7, "lap_time": reference_lap.lap_time}), TRACK)
    lo, hi = common_range(series_a, series_b)
    grid = np.arange(lo, hi, 5.0)
    rate = delta_calibration(series_a, series_b, lap.lap_time, reference_lap.lap_time)["_rate"]
    analysed = delta_series(series_a, series_b, grid, rate)
    view, worst, checked = View(), 0.0, 0
    view.use({"my_best": built})
    view.source = "my_best"
    for state in _drive_live(lap, phase):
        view.take(state, state.et)
        delta = view.delta()
        if state.hidden or not lo <= state.dist <= hi:
            continue
        worst = max(worst, abs(delta - float(np.interp(state.dist, grid, analysed))))
        checked += 1
    print(f"worst deviation {worst * 1000:.1f} ms at {checked} points")
    assert checked > 2000 and worst <= 0.05, worst
    assert abs(built.time_at(TRACK) - reference_lap.lap_time) < 0.002


def test_a_recording_with_an_implausible_beginning_starts_where_the_analysis_starts(tmp_path):
    answer, _ = _answer(tmp_path, simulate(TRACK, FAST), "r", 0.37)
    whole = ref.build(ref.compact(answer, {"lap_id": 1, "lap_time": 100.0}), 0.0)
    answer["start"]["a"]["clean_from_m"] = answer["grid"]["start"] + 100.0
    cut = ref.build(ref.compact(answer, {"lap_id": 1, "lap_time": 100.0}), 0.0)
    assert cut.start == pytest.approx(whole.start + 100.0) and cut.value("speed", 2000) == pytest.approx(whole.value("speed", 2000))
    answer["time"]["a"][5] = None
    with pytest.raises(ref.Unusable):
        ref.compact(answer, {"lap_id": 1, "lap_time": 100.0})


def test_the_menu_is_told_from_the_car_and_a_flag_that_never_comes_does_not_keep_the_overlays_away():
    from client.overlays.shared import MENU
    from tests.client.overlay_laps import Car

    car = Car()
    car.session.in_realtime = False
    assert car.frame(100.0, 0.0, in_pits=True, control=0).hidden & MENU, "the garage menu"
    car.session.in_realtime = True
    assert not car.frame(100.0, 0.0).hidden & MENU
    car.session.in_realtime = False
    assert all(car.frame(100.0 + i, 50.0).hidden & MENU for i in range(400)), "it has worked once: believed, also while the car rolls"

    car = Car()                                      # in_realtime never becomes true
    car.session.in_realtime = False
    assert all(car.frame(100.0 + i, 50.0, control=1).hidden & MENU for i in range(400)), "the AI drives, the driver watches"
    seen = [bool(car.frame(500.0 + i, 50.0, control=0).hidden & MENU) for i in range(400)]
    assert seen[0] and seen[100] and not seen[200] and not seen[-1]
    assert not car.frame(900.0, 0.0).hidden & MENU, "and from then on"


def test_a_distance_that_falls_back_beside_the_track_hides_the_comparison_only_until_it_has_caught_up():
    """V1.2, from a real lap (Indianapolis, 26.12.2026): 25 m off the track LMU's distance jumped back 7.4 m although the car drove on;
    all overlays stayed away for the last 29 % of the lap."""
    from tests.client.overlay_laps import Car

    car = Car()
    for step in range(60):
        car.frame(1000.0 + step, 50.0, path_lateral=0.0, track_edge=6.0)
    state = [car.frame(1040.0, 50.0, path_lateral=25.0, track_edge=6.0) for _ in range(12)][-1]
    assert state.hidden & REVERSED
    state = [car.frame(1075.0 + step, 50.0, path_lateral=1.0, track_edge=6.0) for step in range(12)][-1]
    assert not state.hidden & REVERSED
    state = [car.frame(1050.0, 50.0, path_lateral=1.0, track_edge=6.0) for _ in range(12)][-1]
    assert state.hidden & REVERSED
    state = [car.frame(1120.0 + step, 50.0, path_lateral=1.0, track_edge=6.0) for step in range(12)][-1]
    assert state.hidden & REVERSED, "driven backwards on the track: for the rest of the lap, as before"
