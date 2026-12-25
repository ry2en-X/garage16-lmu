"""V1.1 A1: no lap disappears without a word. Drives through the REAL parser (and recorder): every driven lap number
is a saved lap or a line with the reason; the measured time is the true time from line to line."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from client.telemetry import lap_clock as lc
from client.telemetry.parser import LapParser
from client.telemetry.recorder import LapRecorder
from tests.helpers.lmu_session import LENGTH, Drive


def _whole(drive, **kw):
    return drive.drive(LENGTH, **kw)


def test_every_driven_lap_number_is_saved_or_named(tmp_path):
    d = Drive(dist=150.0)
    d.in_pits = True
    d.stand(2.0)
    d.drive(200, 16.0)
    d.in_pits = False
    d.drive(LENGTH - 350, timed=False)             # 1: out lap from the garage, no time
    _whole(d)                                      # 2: a normal lap
    _whole(d, timed=False)                         # 3: LMU gives no time
    d.flag = 1
    _whole(d, speed=55.0, timed=False)             # 4: not counted, no time
    d.flag = 2
    d.drive(LENGTH - 300)                          # 5: in lap with a stop, the box lies before the line
    d.in_pits = True
    d.drive(200, 16.0).stand(20.0).drive(200, 16.0, timed=False)      # over the line in the pit lane: 5 ends without a time
    d.in_pits = False
    d.drive(LENGTH - 100)                          # 6: out lap over the line, LMU gives a time
    d.drive(1500)                                  # 7: 1.5 km, then back to the garage and out again
    d.to_garage(150.0).drive(100, 16.0)
    d.in_pits = False
    d.drive(LENGTH - 250, timed=False)
    _whole(d)                                      # 8
    d.drive(800)                                   # 9: the client gets nothing for three lines
    d.drive(3 * LENGTH, frames=False)
    d.drive(LENGTH - 800)                          # 12: joined in mid-lap ...
    _whole(d)                                      # 13
    d.drive(700)                                   # 14: the session is restarted
    last = d.lap
    d.lap, d.et, d.dist, d.last_time, d.seen_dist, d.crossings = 1, 5.0, 0.0, 0.0, 0.0, {}
    first_run, saved_first, gaps_first = set(d.driven), d.numbers(), list(d.gaps)
    d.driven = set()
    _whole(d, timed=False).drive(500)
    d.parser.reset(lc.GAP_LMU_CLOSED)              # 2: LMU is closed
    d.gaps += d.parser.take_gaps()

    named = set()
    for gap in gaps_first + d.gaps[len(gaps_first):]:
        named |= set(range(gap.args[0], gap.args[1] + 1)) if gap.reason == lc.GAP_SKIPPED_RANGE else {gap.lap_number}
    assert last == 14 and first_run == set(range(1, 15))
    assert first_run <= set(saved_first) | named, (saved_first, [str(g) for g in d.gaps])
    assert {2, 3, 4, 5, 6, 8, 13} <= set(saved_first)
    reasons = {(g.lap_number, g.reason) for g in d.gaps}
    assert {(1, lc.GAP_NO_START), (7, lc.GAP_GARAGE), (9, lc.GAP_JUMP), (10, lc.GAP_SKIPPED_RANGE), (14, lc.GAP_SESSION), (2, lc.GAP_LMU_CLOSED)} <= reasons, reasons

    recorder = LapRecorder(str(tmp_path))
    paths = [recorder.save(lap) for lap in d.laps]
    assert all(paths), "what the parser returns can be saved"
    for lap, path in zip(d.laps, paths):
        meta = json.loads(path.read_text(encoding="utf-8"))
        assert meta["lap_time"] > 0
        if lap.lap_time_source == lc.MEASURED:
            assert meta["lap_time_source"] == "measured" and meta["is_valid"] is False and "no_lap_time" in meta["lap_report"]["reasons"]
        else:
            assert "lap_time_source" not in meta
    assert [lap.lap_number for lap in d.laps if lap.lap_time_source == lc.MEASURED][:3] == [3, 4, 5]


@pytest.mark.parametrize("hz", [20.0, 60.0])
@pytest.mark.parametrize("speed", [38.0, 71.0])
def test_the_measured_time_is_the_true_time(hz, speed):
    d = Drive(hz=hz)
    _whole(d)
    _whole(d, speed=speed, timed=False)
    _whole(d, speed=speed)
    d.drive(500)
    by_number = {lap.lap_number: lap for lap in d.laps}
    assert by_number[2].lap_time_source == "measured" and by_number[3].lap_time_source == "lmu"
    assert by_number[2].lap_time == pytest.approx(d.true_time(2), abs=1.0 / hz)
    assert by_number[3].lap_time == pytest.approx(d.true_time(3), abs=1e-6), "LMU's own time is never replaced"
    assert by_number[2].sector_times == [0.0, 0.0, 0.0] and not by_number[2].is_valid


def test_a_stop_in_the_pits_is_part_of_the_measured_time():
    d = Drive()
    _whole(d)
    d.drive(LENGTH - 200)
    d.in_pits = True
    d.drive(100, 16.0).stand(30.0).drive(150, 16.0, timed=False)
    d.drive(500)
    lap = next(lap for lap in d.laps if lap.lap_number == 2)
    assert lap.lap_time == pytest.approx(d.true_time(2), abs=0.02) and lap.lap_time > 100
    assert {"no_lap_time", "pit_lane"} <= set(lap.lap_report["reasons"])


def test_a_grid_before_the_line_is_not_part_of_the_measured_lap():
    d = Drive(dist=LENGTH - 120.0)
    d.stand(5.0)
    d.crossings = {}
    d.drive(120.0 + 40.0)                          # over the line: here LMU keeps lap 1
    d.lap = 1
    # LMU's counter as seen in a race: lap 1 from the grid to the second crossing
    d2 = Drive(dist=LENGTH - 120.0)
    d2.stand(5.0)
    crossing = d2.et + 120.0 / 50.0
    while d2.dist < LENGTH - 1e-6:
        d2.dist += 50.0 * d2.step
        d2.et += d2.step
        if d2.dist < LENGTH:
            d2.frame(50.0)
    d2.dist -= LENGTH
    d2.frame(50.0)
    d2.drive(LENGTH - d2.dist + 1.0, timed=False).drive(500)
    lap = d2.laps[0]
    assert lap.lap_number == 1 and lap.lap_time_source == "measured"
    assert lap.lap_time == pytest.approx(d2.crossings[2] - crossing, abs=0.03)
    assert lap.samples[0].t == 0 and lap.samples[0].lap_dist < 60


def test_the_same_lap_number_in_the_next_session_does_not_mix_two_sessions():
    d = Drive(session=5)
    d.drive(2500)
    d.session.session, d.et, d.dist, d.seen_dist, d.last_time = 10, 3.0, 0.0, 0.0, 0.0
    d.crossings = {}
    _whole(d, timed=False).drive(400)
    assert d.gap_reasons() == {1: lc.GAP_SESSION}
    assert d.numbers() == [1] and d.laps[0].session_type == 10
    assert max(s.t for s in d.laps[0].samples) < LENGTH / 50 + 2


def test_a_finished_lap_still_held_is_not_lost_with_the_session():
    d = Drive()
    _whole(d)
    _whole(d, timed=False).drive(100)              # 2 s after the line: lap 2 is still held
    assert d.numbers() == [1]
    d.session.session, d.et, d.dist, d.lap = 11, 1.0, 0.0, 1
    d.drive(300)
    assert d.numbers() == [1, 2] and d.laps[1].lap_time_source == "measured"


def test_lap_number_jumps_name_the_running_lap_and_the_skipped_ones():
    d = Drive()
    _whole(d).drive(900)
    d.lap = 4
    d.drive(300)
    assert [str(g) for g in d.gaps] == ["Lap 2 not saved: LMU's lap counter jumped from 2 to 4.",
                                        "Lap 3 not recorded: LMU's lap counter passed it without any data."]
    d.lap = 1
    d.drive(20)
    assert d.gaps[-1].reason == lc.GAP_SESSION and d.gaps[-1].lap_number == 4


def test_a_jump_right_after_the_line_names_the_finished_lap():
    d = Drive(dist=5.0)
    d.drive(LENGTH - 7).drive(4)                   # LMU refreshes the lap distance some frames later
    assert d.parser._awaiting_lap_dist_reset
    d.lap = 7
    d.drive(10)
    assert d.gap_reasons()[1] == lc.GAP_JUMP


def test_a_car_that_only_stood_there_is_no_lap():
    d = Drive(dist=100.0)
    d.stand(5.0)
    d.parser.reset(lc.GAP_LMU_CLOSED)
    assert d.parser.take_gaps() == []


def test_too_short_and_no_samples():
    d = Drive()
    _whole(d).drive(1200)
    d.lap += 1                                     # LMU counts on although the car is in the middle of the lap
    d.last_time = -1.0
    d.drive(LENGTH - 1200)
    gap = next(g for g in d.gaps if g.lap_number == 2)
    assert gap.reason == lc.GAP_SHORT and gap.args == (2, "1.2", "4.0")
    assert lc.measure([], lc.LapSpan(end=0)).gap == lc.GAP_NO_DATA


def test_without_a_track_length_the_way_driven_decides():
    d = Drive()
    del d.session.lap_dist
    _whole(d)
    _whole(d, timed=False).drive(500)
    assert d.laps[1].lap_time == pytest.approx(d.true_time(2), abs=0.02)


def test_the_measured_time_agrees_with_the_servers_clock():
    """server/laps/lap_trace.py lap_clock reads the same file: no lap_time_mismatch for an honest client."""
    from server.laps.lap_trace import lap_clock

    d = Drive()
    _whole(d)
    _whole(d, speed=63.0, timed=False).drive(500)
    lap = d.laps[1]
    frame = LapRecorder._build_dataframe(lap)
    clock = lap_clock({name: frame[name].to_numpy() for name in ("t", "lap_dist", "speed")}, lap.tail_samples)
    assert clock.difference(lap.lap_time) == pytest.approx(0.0, abs=0.001)


def test_game_version_is_part_of_the_lap(tmp_path):
    parser = LapParser()
    parser.game_version = 1410
    d = Drive(parser)
    _whole(d).drive(500)
    meta = json.loads(LapRecorder(str(tmp_path)).save(d.laps[0]).read_text(encoding="utf-8"))
    assert meta["game_version"] == 1410
    for unknown in (None, 0, -1):                  # a value the server refuses must not cost the lap
        d.laps[0].game_version = unknown
        assert "game_version" not in json.loads(LapRecorder(str(tmp_path)).save(d.laps[0]).read_text(encoding="utf-8"))


def test_the_telemetry_loop_tells_the_window(tmp_path, monkeypatch):
    """client/main.py: a gap becomes a line in the activity list, a measured lap is marked, the version is read."""
    import client.main as main

    class Stop(BaseException):
        pass

    frames = []

    class Collect(LapParser):
        def feed(self, frame):
            frames.append(frame)
            return None
    d = Drive(Collect(), dist=300.0)
    d.drive(LENGTH - 300, timed=False)
    parser = LapParser()
    replay = Drive(parser, dist=300.0)
    updates = []

    class Reader:
        reads, still, alive, has_car = 0, False, True, True

        def open(self):
            pass

        def close(self):
            pass

        def game_version(self):
            return 1410

        def read_vehicle_catalog(self):
            return []

        def stream(self, **_kw):
            real, taken = parser.feed, []
            parser.feed = lambda frame: taken.append(frame)          # the drive only makes frames here
            replay.driven_frames = taken

            def play():
                for part in (lambda: replay.drive(LENGTH - 300, timed=False), lambda: replay.drive(LENGTH, timed=False), lambda: replay.drive(600)):
                    part()
            snapshots = _record(play, replay)
            parser.feed = real
            yield from snapshots
            raise Stop

        def read_stats(self):
            return {"reads": 0, "torn": 0, "torn_percent": 0}
    monkeypatch.setattr(main, "LapParser", lambda: parser)
    monkeypatch.setattr(main.atexit, "register", lambda *a, **k: None)
    with pytest.raises(Stop):
        main.telemetry_loop(SimpleNamespace(push=updates.append), LapRecorder(str(tmp_path)), reader=Reader())
    for _ in range(100):
        laps = [u for u in updates if u.lap]
        if laps:
            break
        main.time.sleep(0.05)
    assert parser.game_version == 1410
    gaps = [u for u in updates if u.log_kind == "warn"]
    assert [g.log_args[0] for g in gaps] == [1] and gaps[0].log_line == lc.GAP_TEXTS[lc.GAP_NO_START]
    assert laps[0].lap.lap_number == 2 and laps[0].lap.measured and "measured" in laps[0].log_line


def _record(play, drive):
    """The frames of a drive as independent copies (the drive reuses one telemetry struct)."""
    from client.lmu.structs import TelemInfoV01
    from client.telemetry.reader import Frame

    out, feed = [], drive.parser.feed

    def keep(frame):
        out.append(Frame(telemetry=TelemInfoV01.from_buffer_copy(frame.telemetry), scoring=frame.scoring, session=frame.session))
    drive.parser.feed = keep
    play()
    drive.parser.feed = feed
    return out
