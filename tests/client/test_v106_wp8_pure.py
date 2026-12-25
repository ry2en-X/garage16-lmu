"""V1.0.6 WP-8, the parts without a window: placement, autostart, retention, hints, the server's answer, LMU process."""

from __future__ import annotations

import json
import struct
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from client import autostart
from client.gui import placement
from client.gui.status import MAX_BANNERS, Notice, ordered_notices

ONE = [(0, 0, 1920, 1040)]
TWO = [(0, 0, 1920, 1040), (-1280, 100, 0, 1000)]          # the second screen is to the LEFT of the main one


# ------------------------------------------------------------------ window place

def test_a_remembered_place_on_a_screen_that_exists_is_kept_and_the_size_scales():
    w, h, spot = placement.place({"w": 400, "h": 500, "x": 100, "y": 50}, 1.5, ONE, (960, 1000), (500, 500))
    assert (w, h, spot) == (600, 750, (100, 50))


def test_after_unplugging_the_second_screen_the_window_comes_back_to_the_first():
    saved = {"w": 640, "h": 700, "x": -1000, "y": 200}
    assert placement.place(saved, 1.0, TWO, (640, 700), (560, 500))[2] == (-1000, 200), "with two screens: kept (negative x is valid)"
    assert placement.place(saved, 1.0, ONE, (640, 700), (560, 500))[2] is None, "one screen: not restored off screen"


def test_a_window_is_pushed_completely_onto_the_screen_and_never_hidden():
    w, h, spot = placement.place({"w": 640, "h": 700, "x": 1800, "y": 900}, 1.0, ONE, (640, 700), (560, 500))
    assert spot == (1920 - 640, 1040 - 700)
    assert placement.place({"w": 640, "h": 700, "x": 5000, "y": 10}, 1.0, ONE, (640, 700), (560, 500))[2] is None
    assert placement.place({"w": 640, "h": 700, "x": 100, "y": -300}, 1.0, ONE, (640, 700), (560, 500))[2] is None, "title bar not reachable"


def test_the_size_stays_between_the_minimum_and_the_screen():
    assert placement.place({"w": 5000, "h": 5000}, 1.0, ONE, (640, 700), (560, 500))[:2] == (1920, 1040)
    assert placement.place({"w": 10, "h": 10}, 1.0, ONE, (640, 700), (560, 500))[:2] == (560, 500)
    assert placement.place(None, 1.0, ONE, (640, 700), (560, 500)) == (640, 700, None)


@pytest.mark.parametrize("bad", [None, "x", [], {"w": "a", "h": 1}, {"w": 100}, {"x": 1}, {"w": -1, "h": 5}, {"w": float("nan"), "h": 3},
                                 {"w": True, "h": True}, {"w": 1e9, "h": 1e9}])
def test_nonsense_in_the_settings_file_is_ignored(bad):
    assert placement.parse(bad) is None
    assert placement.place(bad, 1.0, ONE, (640, 700), (560, 500)) == (640, 700, None)


def test_what_is_saved_is_in_design_pixels_and_reads_back_the_same():
    saved = placement.to_saved(960, 1050, 120, 60, 1.5)
    assert saved == {"w": 640, "h": 700, "x": 120, "y": 60}
    assert placement.place(saved, 1.0, ONE, (1, 1), (1, 1))[:2] == (640, 700), "on a 100 % screen it is as large as before at 150 %"
    assert placement.centered(640, 700, TWO) == (640, 113)


# ------------------------------------------------------------------ autostart

def _lnk(arguments: str, unicode: bool = True, id_list: bool = True) -> bytes:
    flags = 0x20 | (0x80 if unicode else 0) | (0x01 if id_list else 0) | 0x08
    data = struct.pack("<I", 0x4C) + b"\0" * 16 + struct.pack("<I", flags) + b"\0" * 52
    assert len(data) == 76
    if id_list:
        data += struct.pack("<H", 6) + b"\x01\x02\x03\x04\x05\x06"
    raw = lambda text: struct.pack("<H", len(text)) + text.encode("utf-16-le" if unicode else "latin-1")   # noqa: E731
    return data + raw(".\\Garage16.exe") + raw(arguments)


def test_the_installers_shortcut_is_read_as_window_or_minimized(tmp_path):
    path = tmp_path / "Garage16.lnk"
    assert autostart.get_mode(path) == "off"
    for data, expected in ((_lnk(""), "window"), (_lnk("--minimized"), "minimized"), (_lnk("--minimized", unicode=False), "minimized"),
                           (_lnk("--minimized", id_list=False), "minimized"), (_lnk("--other"), "window")):
        path.write_bytes(data)
        assert autostart.get_mode(path) == expected
    path.write_bytes(b"garbage")
    assert autostart.get_mode(path) == "window", "a shortcut we cannot read is still an autostart entry"
    assert autostart.parse_arguments(b"garbage") is None and autostart.parse_arguments(_lnk("x")[:90]) is None


