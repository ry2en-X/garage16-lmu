"""V1.0.7: a lap that cannot be saved is said in the window; a file is read back after writing; without a server a round
of uploads ends at once and the next one waits longer."""

from __future__ import annotations

import errno
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

from client.telemetry import async_saver, recorder as recorder_module
from client.telemetry.async_saver import AsyncLapSaver
from client.telemetry.recorder import LapFileDamaged, LapRecorder, verify_lap_file
from client.uploader import uploader as uploader_module
from client.uploader.uploader import pause_after
from tests.client.test_recorder import _sample_lap
from tests.client.test_uploader_retry import _make_fake_lap, _make_uploader


# ------------------------------------------------------------------ saving

def test_a_file_is_read_back_and_a_cut_one_is_not_kept(tmp_path, monkeypatch):
    recorder = LapRecorder(str(tmp_path))
    meta = recorder.save(_sample_lap())
    good = meta.parent / json.loads(meta.read_text())["telemetry_file"]
    rows = json.loads(meta.read_text())["sample_count"]
    verify_lap_file(good, rows, ["speed"])
    with pytest.raises(LapFileDamaged, match="samples"):
        verify_lap_file(good, rows + 1, [])
    with pytest.raises(LapFileDamaged, match="nothing_like_it"):
        verify_lap_file(good, rows, ["nothing_like_it"])
    cut = tmp_path / "cut.parquet"
    cut.write_bytes(good.read_bytes()[:-20])
    with pytest.raises(LapFileDamaged, match="cannot be read back"):
        verify_lap_file(cut, rows, [])
    before = set(tmp_path.rglob("*.*"))

    def damaged(*_a):
        raise LapFileDamaged("x")
    monkeypatch.setattr(recorder_module, "verify_lap_file", damaged)
    with pytest.raises(OSError):
        recorder.save(_sample_lap())
    assert set(tmp_path.rglob("*.*")) == before, "no half lap stays behind"


def test_a_full_drive_leaves_no_rest_and_free_space_is_known(tmp_path, monkeypatch):
    recorder = LapRecorder(str(tmp_path))
    assert recorder.free_bytes() > 0

    def full(*_a):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(recorder_module.os, "replace", full)
    with pytest.raises(OSError):
        recorder.save(_sample_lap())
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
    monkeypatch.setattr(recorder_module.shutil, "disk_usage", full)
    assert recorder.free_bytes() is None


def _save(monkeypatch, answers, on_failed="collect"):
    monkeypatch.setattr(async_saver, "RETRY_AFTER_S", 0)
    calls, failed, saved = iter(answers), [], []

    def save(_lap):
        answer = next(calls)
        if isinstance(answer, Exception):
            raise answer
        return answer
    saver = AsyncLapSaver(SimpleNamespace(save=save), on_saved=lambda lap, path: saved.append(path),
                          on_failed=(lambda lap, exc: failed.append(exc)) if on_failed == "collect" else on_failed)
    saver.submit(SimpleNamespace(lap_number=1))
    assert saver.flush(5)
    saver.close()
    return saved, failed


def test_a_busy_file_is_tried_again_and_a_lost_lap_is_told(monkeypatch):
    assert _save(monkeypatch, [PermissionError("scanner"), "a.json"]) == (["a.json"], [])
    saved, failed = _save(monkeypatch, [OSError("1"), OSError("2"), OSError("3")])
    assert saved == [None] and [str(e) for e in failed] == ["3"]
    saved, failed = _save(monkeypatch, [ValueError("odd lap")])
    assert len(failed) == 1, "an error that is no file problem is not tried again"

    def broken(*_a):
        raise RuntimeError
    assert _save(monkeypatch, [ValueError("x")], on_failed=broken)[0] == [None]


def test_the_window_says_that_a_lap_was_lost_and_why(tmp_path, monkeypatch):
    import client.main as main

    hooks = {}
    monkeypatch.setattr(main, "AsyncLapSaver", lambda recorder, **kw: hooks.update(kw) or SimpleNamespace(submit=lambda lap: None, flush=lambda t: True))
    monkeypatch.setattr(main.atexit, "register", lambda *a: None)

    class Stop(BaseException):
        pass

    class Reader:
        def open(self): raise Stop

    monkeypatch.setattr(main, "LMUSharedMemoryReader", Reader)
    updates, free = [], [10**12]
    with pytest.raises(Stop):
        main.telemetry_loop(SimpleNamespace(push=updates.append), SimpleNamespace(data_dir=tmp_path, free_bytes=lambda: free[0]))
    lap = SimpleNamespace(lap_number=4, lap_time=90.0, is_valid=True, sector_times=[30, 30, 30], lap_report=None)
    hooks["on_failed"](lap, PermissionError("x"))
    hooks["on_failed"](lap, OSError(errno.ENOSPC, "full"))
    free[0] = 1000
    hooks["on_failed"](lap, OSError("x"))
    texts = [u.notices[0].text for u in updates]
    assert texts == [main.SAVE_FAILED, main.SAVE_FAILED_FULL, main.SAVE_FAILED_FULL]
    assert updates[0].notices[0].action == "log" and updates[0].log_kind == "error"
    updates.clear()
    hooks["on_saved"](lap, tmp_path / "lap_1.json")
    assert updates[0].notices == () and updates[0].notice_group == "save", "the next lap was saved: the hint goes"
    assert updates[1].lap is not None
    updates.clear()
    hooks["on_saved"](lap, tmp_path / "lap_2.json")
    assert len(updates) == 1


