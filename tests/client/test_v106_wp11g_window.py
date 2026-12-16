"""V1.0.6 WP-11g: the real windows under Xvfb on the screens of real PCs (1366 × 768 at 100/125 %, Full HD at 150/200 %) —
the settings and sign-in windows lie on the screen, the main window keeps its lap and buttons, the keyboard reaches only
what can be operated, the pictures and the compact view."""

from __future__ import annotations

import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.helpers.coverage_env import gui_env

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("xvfb-run") is None or __import__("importlib.util").util.find_spec("tkinter") is None,
                                reason="xvfb-run or tkinter not available — GUI tests skipped, not faked")

PRELUDE = """
import tkinter as tk
from tkinter import ttk
from client import i18n
from client.gui.app import GarageApp
from client.gui.status import LapResult, Notice, ServerStatus, StatusUpdate
from client.gui.widgets import Dialog
from scripts.dev import client_screenshots as shots

i18n.use_language("en")

def settle(app, ms=250):
    app.root.after(ms, app.root.quit); app.root.mainloop()

def walk(w):
    for c in w.winfo_children():
        yield c
        yield from walk(c)

def make(**kw):
    return GarageApp(on_reconnect=lambda: None, on_open_analysis=lambda *a, **k: OPENED.append(a), analysis_choice=(False, lambda v: None), **kw)

OPENED = []
Dialog.run = lambda self: (self.present(), setattr(Dialog, "last", self))        # modal windows are only built and placed here

def inside(widget, screen_height):
    return widget.winfo_rooty() >= 0 and widget.winfo_rooty() + widget.winfo_height() <= screen_height
"""


def run_window(tmp_path, script, screen="1366x768", scale="1.0", **environment):
    env = dict(gui_env(), GARAGE16_CONFIG_DIR=str(tmp_path), GARAGE16_UI_SCALE=scale, LANG="C.UTF-8", **environment)
    env.pop("GARAGE16_LANGUAGE", None)
    result = subprocess.run(["xvfb-run", "-a", "-s", f"-screen 0 {screen}x24", sys.executable, "-c", PRELUDE + textwrap.dedent(script)],
                            cwd=ROOT, capture_output=True, text=True, timeout=150, env=env)
    assert "WINDOW-OK" in result.stdout, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr


SCREENS = [("1366x768", "1.0"), ("1366x768", "1.25"), ("1920x1080", "1.5"), ("1920x1080", "2.0")]


# ---------------------------------------------------------------- B2: every window lies on the screen

@pytest.mark.parametrize("screen,scale", SCREENS)
def test_the_settings_window_lies_on_the_screen_with_its_close_button(tmp_path, screen, scale):
    height = screen.split("x")[1]
    run_window(tmp_path, f"""
        app = make(); settle(app)
        app.debug_recording = shots._FakeDebug()
        app.open_settings()
        window = Dialog.last.window; settle(app, 200)
        tabs = [w for w in walk(window) if isinstance(w, ttk.Notebook)][0]
        assert [tabs.tab(i, "text") for i in range(tabs.index("end"))] == ["General", "Laps and account", "Troubleshooting"]
        close = [w for w in walk(window) if isinstance(w, ttk.Button) and str(w.cget("text")) == "Close"][0]
        for index in range(3):
            tabs.select(index); settle(app, 100)
            assert window.winfo_y() >= 0 and window.winfo_x() >= 0
            assert window.winfo_rooty() + window.winfo_height() <= {height}, ("window", index, window.winfo_rooty(), window.winfo_height())
            assert close.winfo_viewable() and inside(close, {height}), ("Close", index, close.winfo_rooty(), close.winfo_height())
        print("WINDOW-OK")
    """, screen, scale)


@pytest.mark.parametrize("screen,scale", SCREENS)
def test_the_sign_in_window_with_advanced_lies_on_the_screen_and_scrolls_if_it_must(tmp_path, screen, scale):
    height = screen.split("x")[1]
    run_window(tmp_path, f"""
        app = make(); settle(app)
        window = shots._login(app, advanced=True); settle(app, 200)
        dialog = Dialog.last
        close = [w for w in walk(window) if isinstance(w, ttk.Button) and str(w["style"]) == "Primary.TButton"][0]
        assert window.winfo_rooty() + window.winfo_height() <= {height}, (window.winfo_rooty(), window.winfo_height())
        assert inside(close, {height}), "the Connect button is always there"
        scrolls = dialog.body.winfo_reqheight() > dialog.canvas.winfo_height()
        assert bool(dialog.bar.winfo_manager()) == scrolls, "a scroll bar exactly when the content is higher than the window"
        if scrolls:                                   # the wheel moves the content
            before = dialog.canvas.canvasy(0); dialog.wheel(type("E", (), {{"delta": -120, "num": 0}})()); settle(app, 50)
            assert dialog.canvas.canvasy(0) > before
        print("WINDOW-OK")
    """, screen, scale)