def test_the_same_shortcut_name_and_folder_as_the_installer():
    iss = (Path(__file__).resolve().parents[2] / "packaging" / "garage16.iss").read_text(encoding="utf-8")
    assert 'Name: "{userstartup}\\Garage16"' in iss and autostart.SHORTCUT_NAME == "Garage16.lnk"
    assert '"--minimized"' in iss and autostart.MINIMIZED_ARGUMENT == "--minimized"


def test_setting_the_autostart_writes_through_windows_and_off_removes_the_file(tmp_path):
    shortcut, program = tmp_path / "Startup" / "Garage16.lnk", tmp_path / "App" / "Garage16.exe"
    calls = []

    def fake_run(command, **options):
        calls.append(options["env"])
        shortcut.write_bytes(_lnk("--minimized" if "--minimized" in options["env"]["GARAGE16_ARGS"] else ""))
        return SimpleNamespace(returncode=0)

    assert autostart.set_mode("minimized", shortcut, program, run=fake_run) is True
    assert calls[0]["GARAGE16_ARGS"] == "--minimized" and calls[0]["GARAGE16_EXE"] == str(program) and autostart.get_mode(shortcut) == "minimized"
    assert autostart.set_mode("window", shortcut, program, run=fake_run) is True and autostart.get_mode(shortcut) == "window"
    assert autostart.set_mode("off", shortcut, program, run=fake_run) is True and not shortcut.exists()
    assert autostart.set_mode("off", shortcut, program, run=fake_run) is True, "already off: fine"
    assert autostart.set_mode("window", shortcut, None, run=fake_run) is False, "from source there is nothing to start"
    with pytest.raises(ValueError):
        autostart.set_mode("sometimes", shortcut, program)

    def failing(command, **options):
        raise subprocess.TimeoutExpired(command, 1)

    assert autostart.set_mode("window", shortcut, program, run=failing) is False


def test_a_quote_in_a_path_cannot_break_out_of_the_script():
    """V1.0.6 WP-11d (B20): the paths are not part of the script at all — they travel in the environment, so no quotation mark
    (PowerShell also takes the typographic ’ ‘ ‚ ‛ as quotes) can end a string early."""
    folder = Path("C:/Users/O'Neil ’x‘ ‚y‛/Startup")
    shortcut, program = folder / "Garage16.lnk", Path("C:/Program Files/Garage ’16/Garage16.exe")
    script = autostart._powershell_script()
    assert "Neil" not in script and "Program Files" not in script and "'" not in script and "’" not in script
    assert script == autostart._powershell_script(), "the same text every time"
    env = autostart._powershell_environment(shortcut, program, False)
    assert env["GARAGE16_LNK"] == str(shortcut) and env["GARAGE16_EXE"] == str(program) and env["GARAGE16_DIR"] == str(program.parent)
    assert env["GARAGE16_ARGS"] == "" and autostart._powershell_environment(shortcut, program, True)["GARAGE16_ARGS"] == "--minimized"
    assert all(name in script for name in ("$env:GARAGE16_LNK", "$env:GARAGE16_EXE", "$env:GARAGE16_ARGS", "$env:GARAGE16_DIR"))


def test_not_on_windows_autostart_is_unavailable(monkeypatch):
    monkeypatch.setattr(autostart.sys, "platform", "linux")
    assert not autostart.available() and autostart.unavailable_reason() == "not_windows" and autostart.shortcut_path() is None


# ------------------------------------------------------------------ retention keeps the best times

def _lap_files(folder: Path, name: str, lap_time: float, **meta) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.parquet").write_bytes(b"telemetry")
    path = folder / f"{name}.json"
    path.write_text(json.dumps({"track_name": "Le Mans", "car_name": "AF Corse", "car_model": "Ferrari 499P", "car_class": "Hypercar",
                                "lap_time": lap_time, "sector_times": [60.0, 80.0, lap_time - 140.0], "is_valid": True,
                                "telemetry_file": f"{name}.parquet", **meta}), encoding="utf-8")
    return path


def test_retention_deletes_only_what_the_server_took_and_the_best_time_stays(tmp_path):
    from client.telemetry.own_best import OwnBests
    from client.telemetry.recorder import LapRecorder

    folder = tmp_path / "le_mans" / "af_corse"
    old = time.time() - 40 * 86400
    best = _lap_files(folder, "best", 205.5, uploaded=True, uploaded_at=old)
    waiting = _lap_files(folder, "waiting", 204.0, uploaded=False)
    rejected = _lap_files(folder, "rejected", 203.0, uploaded=True, rejected=True, uploaded_at=old)
    unclear = _lap_files(folder, "unclear", 202.0, uploaded="yes", uploaded_at=old)
    recent = _lap_files(folder, "recent", 206.0, uploaded=True, uploaded_at=time.time())
    recorder = LapRecorder(data_dir=str(tmp_path))
    lap = SimpleNamespace(track_name="Le Mans", car_name="AF Corse", car_model="Ferrari 499P", car_class="Hypercar", vehicle_model="",
                          sector_times=[60, 80, 70], lap_time=210.0, is_valid=True)
    before = OwnBests(tmp_path).compare(lap).best_time
    removed = recorder.cleanup_uploaded(30)
    assert [p.name for p in removed] == ["best.parquet"]
    for name in ("waiting", "rejected", "unclear", "recent"):
        assert (folder / f"{name}.parquet").exists(), name
    assert not (folder / "best.parquet").exists() and best.exists(), "the small file with the time stays"
    assert recorder.cleanup_uploaded(0) == [], "0 = never delete"
    after = OwnBests(tmp_path).compare(lap).best_time
    assert before == after == 202.0, "deleting telemetry files changes no best time (the rejected 203.0 never counted)"
    best.unlink()
    assert OwnBests(tmp_path).compare(lap).best_time == 202.0
    assert waiting.exists() and rejected.exists() and unclear.exists() and recent.exists()


