"""V1.2.1.1: while the car stands one sample a second is recorded, and nothing measured from the lap changes."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from client.telemetry import parser as parser_module
from client.telemetry.channels import EXTENDED_COLUMNS
from client.telemetry.compact_file import write
from client.telemetry.parser import LapParser, lap_context, race_server
from client.telemetry.recorder import LapRecorder
from client.telemetry.standby import STANDBY_AFTER_S, Standby
from server.analysis.lap_insights import compute
from server.analysis.standing import standing_steps, time_weights
from server.analysis.telemetry_health import file_health

HZ = 50.0
TRACK = 4000.0


def _frame(number, dist, t, speed, *, fuel=50.0, in_pits=False, wear=0.6, penalties=0, last=0.0):
    wheel = SimpleNamespace(pressure=180.0, temperature=(350.0, 351.0, 352.0), brake_temp=600.0)
    ext = {"in_pits": float(in_pits), "num_penalties": float(penalties), "count_lap_flag": 2.0,
           **{f"wear_{w}": wear for w in ("fl", "fr", "rl", "rr")}}
    tele = SimpleNamespace(
        lap_number=number, elapsed_time=t, vehicle_name=b"499P #397", local_vel=SimpleNamespace(x=0.0, y=0.0, z=-speed),
        unfiltered_throttle=0.5, unfiltered_brake=0.0, unfiltered_clutch=0.0, unfiltered_steering=0.0, gear=3, engine_rpm=5000.0,
        fuel=fuel, pos=SimpleNamespace(x=dist, y=0.0, z=0.0), wheel=[wheel] * 4, vehicle_model=b"Ferrari 499P\x00", ext=ext)
    scoring = SimpleNamespace(lap_dist=dist, in_pits=in_pits, count_lap_flag=2, last_lap_time=last, last_sector1=30.0, last_sector2=60.0,
                              vehicle_class=b"Hyper", veh_filename=b"397_25_499P", num_penalties=penalties)
    session = SimpleNamespace(track_name=b"Le Mans", session=10, ambient_temp=22.0, track_temp=30.0, lap_dist=TRACK)
    return SimpleNamespace(telemetry=tele, scoring=scoring, session=session)


@pytest.fixture(autouse=True)
def _channels(monkeypatch):
    monkeypatch.setitem(LapParser._build_sample.__globals__, "extract_extended",
                        lambda tele, scoring=None: tuple(tele.ext.get(name, 0.0) for name in EXTENDED_COLUMNS))


def _drive(wait=45.0, garage=0.0):
    """Lap 1: (garage) 2000 m, a stop of `wait` seconds with fuel and tyres, 2000 m. Then the line."""
    frames, t, step, dist = [], 100.0, 1.0 / HZ, 0.0
    for _ in range(int(garage * HZ)):
        frames.append(_frame(1, dist, t, 0.0, in_pits=True))
        t += step
    while dist < 2000.0:
        frames.append(_frame(1, dist, t, 50.0))
        dist, t = dist + 50.0 * step, t + step
    began = t
    while t - began < wait:
        stood = t - began
        frames.append(_frame(1, 2000.0, t, 0.0, in_pits=True, fuel=50.0 + min(max(stood - 5.0, 0.0), 20.0) * 2.0,
                             wear=1.0 if stood > 32.0 else 0.6))
        t += step
    fuel = frames[-1].telemetry.fuel
    while dist < TRACK:
        frames.append(_frame(1, dist, t, 50.0, fuel=fuel, wear=1.0))
        dist, t = dist + 50.0 * step, t + step
    lap_time = t - 100.0
    for i in range(5):
        frames.append(_frame(2, 1.0 + i, t + i * step, 50.0, fuel=fuel, wear=1.0, last=lap_time))
    return frames, lap_time


def _lap(frames):
    parser, lap = LapParser(late_window_seconds=0), None
    for frame in frames:
        lap = parser.feed(frame) or lap
    return parser, lap


def _figures(lap):
    df = LapRecorder._build_dataframe(lap)
    columns = {name: df[name].to_numpy(dtype=float) for name in df.columns if df[name].dtype.kind in "fi"}
    return compute(columns, lap_time=lap.lap_time, tail_samples=lap.tail_samples), columns


def _full(monkeypatch, frames):
    monkeypatch.setattr(Standby, "add", lambda self, buffer, sample, now: buffer.append(sample))
    try:
        return _lap(frames)[1]
    finally:
        monkeypatch.undo()
        monkeypatch.setitem(LapParser._build_sample.__globals__, "extract_extended",
                            lambda tele, scoring=None: tuple(tele.ext.get(name, 0.0) for name in EXTENDED_COLUMNS))


def test_a_pit_stop_keeps_every_figure_with_a_fraction_of_the_samples(monkeypatch, tmp_path):
    frames, lap_time = _drive()
    full, thin = _full(monkeypatch, frames), _lap(frames)[1]
    assert len(thin.samples) < len(full.samples) - 33 * HZ and thin.lap_time == full.lap_time == lap_time
    assert thin.samples[-1].t == full.samples[-1].t, "the clock of the lap is untouched"
    before, _ = _figures(full)
    after, columns = _figures(thin)
    assert after["pit"]["stationary_s"] == pytest.approx(before["pit"]["stationary_s"], abs=0.11)
    assert after["pit"]["stationary_s"] == pytest.approx(45.0, abs=0.11)
    assert after["pit"]["lane_s"] == pytest.approx(before["pit"]["lane_s"], abs=0.11)
    assert after["fuel_added_l"] == before["fuel_added_l"] == 40.0
    assert after["tyres_changed"] == before["tyres_changed"] == ["fl", "fr", "rl", "rr"]
    # and what LMU filled in while the car stood is a line: the level at any moment is right
    full_t, full_fuel = np.array([s.t for s in full.samples]), np.array([s.fuel for s in full.samples])
    assert np.abs(np.interp(full_t, columns["t"], columns["fuel"]) - full_fuel).max() <= 2.0 / 1.9
    sizes = []
    for name, lap in (("full", full), ("thin", thin)):
        write(LapRecorder._build_dataframe(lap), tmp_path / name)
        sizes.append((tmp_path / name).stat().st_size)
    assert sizes[1] < sizes[0]


def test_an_hour_in_the_garage_costs_a_sample_a_second(monkeypatch):
    frames, _ = _drive(wait=0.0, garage=1200.0)
    parser = LapParser(late_window_seconds=0)
    for frame in frames[:int(1200 * HZ)]:
        parser.feed(frame)
    assert len(parser._buffer) < STANDBY_AFTER_S * HZ + 1200
    for frame in frames[int(1200 * HZ):]:
        lap = parser.feed(frame)
        if lap is not None:
            break
    gaps = np.diff([s.t for s in lap.samples])
    assert gaps.max() < 1.1
    assert [g for g in gaps[-int(60 * HZ):] if g > 0.05] == [], "moving again: every frame"
    figures, _ = _figures(lap)
    assert figures["pit"]["stationary_s"] == pytest.approx(1200.0, abs=0.5)


def test_what_happens_while_the_car_stands_is_kept_to_the_frame():
    frames = [_frame(1, 10.0, 100.0 + i / HZ, 0.0, in_pits=True, penalties=int(i >= 1510)) for i in range(2000)]
    parser, _ = _lap(frames)
    buffer = parser._buffer
    index = EXTENDED_COLUMNS.index("num_penalties")
    at = next(i for i, s in enumerate(buffer) if s.ext[index] == 1.0)
    assert buffer[at].t == pytest.approx(1510 / HZ) and buffer[at - 1].t == pytest.approx(1509 / HZ)


def test_a_car_put_somewhere_else_or_creeping_is_not_standing():
    creeping = [_frame(1, 10.0 + i * 0.5 / HZ, 100.0 + i / HZ, 0.5) for i in range(2000)]
    assert len(_lap(creeping)[0]._buffer) == 2000
    # the speed says nothing (0) but the car moves: never thinned out
    towed = [_frame(1, 10.0 + i * 1.0, 100.0 + i / HZ, 0.0) for i in range(2000)]
    assert len(_lap(towed)[0]._buffer) == 2000


def test_the_lap_that_begins_while_the_car_stands_has_its_own_first_sample():
    parser, _ = _lap([_frame(1, 10.0, 100.0 + i / HZ, 0.0) for i in range(1500)])
    parser._begin_anew(1)
    parser.feed(_frame(1, 10.0, 130.01, 0.0))
    assert [s.t for s in parser._buffer] == [0.0]


def _health(path, raw):
    pd.DataFrame(raw).to_parquet(path)
    return {c["key"]: c for c in file_health(path, 80.0)["checks"]}


def test_the_server_tells_standing_from_a_gap(tmp_path):
    t = np.concatenate((np.arange(0, 20, 0.02), np.arange(20, 50, 1.0), [49.98], np.arange(50, 80, 0.02)))
    speed = np.where((t >= 15) & (t < 50), 0.0, 50.0)
    dist = np.cumsum(np.append(0.0, np.diff(t) * speed[:-1]))
    raw = {"t": t, "lap_dist": dist, "speed": speed, "throttle": np.ones(len(t)), "brake": np.zeros(len(t))}
    checks = _health(tmp_path / "a.parquet", raw)
    assert checks["gaps"]["status"] == "ok" and checks["samples"]["status"] == "ok"
    assert float(time_weights(t, speed, dist).sum()) == pytest.approx(80.0, abs=0.2)
    # the same hole at speed is a gap, as before; so is one longer than the client leaves, also for a car that stands
    fast = {**raw, "speed": np.full(len(t), 50.0), "lap_dist": t * 50.0}
    assert _health(tmp_path / "b.parquet", fast)["gaps"]["status"] != "ok"
    assert not standing_steps(np.array([0.0, 5.0]), np.zeros(2)).any()
    assert float(time_weights(t, fast["speed"]).sum()) < 55.0
    assert not standing_steps(np.array([0.0, 1.0]), None).any() and time_weights(np.array([1.0])).tolist() == [1.0]


def test_the_lap_says_which_car_of_which_server_it_was():
    session = SimpleNamespace(server_public_ip=123456, server_port=54297, server_name=b"Endurance\x00", session_time_remaining=10.0, max_laps=0)
    scoring, tele = SimpleNamespace(id=17, num_pitstops=0, place=1), SimpleNamespace()
    context = lap_context(tele, scoring, session)
    assert context["slot"] == 17 and len(context["race_server"]) == 16
    from server.laps.schemas import LapContext

    assert LapContext(**context).slot == 17
    assert "123456" not in str(context) and "Endurance" not in str(context)
    other = SimpleNamespace(**{**vars(session), "server_port": 54298})
    assert race_server(other) != race_server(session)
    offline = SimpleNamespace(server_public_ip=0, server_port=0, server_name=b"")
    assert race_server(offline) is None and "slot" not in lap_context(tele, scoring, offline)
    assert race_server(SimpleNamespace()) is None and parser_module.race_server is race_server


def test_the_lap_check_judges_a_lap_with_a_standstill_as_before(client):
    """The steps are a little longer than a second (60 samples a second, kept after at least one): that was "a gap in the
    telemetry", and a lap that counts would have waited for an admin."""
    from tests.helpers.v093 import clean_lap, lap_row, register, upload_df

    step = 61 / 60
    lap = clean_lap()
    half = len(lap) // 2
    stop = float(lap["t"].iloc[half])
    found = []
    for name, every, track in (("Full", 1 / 60, "Le Mans"), ("Thin", step, "Monza")):      # two tracks: no copy of each other
        waiting = np.append(np.arange(0.0, 24.37, every), 24.38)                            # the last one before it moves is kept
        still = pd.concat([lap.iloc[[half]]] * len(waiting), ignore_index=True)
        still["t"], still["speed"] = stop + waiting, 0.0
        after = lap.iloc[half:].copy()
        after["t"] += 24.4
        whole = pd.concat([lap.iloc[:half], still, after], ignore_index=True)
        answer = upload_df(client, register(client, name), whole, lap_time=90.0 + 24.4, driven=False, track=track)
        verdict = lap_row(answer["lap_id"]).validation
        found.append(({f["code"] for f in verdict["findings"]}, verdict["status"]))
    assert found[0] == found[1] and not {"coverage_gap", "low_frame_rate"} & found[1][0], found


def test_the_lap_check_still_sees_a_real_gap():
    from server.laps.lap_decision import _quality

    t = np.concatenate((np.arange(0, 20, 0.02), np.arange(21.5, 40, 0.02)))
    for speed in (np.full(len(t), 50.0), np.where(t < 20, 0.0, 50.0), None):
        codes = [f.code for f in _quality(t, t * 50.0, speed, {})]
        assert "coverage_gap" in codes
    # an hour of standing says nothing about the frame rate while driving
    t = np.concatenate((np.arange(0, 3600, 61 / 60), np.arange(3600, 3690, 0.02)))
    speed = np.where(t < 3600, 0.0, 50.0)
    quality = {}
    assert _quality(t, np.maximum(t - 3600, 0) * 50.0, speed, quality) == [] and quality["frame_rate_hz"] > 45
