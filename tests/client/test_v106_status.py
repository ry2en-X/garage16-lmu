"""V1.0.6: what the window is told — live status, the driver's own best, the server LED, upload news."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

from client.gui import status
from client.gui.status import LapResult, ServerStatus, StatusUpdate, format_time, invalid_reason, server_state_after_upload, session_label
from client.telemetry import lap_verdict
from client.telemetry.live_status import LiveStatus
from client.telemetry.own_best import Comparison, OwnBests, clean_sectors
from client.telemetry.parser import Lap
from tests.client.test_client_load import _reader, _shared_memory
from tests.client.test_uploader_retry import _make_fake_lap, _make_uploader


# ------------------------------------------------------------------ words and numbers

def test_a_time_just_below_the_minute_is_rounded_before_it_is_split():
    assert format_time(59.9996) == "1:00.000", "was 0:60.000"
    assert format_time(119.9999) == "2:00.000" and format_time(208.4124) == "3:28.412" and format_time(0.0) == "—"


def test_session_names_are_the_websites():
    assert [session_label(n) for n in (0, 1, 4, 5, 8, 9, 10, 13)] == \
        ["Practice", "Practice", "Practice", "Qualifying", "Qualifying", "Warm-up", "Race", "Race"]
    assert [session_label(n) for n in (None, -1, 14, 99, True)] == [""] * 5, "unknown: nothing instead of a guess"


def test_every_reason_that_invalidates_a_lap_has_words():
    assert {code for code, _ in status.INVALID_REASONS} == set(lap_verdict.INVALIDATING)
    assert invalid_reason(["track_limits_points", "pit_lane", "game_invalidated"]) == "LMU invalidated the lap"
    assert invalid_reason(["track_limits_points"]) == "" and invalid_reason([]) == ""


def test_the_server_tooltip_shows_measured_values_only():
    assert ServerStatus("online", 42, 0, "19:42").tooltip() == "Server reachable · 42 ms · 0 laps waiting\nLast checked at 19:42"
    assert ServerStatus("online", 42, None).tooltip() == "Server reachable · 42 ms", "not counted yet: not shown"
    assert ServerStatus().tooltip() == "Asking the server"
    assert ServerStatus("offline", 42, 1).tooltip() == "Server not reachable · 1 lap waiting", "no old response time while offline"


def test_server_led_after_a_round_of_uploads():
    def after(checked, uploaded=0, **met):
        return server_state_after_upload(checked, uploaded=uploaded, **{"unreachable": False, "auth_rejected": False, "update_required": False, **met})

    assert after("online") == "online" and after("offline") == "offline" and after("update") == "update"
    assert after("offline", uploaded=1) == "online", "an upload went through: the server is there"
    assert after("online", unreachable=True) == "offline" and after("online", auth_rejected=True) == "login"
    assert after("online", update_required=True) == "update"


def test_every_state_has_a_known_lamp_and_icon():
    pytest.importorskip("tkinter")
    from client.gui.raster import ICONS
    from client.gui.theme import DARK
    from client.gui.widgets import Lamp

    assert {lamp for lamp, *_ in [*status.LMU_STATES.values(), *status.SERVER_STATES.values()]} <= set(Lamp.COLORS)
    for icon, color, _ in status.UPLOAD_STATES.values():
        assert icon in ICONS and hasattr(DARK, color)
    assert set(status.LMU_HINTS) == set(status.LMU_STATES) - {"driving"}


# ------------------------------------------------------------------ live status: the recording pays nothing

def test_sixty_frames_per_second_give_one_update_not_sixty():
    frame = _reader(_shared_memory()).read()
    live = LiveStatus()
    updates = [u for u in (live.driving(frame) for _ in range(600)) if u is not None]
    assert len(updates) == 1 and updates[0].connected and updates[0].lmu == "driving"
    assert updates[0].lap_number == frame.telemetry.lap_number and updates[0].session_type == frame.session.session
    frame.telemetry.lap_number += 1
    assert live.driving(frame).lap_number == frame.telemetry.lap_number, "the next lap is told"
    assert live.in_menu().lmu == "menu" and live.in_menu() is None
    assert live.driving(frame) is not None, "back in the car: told again"


def test_waiting_for_lmu_is_told_and_logged_once():
    live = LiveStatus()
    first = live.waiting("Waiting for LMU to start...")
    assert first.lmu == "waiting" and first.connected is False and first.log_line
    assert live.waiting("Waiting for LMU to start...") is None, "until 1.0.5 every 5 seconds one more line"
    assert live.error("x").lmu == "error" and live.waiting("y") is not None
    assert StatusUpdate(connected=True).lmu == "driving" and StatusUpdate().lmu == "waiting", "older callers"


class _Stop(BaseException):
    """Ends an endless loop from outside (the loops catch Exception)."""


def _app():
    app = SimpleNamespace(updates=[])
    app.push = app.updates.append
    return app


def test_the_telemetry_loop_pushes_changes_and_a_saved_lap_leaves_now_alone(tmp_path, monkeypatch):
    import client.main as main

    frame = _reader(_shared_memory()).read()
    saver = {}

    class Reader:
        alive, still, has_car = True, False, True

        def open(self): pass

        def close(self): pass

        def read_vehicle_catalog(self): return []

        def game_version(self): return None

        def stream(self, **_kw):
            for _ in range(300):
                yield frame
            yield None
            yield None
            raise _Stop

    monkeypatch.setattr(main, "LMUSharedMemoryReader", Reader)
    monkeypatch.setattr(main, "AsyncLapSaver", lambda recorder, on_saved, on_failed: saver.update(on_saved=on_saved) or SimpleNamespace(
        submit=lambda lap: None, flush=lambda timeout: True))
    monkeypatch.setattr(main.atexit, "register", lambda *a: None)
    app = _app()
    with pytest.raises(_Stop):
        main.telemetry_loop(app, SimpleNamespace(data_dir=tmp_path))
    live = [u.lmu for u in app.updates if not u.log_only]
    assert live == ["driving", "menu"], "302 frames, 2 updates"
    app.updates.clear()
    saver["on_saved"](_lap(100.0), tmp_path / "lap_1.json")
    (update,) = app.updates
    assert update.log_only, "the car is already on its next lap"
    assert update.lap.key == "lap_1.json" and update.lap.delta is None and update.upload_state == "waiting" and update.last_lap_time == 100.0
    saver["on_saved"](_lap(99.5), tmp_path / "lap_2.json")
    assert app.updates[-1].lap.delta == -0.5 and app.updates[-1].lap.is_new_best
    saver["on_saved"](_lap(99.0), None)
    assert len(app.updates) == 3 and app.updates[-1].lap is None, "not saved: no lap is announced ..."
    assert "not saved" in app.updates[-1].log_line and app.updates[-1].log_args == (1,), "... but its number is (V1.1)"


# ------------------------------------------------------------------ the own best

def _lap(time, sectors=(30.0, 30.0, 40.0), valid=True, track="Spa", model="Ferrari 499P", car_class="Hyper"):
    return Lap(track_name=track, car_name="AF Corse #50", session_type=10, lap_number=1, lap_time=time, sector_times=list(sectors), is_valid=valid,
               started_at=0.0, ambient_temp=20.0, track_temp=30.0, car_class=car_class, car_model="397_25_499P", vehicle_model=model,
               lap_report={"reasons": [] if valid else ["pit_lane"]})


def _sidecar(folder, name, **changes):
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"track_name": "Spa", "car_name": "x", "vehicle_model": "Ferrari 499P", "car_class": "Hyper", "lap_time": 100.0,
            "sector_times": [30.0, 30.0, 40.0], "is_valid": True, **changes}
    (folder / name).write_text(json.dumps(meta), encoding="utf-8")


def test_gap_to_the_own_best_from_the_laps_on_disk(tmp_path):
    folder = tmp_path / "spa" / "car"
    _sidecar(folder, "best.json")
    _sidecar(folder, "fast_sector.json", lap_time=101.0, sector_times=[29.5, 31.0, 40.5])
    _sidecar(folder, "invalid.json", lap_time=90.0, is_valid=False)
    _sidecar(folder, "rejected.json", lap_time=91.0, rejected=True)
    _sidecar(folder, "other_class.json", lap_time=92.0, car_class="LMP2")
    _sidecar(folder, "other_car.json", lap_time=93.0, vehicle_model="Porsche 963")
    _sidecar(folder, "other_track.json", lap_time=94.0, track_name="SPA")        # same folder name, another track string
    (folder / "broken.json").write_text("{", encoding="utf-8")
    (folder / "list.json").write_text("[]", encoding="utf-8")
    _sidecar(folder, "this.json", lap_time=99.0)                                 # the lap itself is already on disk
    result = OwnBests(tmp_path).compare(_lap(100.2844, sectors=(29.4, 30.2, 40.6844)), folder / "this.json")
    assert result == Comparison(best_time=100.0, delta=0.284, sector_deltas=(-0.1, 0.2, 0.684))


def test_the_best_moves_on_with_valid_laps_only_and_the_folder_is_read_once(tmp_path, monkeypatch):
    bests = OwnBests(tmp_path)
    assert bests.compare(_lap(100.0)) == Comparison(), "the first lap: no gap instead of a wrong one"
    monkeypatch.setattr(bests, "_scan", lambda *a: pytest.fail("read again"))
    assert bests.compare(_lap(95.0, valid=False)).delta == -5.0
    assert bests.compare(_lap(99.0)).delta == -1.0, "the invalid 95.0 did not become the best"
    assert bests.compare(_lap(99.5)).delta == 0.5


def test_sectors_lmu_did_not_give_are_unknown_not_zero():
    assert clean_sectors([30.0, 0.0, 0.0]) == (30.0, None, None)
    assert clean_sectors(None) == clean_sectors([True, "1", float("nan")]) == (None, None, None)


def test_an_invalid_lap_is_never_a_new_best():
    assert LapResult(99.0, True, delta=-1.0).is_new_best and not LapResult(99.0, False, delta=-1.0).is_new_best
    assert not LapResult(99.0, True).is_new_best and not LapResult(99.0, True, delta=0.0).is_new_best


# ------------------------------------------------------------------ news from the uploader

def _run(uploader, **post):
    news = []
    uploader.on_lap = lambda name, step: news.append((name, step, uploader.waiting))
    with patch("client.uploader.uploader.requests.post", **post), patch("client.uploader.uploader.time.sleep"):
        count = uploader.run_once()
    return count, news


def test_each_step_of_an_upload_is_told_with_the_number_of_waiting_laps(tmp_path):
    _make_fake_lap(tmp_path)
    uploader = _make_uploader(tmp_path)
    assert uploader.waiting is None, "not counted yet"
    count, news = _run(uploader, return_value=MagicMock(status_code=200, json=lambda: {"lap_id": 7}))
    assert (count, news) == (1, [("lap.json", "uploading", 1), ("lap.json", "uploaded", 0)])
    assert _run(uploader)[1] == [] and uploader.waiting == 0


@pytest.mark.parametrize("post,last,waiting,unreachable", [
    ({"return_value": MagicMock(status_code=400, text="bad", json=lambda: {"detail": "bad"})}, "rejected", 0, False),
    ({"return_value": MagicMock(status_code=400, text="bad")}, "waiting", 1, False),     # V1.2.1: not from Garage16 itself
    ({"return_value": MagicMock(status_code=503, text="busy")}, "waiting", 1, False),
    ({"return_value": MagicMock(status_code=401, text="")}, "waiting", 1, False),
    ({"return_value": MagicMock(status_code=426, json=lambda: {"detail": {}})}, "waiting", 1, False),
    ({"side_effect": requests.ConnectionError("no route")}, "waiting", 1, True),
    ({"side_effect": RuntimeError("bug")}, "waiting", 1, False),
])
def test_a_lap_that_did_not_get_through(tmp_path, post, last, waiting, unreachable):
    _make_fake_lap(tmp_path)
    uploader = _make_uploader(tmp_path)
    count, news = _run(uploader, **post)
    assert count == 0 and news[-1] == ("lap.json", last, waiting) and uploader.unreachable is unreachable


def test_a_broken_listener_does_not_stop_the_upload(tmp_path):
    _make_fake_lap(tmp_path)
    uploader = _make_uploader(tmp_path)

    def broken(_name, _step):
        raise RuntimeError("window is gone")

    uploader.on_lap = broken
    with patch("client.uploader.uploader.requests.post", return_value=MagicMock(status_code=200, json=lambda: {})):
        assert uploader.run_once() == 1


def _uploader_loop(tmp_path, monkeypatch, checks, rounds, **post):
    """Runs client/main.py uploader_loop for some rounds; returns the server states and upload steps shown."""
    import queue

    import client.main as main
    from client.config import ClientConfig

    sleeps = iter(range(rounds))

    def sleep(_seconds):
        if next(sleeps, None) == rounds - 1:
            raise _Stop

    clock = iter(range(0, 10 ** 7, 10 ** 4))
    monkeypatch.setattr(main, "time", SimpleNamespace(sleep=sleep, monotonic=lambda: next(clock), strftime=lambda _f: "19:42"))
    monkeypatch.setattr(main.review_news, "fetch", lambda *_a: None)      # no request to a server in this test
    answers = iter(checks)
    monkeypatch.setattr(main, "run_server_check", lambda config, version: main_result(config, next(answers)))
    app = _app()
    with patch("client.uploader.uploader.requests.post", **post), patch("client.uploader.uploader.time.sleep"), pytest.raises(_Stop):
        main.uploader_loop(app, _make_uploader(tmp_path).recorder, ClientConfig("https://x", "t", "s"), queue.Queue())
    return [u.server.state for u in app.updates if u.server], [u.upload_state for u in app.updates if u.upload_key], app.updates


def main_result(config, reachable):
    from client.server_check import ServerCheckResult

    return ServerCheckResult(config=config, reachable=reachable, latency_ms=42 if reachable else None)


def test_the_server_led_follows_an_upload(tmp_path, monkeypatch):
    _make_fake_lap(tmp_path)
    states, steps, updates = _uploader_loop(tmp_path, monkeypatch, [True, True], 1,
                                            return_value=MagicMock(status_code=200, json=lambda: {"lap_id": 7}))
    assert states == ["online", "uploading", "uploading", "online"] and steps == ["uploading", "uploaded"]
    last = [u.server for u in updates if u.server][-1]
    assert (last.latency_ms, last.waiting, last.checked_at) == (42, 0, "19:42")


def test_the_server_led_stays_red_while_the_server_is_gone(tmp_path, monkeypatch):
    _make_fake_lap(tmp_path)
    states, steps, updates = _uploader_loop(tmp_path, monkeypatch, [False, False], 2, side_effect=requests.ConnectionError("gone"))
    assert set(states) == {"offline"} and set(steps) == {"waiting"}, "an attempt without an answer is no upload"
    assert [u.server for u in updates if u.server][-1].waiting == 1


def test_the_health_request_is_timed():
    from client.config import ClientConfig
    from client.server_check import run_server_check
    from tests.local_servers import FakeGarageServer

    server = FakeGarageServer({"status": "ok"}).start()
    try:
        result = run_server_check(ClientConfig(server.url, "t", "s"), "1.0.6")
    finally:
        server.stop()
    assert result.reachable and 0 <= result.latency_ms < 10_000
    assert run_server_check(ClientConfig(server.url, "t", "s"), "1.0.6", timeout=1).latency_ms is None
