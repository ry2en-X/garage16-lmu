"""V1.0.6 WP-11d (Prüfung B9, B18, B19): the debug recording of one lap is never used up by a lap that cannot answer the
question, its summary is exact, and it names no livery."""

from __future__ import annotations

import json

import pytest

from client.telemetry import debug_recording as dr
from tests.client.test_v106_wp8_debug_recording import _drive, _frame, _read, _recording


def frame(lap, mono, *, session=10, in_pits=False, last=0.0, s1=0.0, s2=0.0, start=None, track=b"Circuit de la Sarthe", flag=2):
    f = _frame(lap=lap, last=last, s1=s1, s2=s2, et=100 + mono, track=track)
    f.session.session = session
    f.scoring.in_pits = in_pits
    f.scoring.count_lap_flag = flag
    if start is not None:
        f.telemetry.lap_start_et = f.scoring.lap_start_et = start
    return (mono, f)


def run(start_mono, seconds, lap, hz=20, **kw):
    return [frame(lap, start_mono + i / hz, **kw) for i in range(int(seconds * hz))]


def laps(t0, numbers, *, final=10.123, in_pits=(), s1=0.0, s2=0.0, session=10, flag=2, lap_seconds=10.0, tail=8.0, last=None):
    """Consecutive laps `numbers`, each `lap_seconds` long (the last one only `tail` seconds): the time of the lap before
    shows from every line on (`last` instead of `final` to give another value), lap_start_et is the real start."""
    out, t = [], t0
    for index, number in enumerate(numbers):
        seconds = tail if index == len(numbers) - 1 else lap_seconds
        time_shown = 0.0 if index == 0 else (final if last is None else last)
        out += run(t, seconds, number, session=session, in_pits=number in in_pits, last=time_shown, start=100 + t,
                   s1=s1 if index else 0.0, s2=s2 if index else 0.0, flag=flag)
        t += seconds
    return out


def one_lap(first_lap, t0, **kw):
    """The lap before, the lap to record, and the start of the next: the usual three."""
    return laps(t0, [first_lap, first_lap + 1, first_lap + 2], **kw)


def test_the_switch_before_a_session_change_is_not_used_up_by_the_run_out_lap(tmp_path):
    """The reported case: switch on in practice, then qualifying starts — the lap number goes 12 -> 0 (-> 1), and that is no lap."""
    rec, saved = _recording(tmp_path)
    frames = run(0, 6, 12, session=1) + run(6, 40, 0, session=5, in_pits=True, last=-1.0)       # a new session at lap 0, in the pits
    _drive(rec, frames)
    assert rec.state == dr.ARMED and rec.armed and rec.last_file is None, "armed, and lap 0 is no lap"
    # the out lap (1) is recorded for a while, then the line, then it is judged and thrown away; the next lap is the one
    more = laps(46, [1, 2, 3, 4, 5], session=5, in_pits=(1,), final=208.0, s1=60.0, s2=80.0, tail=8.0)
    rec._armed, rec.state = True, dr.ARMED
    for mono, f in more:
        snap = dr.snapshot(f); snap["mono"] = mono; rec._handle(snap)
    assert saved == {"debug_recording": False} and rec.state == dr.DONE, "only the flying lap used the try"
    summary = _read(rec.last_file)[-1]
    assert summary["last_lap_time_after_line"] == 208.0 and summary["complete"] is True and summary["lap_number_recorded"] == 3
    assert len(list((tmp_path / "_debug").glob("*"))) == 1, "one file, none of the out lap"


def test_a_lap_without_a_lap_time_does_not_use_the_one_try_up(tmp_path):
    rec, saved = _recording(tmp_path)
    _drive(rec, one_lap(3, 0, last=-1.0))                       # LMU gives -1 as the time
    assert rec.state == dr.ARMED and rec.armed and saved == {}
    assert not list((tmp_path / "_debug").glob("*")), "the file of the useless lap is deleted"
    _drive_on(rec, laps(100, [5, 6, 7], final=10.123))
    assert rec.state == dr.DONE and _read(rec.last_file)[-1]["last_lap_time_after_line"] == 10.123