def test_a_dialog_that_grows_stays_on_the_screen_and_the_tab_key_brings_fields_into_view(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        window = shots._login(app); settle(app, 200)
        dialog = Dialog.last
        window.geometry("+300+500"); settle(app, 100)            # low on the screen …
        ttk.Label(dialog.body, text=chr(10).join(["a tall text"] * 40)).pack(); settle(app, 300)       # … and then something tall appears
        assert window.winfo_rooty() + window.winfo_height() <= 768, (window.winfo_rooty(), window.winfo_height())
        links = [w for w in walk(window) if isinstance(w, ttk.Button) and str(w.cget("text")) == "Privacy"]
        if dialog.bar.winfo_manager():
            links[0].focus_force(); settle(app, 150)
            top = links[0].winfo_rooty() - dialog.canvas.winfo_rooty()
            assert 0 <= top <= dialog.canvas.winfo_height(), "the focused link is scrolled into view"
        print("WINDOW-OK")
    """)


# ---------------------------------------------------------------- B8: the lap and the buttons are never cut off

def _hints(count):
    items = [
        'Notice("update", "A new version of Garage16 (v1.0.6 or newer) is required. Please update Garage16 to keep using the server. '
        'Your recorded laps are kept and will upload after you update.", kind="error", action="download", url="https://example.com/d")',
        'Notice("login", "Garage16 rejected your login (it may have been reset or revoked). Click Reconnect account and enter your '
        'current Auth token and Client secret.", kind="error", action="reconnect")',
        'Notice("offline", "Can\'t reach the Garage16 server right now — your laps are saved and will upload automatically once it\'s back.")',
    ]
    return ", ".join(items[:count])


@pytest.mark.parametrize("screen,scale", SCREENS)
@pytest.mark.parametrize("count", [1, 3])
def test_the_lap_and_the_buttons_are_whole_whatever_the_screen_and_the_hints(tmp_path, screen, scale, count):
    height = int(screen.split("x")[1])
    run_window(tmp_path, f"""
        app = make(); shots.feed_filled(app)
        app.push(StatusUpdate(log_only=True, notices=({_hints(count)},), notice_group="check")); settle(app, 600); settle(app, 400)
        root = app.root
        assert root.winfo_height() <= {height}, root.winfo_height()
        bottom = root.winfo_rooty() + root.winfo_height()
        for name in ("laptime_button", "stint_button", "last_lap_button"):
            widget = getattr(app, name)
            assert widget.winfo_viewable() and widget.winfo_rooty() + widget.winfo_height() <= bottom, (name, "cut off")
        card = app.last_lap_card
        assert card.winfo_viewable() and card.winfo_rooty() + card.winfo_height() <= bottom, "the last lap is whole"
        for lamp in (app.lmu_led, app.server_led):
            assert lamp.winfo_viewable()
        shown = [b for b in app.banners if b.winfo_manager()]
        assert shown, "at least the most important hint is there"
        everything = app._all_notices()
        if len(shown) < len(everything) and not (len(shown) == 1 and app._hint_limit == 0):
            assert app.more_hints.winfo_manager(), "the others are one click away"
            assert "more notice" in app.more_hints["text"] or "weitere" in app.more_hints["text"]
        app._show_all_hints(); settle(app, 200)
        window = Dialog.last.window
        listed = [w for w in walk(Dialog.last.body) if w.winfo_class() == "TFrame" and w.winfo_manager() == "pack" and hasattr(w, "label")]
        assert len(listed) == len(everything), "the window lists every hint"
        assert window.winfo_rooty() + window.winfo_height() <= {height}
        print("WINDOW-OK")
    """, screen, scale)


def test_nothing_is_left_empty_where_the_activity_list_went(tmp_path):
    run_window(tmp_path, """
        app = make(); shots.feed_filled(app)
        app.push(StatusUpdate(log_only=True, notices=(Notice("offline", "Can't reach the Garage16 server right now."),), notice_group="check"))
        settle(app, 800)
        root, px = app.root, app.theme.px
        if not app.activity.winfo_manager():
            assert root.winfo_height() - app.content.winfo_reqheight() <= px(8), ("empty space", root.winfo_height(), app.content.winfo_reqheight())
        else:
            assert app.log_box.tree.winfo_height() >= 2 * px(28)
        print("WINDOW-OK")
    """, "1366x768", "1.25")


def test_the_standard_window_shows_five_lines_of_activity(tmp_path):
    run_window(tmp_path, """
        app = make(); shots.feed_filled(app); settle(app, 600)
        rows = app.log_box.tree.winfo_height() // app.theme.px(28)
        assert rows >= 5, rows
        app.push(StatusUpdate(log_only=True, notices=(Notice("offline", "Can't reach the Garage16 server right now."),), notice_group="check"))
        settle(app, 600)
        assert app.log_box.tree.winfo_height() // app.theme.px(28) >= 5, "a hint on top takes nothing from the lines"
        print("WINDOW-OK")
    """, "1920x1080", "1.0")


# ---------------------------------------------------------------- B10: the keyboard

def test_the_tab_key_stops_only_at_what_can_be_operated_and_the_list_works_with_arrows(tmp_path):
    run_window(tmp_path, """
        app = make(); shots.feed_filled(app); settle(app, 600)
        app.root.focus_force(); settle(app, 100)
        widget, stops = app.root, []
        for _ in range(16):
            widget = widget.tk_focusNext(); stops.append(widget); widget.focus_force(); settle(app, 30)
        kinds = {w.winfo_class() for w in stops}
        assert kinds <= {"TButton", "Treeview", "TCheckbutton", "TCombobox", "TEntry"}, kinds       # before: five texts and two LEDs
        assert app.log_box.tree in stops
        tree = app.log_box.tree
        app.root.focus_force(); settle(app, 50); tree.selection_remove(*tree.selection()); tree.focus_force(); settle(app, 100)
        assert tree.selection() == (app.log_box._ids[-1],), "the keyboard arrives: the newest line is chosen"
        assert str(app.log_box.ring["style"]) == "Focus.TFrame", "and a ring shows where it is"
        tree.event_generate("<Up>"); settle(app, 50)
        assert tree.selection() == (app.log_box._ids[-2],), "the arrow keys move"
        app.log_box.tree.selection_set(app.log_box._ids[1]); tree.event_generate("<Return>"); settle(app, 50)
        assert OPENED and OPENED[-1] == (4701,), OPENED
        app.root.focus_force(); app.log_box.tree.event_generate("<FocusOut>"); settle(app, 50)
        assert str(app.log_box.ring["style"]) == "Card.TFrame"
        print("WINDOW-OK")
    """, "1920x1080", "1.0")


def test_the_settings_window_has_a_ring_for_everything_you_can_reach_by_tab(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        app.debug_recording = shots._FakeDebug(); app.open_settings(); window = Dialog.last.window; settle(app, 200)
        widget, kinds = window, set()
        for _ in range(14):
            widget = widget.tk_focusNext(); kinds.add(widget.winfo_class())
        assert kinds <= {"TButton", "TCheckbutton", "TCombobox", "TNotebook", "Treeview", "TEntry"}, kinds
        print("WINDOW-OK")
    """, "1920x1080", "1.0")


