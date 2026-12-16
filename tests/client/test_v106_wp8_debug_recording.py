"""V1.0.6 WP-8: the debug recording of one lap (client/telemetry/debug_recording.py)."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

from client.telemetry import debug_recording as dr


def _frame(lap=3, last=0.0, s1=0.0, s2=0.0, et=100.0, dist=0.0, track=b"Circuit de la Sarthe", name=b"Someone Else", player=b"Michael"):
    tele = SimpleNamespace(elapsed_time=et, lap_number=lap, lap_start_et=lap * 100.0, delta_time=0.016, current_sector=0,
                           vehicle_name=b"Ferrari AF Corse #50", vehicle_model=b"Ferrari 499P")
    scoring = SimpleNamespace(last_lap_time=last, last_sector1=s1, last_sector2=s2, cur_sector1=0.0, cur_sector2=0.0, best_lap_time=-1.0,
                              best_sector1=-1.0, best_sector2=-1.0, best_lap_sector1=-1.0, best_lap_sector2=-1.0, lap_start_et=lap * 100.0,
                              lap_dist=dist, time_into_lap=5.0, estimated_lap_time=-1.0, total_laps=lap - 1, sector=0, finish_status=0,
                              in_pits=False, count_lap_flag=2, place=1, driver_name=name, vehicle_class=b"Hypercar")
    session = SimpleNamespace(current_et=et, end_et=3600.0, session=10, game_phase=5, lap_dist=13626.0, track_name=track,
                              player_name=player, plr_file_name=b"Michael.JSON", server_name=b"my server")
    return SimpleNamespace(telemetry=tele, scoring=scoring, session=session)


def _recording(tmp_path):
    saved = {}
    rec = dr.DebugRecording(tmp_path / "_debug", "1.0.6", game_version=lambda: 1234,
                            read_setting=lambda key, default: saved.get(key, default), write_setting=lambda key, value: saved.update({key: value}))
    return rec, saved


def _drive(rec, frames):
    """The writer thread's own step, one snapshot at a time, so that time is ours."""
    rec._armed = True
    rec.state = dr.ARMED
    for mono, frame in frames:
        snap = dr.snapshot(frame)
        snap["mono"] = mono
        rec._handle(snap)


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _one_lap(whole: bool):
    final = 208.0 if whole else 208.412
    frames = [(t / 10, _frame(lap=3, et=100 + t / 10, dist=t * 10)) for t in range(0, 30)]        # pre-roll, lap 3
    frames += [(3 + t / 10, _frame(lap=4, et=103 + t / 10, last=0.0)) for t in range(0, 40)]        # lap 4 starts: the line
    frames += [(7 + t, _frame(lap=4, et=107 + t, dist=100 * t)) for t in range(0, 200)]             # the lap itself, 1 row/s
    frames += [(207 + t / 60, _frame(lap=5, et=307 + t / 60, last=final, s1=60.0 if whole else 59.987, s2=80.0 if whole else 79.5))
               for t in range(0, 600)]                                                               # the next line and 10 s after
    return frames


def test_one_lap_is_written_with_raw_values_and_a_summary_and_switches_itself_off(tmp_path):
    rec, saved = _recording(tmp_path)
    _drive(rec, _one_lap(whole=True))
    state, path = rec.status()
    assert state == dr.DONE and path is not None and path.suffix == ".jsonl" and not rec.armed and saved == {"debug_recording": False}
    lines = _read(path)
    header, rows, summary = lines[0], lines[1:-1], lines[-1]
    assert header["format"] == dr.FORMAT and header["client_version"] == "1.0.6" and header["lmu_game_version"] == 1234
    assert header["track_name"] == "Circuit de la Sarthe" and header["vehicle_model"] == "Ferrari 499P" and header["session_type"] == 10
    assert {r["reason"] for r in rows} >= {"pre", "start", "dense", "tick", "end"}
    assert summary["type"] == "summary" and summary["complete"] is True and summary["last_lap_time_is_whole_seconds"] is True
    assert summary["all_timing_values_whole_seconds"] is True and summary["last_lap_time_after_line"] == 208.0
    assert summary["values_of_last_lap_time_after_line"][0]["last_lap_time"] == 208.0
    assert len(rows) < 1500, "not every frame of the whole lap"