def test_a_lap_with_pit_lane_in_it_does_not_use_the_one_try_up(tmp_path):
    rec, saved = _recording(tmp_path)
    _drive(rec, one_lap(3, 0, in_pits=(4,)))
    assert rec.state == dr.ARMED and rec.armed and saved == {} and not list((tmp_path / "_debug").glob("*"))
    _drive_on(rec, laps(100, [6, 7, 8]))
    assert rec.state == dr.DONE


def _drive_on(rec, frames):
    """Another stretch of the same drive: the recording is NOT put back to "armed" as _drive does."""
    for mono, f in frames:
        snap = dr.snapshot(f)
        snap["mono"] = mono
        rec._handle(snap)


def test_the_lap_number_going_back_while_recording_starts_the_waiting_again(tmp_path):
    rec, saved = _recording(tmp_path)
    _drive(rec, run(0, 3, 5) + run(3, 4, 6))
    assert rec.state == dr.RECORDING
    _drive_on(rec, run(7, 4, 0))                                # a restart of the session in the middle of lap 6
    assert rec.state == dr.ARMED and rec.armed and not list((tmp_path / "_debug").glob("*")) and saved == {}


def test_after_a_track_change_the_waiting_starts_again_and_the_next_lap_is_recorded(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, run(0, 5, 9, track=b"Spa") + run(5, 4, 1, track=b"Le Mans"))
    assert rec.state == dr.ARMED and rec._first_lap == 1
    _drive_on(rec, laps(9, [1, 2, 3]))
    assert rec.state == dr.DONE


def test_decimals_of_a_whole_number_is_zero():
    assert dr.decimals(208.0) == 0 and dr.decimals(208.5) == 1 and dr.decimals(208.412) == 3
    assert dr.decimals(1e-9) == 6 and dr.decimals(None) == 0 and dr.decimals(float("inf")) == 0


def test_a_missing_sector_does_not_turn_whole_seconds_into_no(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, one_lap(3, 0, final=208.0, s1=0.0, s2=0.0))
    summary = _read(rec.last_file)[-1]
    assert summary["last_lap_time_is_whole_seconds"] is True and summary["all_timing_values_whole_seconds"] is True
    assert summary["decimals_of_last_lap_time"] == 0
    rec2, _ = _recording(tmp_path / "again")
    _drive(rec2, one_lap(3, 0, final=208.412, s1=0.0, s2=0.0))
    assert _read(rec2.last_file)[-1]["all_timing_values_whole_seconds"] is False


def test_the_clock_before_the_line_is_the_last_frame_not_a_half_second_old_row(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, one_lap(3, 0, final=10.123))
    lines = _read(rec.last_file)
    rows, summary = lines[1:-1], lines[-1]
    end = next(i for i, row in enumerate(rows) if row["reason"] == "end")
    gap = rows[end]["t"] - rows[end - 1]["t"]
    assert gap <= 0.06, f"the row before the line is the frame before it ({gap} s), not older"
    assert {row["reason"] for row in rows[end - 40:end]} == {"dense"}, "the last seconds are written frame by frame"
    assert summary["own_clock"]["time_into_lap_before_line"] == 5.0          # the fixture's constant, from that row


def test_the_summary_has_the_lap_time_from_the_two_lap_starts_and_whether_lmu_counts_it(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, one_lap(3, 0, final=10.0))
    summary = _read(rec.last_file)[-1]
    assert summary["lap_time_from_the_two_lap_start_et"] == pytest.approx(10.0, abs=1e-6)
    assert summary["lap_time_from_the_two_lap_start_et_minus_last_lap_time"] == pytest.approx(0.0, abs=1e-6)
    assert summary["lap_valid_by_lmu"] is True and summary["count_lap_flag_before_line"] == 2
    rec2, _ = _recording(tmp_path / "invalid")
    _drive(rec2, one_lap(3, 0, final=10.0, flag=0))
    summary2 = _read(rec2.last_file)[-1]
    assert summary2["lap_valid_by_lmu"] is False and rec2.state == dr.DONE, "an invalid lap with a time still answers the question"


def test_the_livery_name_is_not_written(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, one_lap(3, 0))
    raw = rec.last_file.read_text(encoding="utf-8")
    assert "Ferrari AF Corse" not in raw and "vehicle_name" not in raw
    header = json.loads(raw.splitlines()[0])
    assert header["vehicle_model"] == "Ferrari 499P" and header["vehicle_class"] == "Hypercar"


def test_the_logger_name_carries_no_domain():
    assert "garage16.de" not in dr.logger.name
