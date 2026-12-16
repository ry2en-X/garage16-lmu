"""V1.0.6 WP-11d: tests for parts of the client that nothing exercised in the test process itself — the Windows paths of
autostart (with the platform faked), the lap saver thread, the single-instance lock, and the start-up options of main()."""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from client import autostart, main as client_main, single_instance
from client.telemetry.async_saver import AsyncLapSaver


# ------------------------------------------------------------------ autostart

def test_on_windows_the_startup_folder_comes_from_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(autostart.sys, "platform", "win32")
    monkeypatch.delenv("APPDATA", raising=False)
    assert autostart.startup_folder() is None and autostart.shortcut_path() is None
    monkeypatch.setenv("APPDATA", str(tmp_path))
    folder = autostart.startup_folder()
    assert folder == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    assert autostart.shortcut_path() == folder / "Garage16.lnk"


def test_autostart_is_available_only_for_the_installed_program(monkeypatch, tmp_path):
    monkeypatch.setattr(autostart.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert autostart.program_path() is None and not autostart.available() and autostart.unavailable_reason() == "not_installed"
    exe = tmp_path / "Garage16.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(autostart.sys, "frozen", True, raising=False)
    monkeypatch.setattr(autostart.sys, "executable", str(exe))
    assert autostart.program_path() == exe.resolve() and autostart.available() and autostart.unavailable_reason() == ""


def test_an_unreadable_shortcut_counts_as_off_and_a_missing_one_too(tmp_path):
    folder = tmp_path / "Garage16.lnk"
    folder.mkdir()                                              # a folder where the file should be: not a file
    assert autostart.get_mode(folder) == autostart.OFF
    assert autostart.get_mode(tmp_path / "none.lnk") == autostart.OFF


def test_a_failing_filesystem_is_reported_not_raised(tmp_path):
    blocker = tmp_path / "Startup"
    blocker.write_text("a file, where the folder should be")
    assert autostart.set_mode("window", blocker / "Garage16.lnk", tmp_path / "Garage16.exe") is False


# ------------------------------------------------------------------ the lap saver thread

def test_laps_are_saved_in_order_and_one_bad_lap_does_not_stop_the_thread():
    saved, told = [], []

    class Recorder:
        def save(self, lap):
            if lap.lap_number == 2:
                raise OSError("disk full")
            saved.append(lap.lap_number)
            return Path(f"lap{lap.lap_number}.json")

    def on_saved(lap, path):
        told.append((lap.lap_number, path))
        if lap.lap_number == 3:
            raise RuntimeError("the window is gone")

    saver = AsyncLapSaver(Recorder(), on_saved=on_saved)
    for number in (1, 2, 3, 4):
        saver.submit(SimpleNamespace(lap_number=number))
    assert saver.flush(5) is True
    saver.close(5)
    assert saved == [1, 3, 4] and [n for n, _ in told] == [1, 2, 3, 4] and dict(told)[2] is None


def test_a_saver_without_a_callback_still_saves():
    done = threading.Event()

    class Recorder:
        def save(self, lap):
            done.set()

    saver = AsyncLapSaver(Recorder())
    saver.submit(SimpleNamespace(lap_number=1))
    assert done.wait(5)
    saver.close(5)


# ------------------------------------------------------------------ one Garage16 per user

def test_the_lock_is_taken_once_and_given_back(tmp_path):
    name = f"Garage16Gap{tmp_path.name}"
    assert single_instance.acquire(name) is True
    try:
        assert single_instance.acquire(name) is False, "a second holder in the same session does not get it"
    finally:
        single_instance.release()
    assert single_instance.acquire(name) is True
    single_instance.release()
    single_instance.release()          # nothing held: harmless


def test_the_message_for_a_second_start_falls_back_to_the_console(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "tkinter", None)            # import fails: a machine without a display
    single_instance.show_already_running()
    assert "already running" in capsys.readouterr().out


# ------------------------------------------------------------------ start-up options of main()

def test_main_version_prints_what_the_install_points_at_and_nothing_secret(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(sys, "argv", ["garage16", "--version"])
    monkeypatch.setattr(client_main, "_from_file", lambda: SimpleNamespace(api_url="https://srv.example", auth_token="TOKEN", client_secret="SECRET"))
    monkeypatch.setattr(client_main, "resolve_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(client_main, "log_file_path", lambda: tmp_path / "g.log")
    client_main.main()
    out = capsys.readouterr().out
    assert "Garage16 client" in out and "https://srv.example" in out and str(tmp_path / "data") in out
    assert "TOKEN" not in out and "SECRET" not in out


def test_main_version_before_any_setup_names_the_default_server(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(sys, "argv", ["garage16", "--version"])
    monkeypatch.setattr(client_main, "_from_file", lambda: None)
    monkeypatch.setattr(client_main, "resolve_data_dir", lambda: tmp_path)
    monkeypatch.setattr(client_main, "log_file_path", lambda: tmp_path / "g.log")
    client_main.main()
    assert "default, not yet set up" in capsys.readouterr().out


def test_main_follow_migration_exits_with_its_result(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["garage16", "--follow-migration"])
    monkeypatch.setattr(client_main, "follow_migration", lambda: 7)
    with pytest.raises(SystemExit) as stop:
        client_main.main()
    assert stop.value.code == 7


def test_main_analysis_selftest_exits_with_its_result(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["garage16", "--analysis-selftest"])
    monkeypatch.setattr(client_main, "analysis_selftest", lambda: 0)
    with pytest.raises(SystemExit) as stop:
        client_main.main()
    assert stop.value.code == 0


def test_a_second_start_says_so_and_ends_before_anything_is_set_up(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["garage16"])
    told = []
    monkeypatch.setattr(client_main, "_attach_file_logging", lambda: None)
    monkeypatch.setattr("client.gui.theme.prepare_process", lambda: None)
    monkeypatch.setattr("client.i18n.load_language", lambda: None)
    monkeypatch.setattr("client.single_instance.acquire", lambda: False)
    monkeypatch.setattr("client.single_instance.show_already_running", lambda: told.append(1))
    monkeypatch.setattr(client_main, "load_config", lambda *a, **k: pytest.fail("a second copy must not even look at the login"))
    client_main.main()
    assert told == [1]


def test_the_log_file_is_attached_and_a_folder_that_cannot_be_made_never_stops_the_start(monkeypatch, tmp_path):
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        monkeypatch.setattr(client_main, "log_file_path", lambda: tmp_path / "logs" / "garage16.log")
        client_main._attach_file_logging()
        assert len(root.handlers) == len(before) + 1 and (tmp_path / "logs").is_dir()
        blocker = tmp_path / "file"
        blocker.write_text("x")
        monkeypatch.setattr(client_main, "log_file_path", lambda: blocker / "sub" / "g.log")
        client_main._attach_file_logging()                        # an OSError inside: swallowed
    finally:
        for handler in list(root.handlers):
            if handler not in before:
                root.removeHandler(handler)
                handler.close()


def test_there_is_no_console_to_attach_to_off_windows():
    assert client_main._attach_parent_console() is False