# ------------------------------------------------------------------ uploads without a server

class _Clock:
    def __init__(self): self.now = 1000.0
    def monotonic(self): return self.now
    def time(self): return self.now
    def sleep(self, seconds): self.now += seconds


@pytest.fixture
def three_laps(tmp_path, monkeypatch):
    for name in "abc":
        (tmp_path / name).mkdir()
        lap = _make_fake_lap(tmp_path / name)
        lap.rename(lap.with_name(f"lap_{name}.json"))
    clock = _Clock()
    monkeypatch.setattr(uploader_module, "time", clock)
    monkeypatch.setattr(uploader_module.random, "random", lambda: 1.0)
    uploader = _make_uploader(tmp_path)
    return uploader, clock


def _post(**kw):
    return patch("client.uploader.uploader.requests.post", **kw)


def test_no_answer_ends_the_round_at_the_first_lap_and_waits_longer_each_time(three_laps, monkeypatch):
    uploader, clock = three_laps
    waits = []
    with _post(side_effect=requests.ConnectionError("down")) as post:
        for _ in range(7):
            started = clock.now
            assert uploader.run_once() == 0
            assert clock.now - started <= 5, "was 45 seconds per lap"
            waits.append(round(uploader._paused_until - clock.now))
            tries = post.call_count
            assert uploader.run_once() == 0 and post.call_count == tries, "not before the pause is over"
            clock.now = uploader._paused_until
    assert waits == [15, 30, 60, 120, 240, 300, 300]
    assert post.call_count == 7 * 2 and uploader.unreachable and uploader.waiting == 3
    uploader._pause()
    uploader.try_now()
    with _post(return_value=MagicMock(status_code=200, text="ok")):
        assert uploader.run_once() == 3


def test_the_pause_differs_from_client_to_client():
    assert pause_after(1, lambda: 0.0) == 7.5 and pause_after(1, lambda: 1.0) == 15 and pause_after(50, lambda: 1.0) == 300


@pytest.mark.parametrize("status, headers, pause", [(503, {}, 15), (522, {"Retry-After": "soon"}, 15), (429, {"Retry-After": "120"}, 120)])
def test_a_busy_server_stops_the_round_and_its_own_wish_counts(three_laps, status, headers, pause):
    uploader, clock = three_laps
    with _post(return_value=MagicMock(status_code=status, text="", headers=headers)) as post:
        uploader.run_once()
    assert post.call_count == uploader_module.MAX_RETRIES and round(uploader._paused_until - clock.now) == pause


def test_one_lap_the_server_stumbles_over_does_not_hold_up_the_others(three_laps):
    uploader, clock = three_laps
    answers = [500] * uploader_module.MAX_RETRIES + [200, 200]
    with _post(side_effect=[MagicMock(status_code=code, text="", headers={}) for code in answers]) as post:
        assert uploader.run_once() == 2 and uploader.waiting == 1
        assert uploader.run_once() == 0 and post.call_count == len(answers), "the odd one has a pause of its own"
    clock.now += 16
    with _post(return_value=MagicMock(status_code=200, text="ok")):
        assert uploader.run_once() == 1 and uploader._lap_pauses == {}


def test_the_laps_go_up_at_once_when_the_server_is_back(monkeypatch, tmp_path):
    """Health request: gone, then back. The pause of the uploads ends with it — but not on every healthy answer, or
    uploads that fail while the health request works would be tried without any pause."""
    import queue

    import client.main as main

    class Stop(BaseException):
        pass

    rounds, tried = iter([True, False, True, True]), []
    monkeypatch.setattr(main, "SERVER_CHECK_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(main, "SERVER_UNREACHABLE_RETRY_SECONDS", 0)
    monkeypatch.setattr(main.review_news, "fetch", lambda *a: None)
    monkeypatch.setattr(main.time, "sleep", lambda s: None)

    def check(config, version):
        try:
            reachable = next(rounds)
        except StopIteration:
            raise Stop from None
        return SimpleNamespace(reachable=reachable, log_lines=[], notices=[], migrated=False, update_required=False, latency_ms=1, config=config)
    monkeypatch.setattr(main, "run_server_check", check)
    monkeypatch.setattr(main.Uploader, "try_now", lambda self: tried.append(1))
    recorder = SimpleNamespace(pending_uploads=lambda: [], cleanup_uploaded=lambda d: [], free_bytes=lambda: None)
    with pytest.raises(Stop):
        main.uploader_loop(SimpleNamespace(push=lambda u: None), recorder, SimpleNamespace(api_url="https://g.example", auth_token="t", client_secret="s"), queue.Queue())
    assert tried == [1]