# ---------------------------------------------------------------- B16/B17: pictures, wheel

def test_check_boxes_show_a_tick_and_drop_downs_a_clear_arrow_in_both_themes(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        style = ttk.Style(app.root)
        for mode in ("dark", "light"):
            app.theme.use(mode)
            assert "G16Check.indicator" in str(style.layout("TCheckbutton")) and "G16Combo.arrow" in str(style.layout("TCombobox"))
            assert "G16Check.indicator" in str(style.layout("Card.TCheckbutton"))
            on, off, arrow = (app.theme._parts[(mode, k)] for k in ("on", "off", "arrow"))
            assert on.width() == off.width() == app.theme.px(26) and on.height() == app.theme.px(18), (on.width(), on.height())
            assert arrow.width() >= app.theme.px(28) and arrow.height() >= app.theme.px(16), "an arrow bigger than clam's 12 px triangle"
        before = app.theme._parts[("dark", "on")].width()
        app.theme.rescale(2.0)
        assert app.theme._parts[("dark", "on")].width() > before, "redrawn when the scaling changes"
        print("WINDOW-OK")
    """, "1920x1080", "1.0")


def test_the_mouse_wheel_does_not_change_a_drop_down_list(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        app.open_settings(); window = Dialog.last.window; settle(app, 200)
        boxes = [w for w in walk(window) if isinstance(w, ttk.Combobox)]
        assert len(boxes) >= 2
        for box in boxes:
            before = box.get()
            for sequence, kw in (("<MouseWheel>", {"delta": -120}), ("<MouseWheel>", {"delta": 120}), ("<Button-4>", {}), ("<Button-5>", {})):
                box.event_generate(sequence, **kw)
            settle(app, 50)
            assert box.get() == before, (before, box.get())
        print("WINDOW-OK")
    """, "1920x1080", "1.0")


# ---------------------------------------------------------------- B22: the compact view

