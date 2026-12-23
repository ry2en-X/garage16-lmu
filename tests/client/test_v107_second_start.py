"""V1.0.7: the second start brings the running window to the front; the compact view follows the screen it is on."""

from __future__ import annotations

import ctypes
import sys
import time
from unittest.mock import MagicMock

import pytest

from client import single_instance
from tests.client.test_v106_wp8_window import run_window


def _windows(monkeypatch, **answers):
    kernel, user = MagicMock(), MagicMock()
    for name, value in answers.items():
        getattr(kernel, name).return_value = value
    monkeypatch.setattr(single_instance.os, "name", "nt")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_kw: user if name == "user32" else kernel, raising=False)
    return kernel, user


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for Windows; the real one: tests_windows/")
def test_the_second_start_wakes_the_first(monkeypatch):
    kernel, user = _windows(monkeypatch, OpenEventW=5, SetEvent=1)
    assert single_instance.ask_to_show() is True
    kernel.SetEvent.assert_called_once_with(5)
    kernel.CloseHandle.assert_called_once_with(5)
    user.AllowSetForegroundWindow.assert_called_once()
    kernel, _ = _windows(monkeypatch, OpenEventW=0)
    assert single_instance.ask_to_show() is False, "a version before 1.0.7 does not listen: the message is shown"
    monkeypatch.setattr(ctypes, "WinDLL", MagicMock(side_effect=OSError), raising=False)
    assert single_instance.ask_to_show() is False and single_instance.listen(lambda: None) is False


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for Windows; the real one: tests_windows/")
def test_the_first_start_listens(monkeypatch):
    kernel, _ = _windows(monkeypatch, CreateEventW=6)
    kernel.WaitForSingleObject.side_effect = [0, 0, 1]
    shown = []

    def show():
        shown.append(1)
        if len(shown) == 1:
            raise RuntimeError("a window that is just closing")
    monkeypatch.setattr(single_instance, "_held", [])
    assert single_instance.listen(show) is True
    for _ in range(100):
        if len(shown) == 2:
            break
        time.sleep(0.02)
    assert shown == [1, 1]
    _windows(monkeypatch, CreateEventW=0)
    assert single_instance.listen(show) is False


def test_elsewhere_the_message_stays(monkeypatch):
    monkeypatch.setattr(single_instance.os, "name", "posix")
    assert single_instance.listen(lambda: None) is False and single_instance.ask_to_show() is False


def test_the_window_comes_out_of_the_taskbar_and_the_compact_view_stays_compact(tmp_path):
    run_window(tmp_path, """
        from client.gui import windows
        flashed = []
        windows.flash_taskbar = lambda w: flashed.append(w)
        app = make(); settle(app)
        app.root.withdraw(); settle(app)
        app.request_show(); settle(app, 500)
        assert app.root.state() == "normal" and flashed == []
        windows.bring_to_front = lambda w: False
        app.enter_compact(); settle(app)
        app.request_show(); settle(app, 500)
        assert app.compact.visible and app.root.state() == "withdrawn", "the driver chose the compact view"
        assert flashed == [app.compact.window]
        print("WINDOW-OK")
    """)


def test_the_compact_view_follows_the_scaling_of_its_screen(tmp_path):
    run_window(tmp_path, """
        from client.gui import windows
        app = make(); settle(app)
        width = app.root.winfo_width()
        app.enter_compact(); settle(app)
        small, x = app.compact.window.winfo_width(), app.compact.window.winfo_x()
        scale = app.theme.scale
        dpi, down = [round(96 * scale * 1.5)], [True]
        windows.is_windows = lambda: True
        windows.dpi_of = lambda w: dpi[0]
        windows.mouse_button_is_down = lambda: down[0]
        windows.style_title_bar = lambda *a, **k: True
        app.compact._check_scaling()
        assert app.compact.window.winfo_width() == small, "not while it is dragged"
        down[0] = False; settle(app, 700)
        assert app.theme.scale > scale and app.compact.visible
        assert 1.3 * small < app.compact.window.winfo_width() < 1.7 * small, (small, app.compact.window.winfo_width())
        dpi[0] = round(96 * scale); app.compact._check_scaling(); settle(app, 400)
        assert abs(app.compact.window.winfo_width() - small) <= 4
        dpi[0] = None; app.compact._check_scaling()
        app.leave_compact(); settle(app)
        assert abs(app.root.winfo_width() - width) <= 4, "the main window is as large as before"
        app.compact._check_scaling()
        print("WINDOW-OK")
    """)