def test_milliseconds_are_kept_exactly_and_reported_as_such(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, _one_lap(whole=False))
    lines = _read(rec.last_file)
    summary = lines[-1]
    assert summary["last_lap_time_after_line"] == 208.412 and summary["last_lap_time_is_whole_seconds"] is False
    assert summary["decimals_of_last_lap_time"] == 3 and summary["all_timing_values_whole_seconds"] is False
    raw = rec.last_file.read_text(encoding="utf-8")
    assert "208.412" in raw and "59.987" in raw, "full precision, no rounding"


def test_nothing_that_names_a_person_or_a_login_is_written(tmp_path):
    rec, _ = _recording(tmp_path)
    _drive(rec, _one_lap(whole=True))
    raw = rec.last_file.read_text(encoding="utf-8")
    for secret in ("Someone Else", "Michael", "my server", "Michael.JSON", "@", "token", "secret", "password"):
        assert secret.lower() not in raw.lower().replace('"privacy"', "").replace("no driver, player, profile or server name, no e-mail address, no token, no other car", ""), secret


def test_a_change_of_track_during_the_lap_throws_the_unfinished_file_away(tmp_path):
    rec, _ = _recording(tmp_path)
    frames = [(t / 10, _frame(lap=3, et=100 + t / 10)) for t in range(30)] + [(3 + t / 10, _frame(lap=4, et=103 + t / 10)) for t in range(20)]
    frames += [(5 + t / 10, _frame(lap=4, track=b"Spa")) for t in range(5)]
    _drive(rec, frames)
    assert rec.state == dr.ARMED and not list((tmp_path / "_debug").glob("*")), "no half file is left"


def test_the_file_has_a_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(dr, "MAX_BYTES", 4000)
    rec, _ = _recording(tmp_path)
    _drive(rec, _one_lap(whole=True))
    lines = _read(rec.last_file)
    assert lines[-1]["truncated"] is True and rec.last_file.stat().st_size < 4000 + 3000


def test_the_switch_is_remembered_and_off_by_default(tmp_path):
    rec, saved = _recording(tmp_path)
    assert not rec.armed and rec.state == dr.OFF
    rec.arm()
    assert rec.armed and saved["debug_recording"] is True
    rec.disarm()
    assert not rec.armed and saved["debug_recording"] is False and rec.state == dr.OFF
    rec.close()
    again = dr.DebugRecording(tmp_path, read_setting=lambda key, default: True, write_setting=lambda *a: None)
    assert again.armed, "armed before the restart: still armed"
    again.close()


def test_feeding_costs_the_loop_nothing_while_off_and_never_blocks_when_full(tmp_path):
    rec, _ = _recording(tmp_path)
    rec.feed(_frame())
    assert rec._queue.qsize() == 0, "off: nothing is even copied"
    rec._armed = True
    rec._queue = __import__("queue").Queue(maxsize=2)
    for _ in range(5):
        rec.feed(_frame())
    assert rec._queue.qsize() == 2 and rec.dropped == 3, "full: dropped, not waited for"
    rec.feed(SimpleNamespace())                     # a broken frame is swallowed
    rec._armed = False


def test_the_writer_thread_records_a_lap_from_real_frames(tmp_path, monkeypatch):
    monkeypatch.setattr(dr, "AFTER_END_SECONDS", 0.3)
    monkeypatch.setattr(dr, "DENSE_SECONDS", 0.1)
    monkeypatch.setattr(dr, "TICK_SECONDS", 0.05)
    rec, saved = _recording(tmp_path)
    rec.arm()
    start = time.monotonic()
    for step in range(60):
        lap = 3 if step < 10 else 4 if step < 35 else 5
        rec.feed(_frame(lap=lap, last=208.0 if lap == 5 else 0.0))
        time.sleep(0.01)
    deadline = time.time() + 5
    while rec.state != dr.DONE and time.time() < deadline:
        rec.feed(_frame(lap=5, last=208.0))
        time.sleep(0.01)
    rec.close()
    assert rec.state == dr.DONE and rec.last_file.exists() and saved["debug_recording"] is False
    assert _read(rec.last_file)[-1]["last_lap_time_is_whole_seconds"] is True and time.monotonic() - start < 6