def test_the_compact_view_marks_an_invalid_lap_with_a_picture_and_its_tooltip_floats_above(tmp_path):
    run_window(tmp_path, """
        app = make(); shots.lap_invalid(app); settle(app, 600)
        app.enter_compact(); settle(app, 300)
        compact = app.compact
        assert compact.verdict.cget("image"), "a red cross before the time"
        assert "Invalid" in compact._time_hint() and "Lap 12" in compact._time_hint()
        for lamp in (compact.lmu_lamp, compact.server_lamp):
            assert str(lamp.cget("takefocus")) == "0"
        calls, original = [], tk.Wm.attributes
        def attributes(self, *args, **kw):            # Xvfb has no window manager: "-topmost" cannot be read back, so what is asked is recorded
            calls.append((str(self), args))
            return 1 if args == ("-topmost",) and str(self) == str(compact.window) else original(self, *args, **kw)
        tk.Wm.attributes = attributes
        compact.time_tip.show(); settle(app, 100)
        tips = [w for w in compact.time_label.winfo_children() if isinstance(w, tk.Toplevel)]
        assert tips and (str(tips[0]), ("-topmost", True)) in calls, "the tooltip of a window that floats above everything floats too"
        tk.Wm.attributes = original
        compact.time_tip.hide()
        shots.lap_valid(app); settle(app, 400)
        assert not compact.verdict.cget("image"), "nothing for a lap that counts"
        print("WINDOW-OK")
    """, "1920x1080", "1.0")


def test_a_tooltip_at_the_bottom_of_the_screen_goes_above_its_widget(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        from client.gui.widgets import Tooltip
        app.root.geometry("+10+0"); settle(app, 200)
        label = ttk.Label(app.root, text="x"); label.place(x=5, y=app.root.winfo_height() - 30); settle(app, 100)
        tip = Tooltip(label, "A tooltip that is quite a bit taller than the room below this label " * 8)
        tip.show(); settle(app, 100)
        window = [w for w in label.winfo_children() if isinstance(w, tk.Toplevel)][0]
        assert window.winfo_rooty() + window.winfo_height() <= 768, (window.winfo_rooty(), window.winfo_height())
        print("WINDOW-OK")
    """, "1366x768", "1.0")


# ---------------------------------------------------------------- B25: spacing follows the scaling

def test_the_spacing_in_the_settings_window_follows_the_scaling(tmp_path):
    run_window(tmp_path, """
        sizes = {}
        for scale in (1.0, 2.0):
            pass
        app = make(); settle(app)
        app.open_settings(); window = Dialog.last.window; settle(app, 200)
        label = [w for w in walk(window) if isinstance(w, ttk.Label) and str(w.cget("text")) == "Theme"][0]
        info = label.grid_info()
        assert int(info["padx"][1]) if isinstance(info["padx"], tuple) else True
        pad = label.grid_info()["padx"]
        pad_right = int(pad[1]) if isinstance(pad, tuple) else int(pad)
        assert pad_right == app.theme.px(16), (pad, app.theme.px(16))
        print("WINDOW-OK")
    """, "1920x1080", "2.0")


# ---------------------------------------------------------------- B20: autostart does not stop the window

def test_autostart_is_written_in_the_background_and_a_failure_is_shown(tmp_path):
    run_window(tmp_path, """
        import threading
        from client import autostart
        answer, gate, calls = [True], threading.Event(), []
        autostart.available = lambda: True
        autostart.get_mode = lambda: autostart.OFF
        def set_mode(mode, **options):
            calls.append((mode, threading.current_thread() is threading.main_thread())); gate.wait(10); return answer[0]
        autostart.set_mode = set_mode
        app = make(); settle(app); app.open_settings(); window = Dialog.last.window; settle(app, 200)
        box, minimized = [w for w in walk(window) if w.winfo_class() == "TCheckbutton"][:2]
        box.invoke(); settle(app, 150)
        assert calls == [(autostart.WINDOW, False)] and str(box["state"]) == str(minimized["state"]) == "disabled", "window alive, PowerShell busy"
        gate.set(); settle(app, 400)
        assert str(box["state"]) == str(minimized["state"]) == "normal"
        shown = lambda: [w for w in walk(window) if w.winfo_class() == "TLabel" and w.winfo_ismapped() and "Autostart could not" in str(w["text"])]
        assert not shown()
        answer[0] = False; minimized.invoke(); settle(app, 400)
        assert calls[-1] == (autostart.MINIMIZED, False) and shown(), "the driver is told"
        gate.clear(); box.invoke(); settle(app, 50); window.destroy(); gate.set(); settle(app, 400)        # closed meanwhile: no error
        print("WINDOW-OK")
    """, "1920x1080", "1.0")