def test_the_retention_setting_is_saved_and_read_back(tmp_path, monkeypatch):
    import client.config as config

    monkeypatch.delenv("GARAGE16_LOCAL_RETENTION_DAYS", raising=False)
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")
    config.CONFIG_PATH.write_text("{}", encoding="utf-8")
    assert config.local_retention_days() == 14, "the standard is what it was before"
    for days in (7, 0, 365):
        config.write_setting("local_retention_days", days)
        assert config.local_retention_days() == days


# ------------------------------------------------------------------ hints in order

def test_hints_are_ordered_by_importance_and_capped():
    notices = [Notice("best", "b"), Notice("offline", "o"), Notice("update_required", "u"), Notice("lmu_help", "l"), Notice("login", "x")]
    ordered = ordered_notices([notices[:2], notices[2:]])
    assert [n.id for n in ordered] == ["update_required", "login", "offline"] and len(ordered) == MAX_BANNERS
    assert ordered_notices([(Notice("offline", "first"),), (Notice("offline", "second"),)])[0].text == "first", "an id shows once"
    assert ordered_notices([]) == [] and Notice("x", "t").level == "warning" and Notice("best", "t").level == "best"


def test_the_server_check_hands_over_one_hint_per_problem(tmp_path, monkeypatch):
    from client.config import ClientConfig
    from client.server_check import run_server_check
    from tests.client.test_client_setup import FakeGarageServer

    server = FakeGarageServer({"status": "ok", "min_client_version": "9.0.0", "client_download_url": "https://example.com/dl"}).start()
    try:
        result = run_server_check(ClientConfig(server.url, "t", "s"), "0.8.6")
    finally:
        server.stop()
    (notice,) = result.notices
    assert (notice.id, notice.action, notice.url) == ("update_required", "download", "https://example.com/dl")
    assert "9.0.0" in notice.text.format(*notice.args) and "https://" not in notice.text.format(*notice.args), "the link is the button"
    down = run_server_check(ClientConfig("http://127.0.0.1:9", "t", "s"), "0.8.6", timeout=0.5)
    assert [n.id for n in down.notices] == ["offline"] and down.latency_ms is None


def test_the_download_button_is_not_offered_for_an_unsafe_link():
    from client.update_notice import update_available_notice, update_required_notice

    assert update_required_notice("1.0.6", "javascript:alert(1)").action == ""
    assert "Ask whoever runs" in update_required_notice("1.0.6", None).text
    assert update_available_notice("1.0.6", "https://x.example/d").action == "download"


# ------------------------------------------------------------------ what the server says about an uploaded lap

def test_the_upload_answer_gives_the_lap_id_and_a_garage16_best_only_when_the_server_says_so(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    import requests

    from tests.client.test_uploader_retry import _make_fake_lap, _make_uploader

    uploader = _make_uploader(tmp_path)
    meta = _make_fake_lap(tmp_path)
    for answer, expected in (({"status": "ok", "lap_id": 7}, (7, None)), ({"status": "ok", "lap_id": 8, "garage16_best": True}, (8, True)),
                             ({"status": "ok", "lap_id": 9, "garage16_best": "yes"}, (9, None))):
        meta.write_text(meta.read_text(encoding="utf-8").replace('"uploaded": true', '"uploaded": false'), encoding="utf-8")
        response = MagicMock(status_code=200)
        response.json.return_value = answer
        monkeypatch.setattr(requests, "post", lambda *a, **k: response)
        assert uploader.upload_one(meta) is True
        assert uploader.server_laps.pop(meta.name) == (expected[0], expected[1], None, None, None, None, None)


# ------------------------------------------------------------------ LMU process, folders

def test_lmu_process_is_unknown_off_windows():
    from client.lmu.process import lmu_is_running

    assert lmu_is_running() is None


def test_open_path_never_raises(tmp_path):
    from client.opener import open_path

    started = []
    assert open_path(tmp_path / "nope", popen=lambda *a, **k: started.append(a)) is False and started == []
    assert open_path(tmp_path, popen=lambda *a, **k: started.append(a)) is True and started[0][0][1] == str(tmp_path)

    def boom(*a, **k):
        raise OSError("no opener")

    assert open_path(tmp_path, popen=boom) is False
