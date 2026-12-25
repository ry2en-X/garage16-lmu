"""V1.0.6: the real main window under Xvfb — states, languages, themes, scaling, nothing cut off."""

from __future__ import annotations

import os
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
import queue, tkinter as tk
from tkinter import ttk
from client import i18n
from client.gui.app import GarageApp
from client.gui.status import LapResult, ServerStatus, StatusUpdate
from scripts.dev.client_screenshots import SCENES

def settle(app, ms=250):
    app.root.after(ms, app.root.quit); app.root.mainloop()

def walk(w):
    for c in w.winfo_children():
        yield c
        yield from walk(c)

def make(**kw):
    return GarageApp(on_reconnect=lambda: None, on_open_analysis=lambda *a, **k: None, analysis_choice=(False, lambda v: None), **kw)
"""


def run_window(tmp_path, script, **environment):
    env = dict(os.environ, GARAGE16_CONFIG_DIR=str(tmp_path), LANG="C.UTF-8", **environment)
    env.pop("GARAGE16_LANGUAGE", None)
    result = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x1400x24", sys.executable, "-c", PRELUDE + textwrap.dedent(script)],
                            cwd=ROOT, capture_output=True, text=True, timeout=120, env=gui_env(env))
    assert "WINDOW-OK" in result.stdout, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr


@pytest.mark.parametrize("scale", ["1.0", "1.5"])
@pytest.mark.parametrize("language", ["en", "de"])
def test_nothing_is_cut_off_in_any_state(tmp_path, language, scale):
    run_window(tmp_path, f"""
        i18n.use_language({language!r})
        app = make()
        for name, scene in SCENES.items():
            if name in ("settings", "settings_laps", "settings_debug", "hints_dialog", "login", "login_error", "login_advanced"):
                continue                               # their own windows (tests/client/test_v106_wp8_window.py)
            scene(app); settle(app, 350)
            for step in ("as it opens", "as small as it gets"):
                root, content = app.root, app.content
                assert content.winfo_width() >= content.winfo_reqwidth() and content.winfo_height() >= content.winfo_reqheight(), (name, step)
                for w in walk(content):
                    if isinstance(w, (ttk.Label, ttk.Button, ttk.Checkbutton)) and w.winfo_viewable():
                        assert w.winfo_width() >= w.winfo_reqwidth() and w.winfo_height() >= w.winfo_reqheight(), (name, step, w.cget("text"))
                width, height = root.minsize()
                root.geometry(f"{{width}}x{{height}}"); settle(app, 120)
        assert app.theme.scale == {scale}
        print("WINDOW-OK")
    """, GARAGE16_UI_SCALE=scale)


def test_the_cards_show_the_lap_and_only_what_is_known(tmp_path):
    run_window(tmp_path, """
        app = make()
        assert app.lmu_led.lamp.state_name == "off" and app.server_led.lamp.state_name == "busy"
        app._apply(StatusUpdate(connected=True, track_name="Circuit de la Sarthe", car_name="AF Corse #50", car_model="Ferrari 499P", session_type=10, lap_number=7))
        assert (app.track_label.full_text, app.car_label.full_text, app.session_label["text"], app.lap_label["text"]) == ("Le Mans", "Ferrari 499P", "Race", "7")
        assert app.track_label.tooltip.current_text() == "Circuit de la Sarthe" and app.car_label.tooltip.current_text() == "AF Corse #50"

        first = LapResult(lap_time=100.0, is_valid=True, key="a", lap_number=6, sectors=(30.0, None, None))
        app._apply(StatusUpdate(log_only=True, last_lap_time=100.0, last_lap_valid=True, lap=first))
        assert app.time_label["text"] == "1:40.000" and app.gap_label["text"] == "" and app.gap_text["text"] == "", "nothing to compare with"
        assert [c[1]["text"] for c in app.sectors.cells] == ["30.000", "—", "—"] and app._gap_hint() == ""
        assert app.lap_label["text"] == "7", "the finished lap does not touch the current one"
        assert app.upload_label["text"] == "Lap 6"
        app._apply(StatusUpdate(log_only=True, upload_key="another lap", upload_state="uploaded"))
        assert app.upload_label["text"] == "Lap 6", "news about another lap"
        app._apply(StatusUpdate(log_only=True, upload_key="a", upload_state="rejected"))
        assert app.upload_label["text"] == "Lap 6 · Not accepted by the server"

        best = LapResult(99.5, True, "b", 7, (29.9, 30.0, 39.6), (), 100.0, -0.5, (-0.1, 0.0, None))
        app._apply(StatusUpdate(log_only=True, last_lap_time=99.5, last_lap_valid=True, lap=best))
        assert app.gap_label["text"] == "−0.500" and app.time_label.instate(["selected"]) and "1:40.000" in app._gap_hint()
        assert [str(c[0]["style"]) for c in app.sectors.cells] == ["Best.Bar.TFrame", "Plain.Bar.TFrame", "Plain.Bar.TFrame"]
        assert [c[2]["text"] for c in app.sectors.cells] == ["−0.100", "+0.000", ""]

        bad = LapResult(99.0, False, "c", 8, (29.0, 30.0, 40.0), ("pit_lane",), 99.5, -0.5, (-0.9, 0.0, 0.4))
        app._apply(StatusUpdate(log_only=True, last_lap_time=99.0, last_lap_valid=False, lap=bad))
        assert app.verdict["text"] == "Invalid – Pit lane during the lap" and app.time_label.instate(["!selected", "invalid"])
        assert str(app.sectors.cells[0][0]["style"]) == "Plain.Bar.TFrame", "a sector of an invalid lap is no best"

        app._apply(StatusUpdate(connected=False, lmu_state="waiting"))
        assert app.lmu_led.lamp.state_name == "busy" and app.lmu_led.text["text"] == "Waiting for LMU"
        app._apply(StatusUpdate(log_only=True, server=ServerStatus("offline", None, 2)))
        assert app.server_led.lamp.state_name == "error" and app.server_led.text["text"] == "Not reachable" and "2 laps waiting" in app.server_led.tooltip.text
        print("WINDOW-OK")
    """)


def test_on_a_small_screen_the_activity_list_gives_way_first(tmp_path):
    run_window(tmp_path, """
        app = make(); SCENES["update_needed"](app); settle(app, 350)
        assert app.activity.winfo_ismapped()
        app.root.geometry(f"{app.root.winfo_width()}x{app.root.minsize()[1]}"); settle(app)
        assert not app.activity.winfo_ismapped() and app.content.winfo_reqheight() <= app.root.winfo_height()
        assert app.root.minsize()[1] <= 1080 / 1.5 - 80, "fits a 1080p screen at 150 %, even with a banner"
        app.root.geometry("700x900"); settle(app)
        assert app.activity.winfo_ismapped()
        print("WINDOW-OK")
    """)


def test_the_window_also_fits_with_the_wide_fallback_font(tmp_path):
    """V1.1: the row of waiting laps fitted with one machine's fonts and was 2 pixels too high with another's (GitHub's)."""
    fonts = Path("/usr/share/fonts/truetype/dejavu")
    if not fonts.is_dir():
        return                                       # no such font here: the test above already ran with what there is
    conf = tmp_path / "fonts.conf"
    conf.write_text(f'<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig><dir>{fonts}</dir>'
                    f"<cachedir>{tmp_path / 'fontcache'}</cachedir></fontconfig>", encoding="utf-8")
    run_window(tmp_path, """
        app = make(); SCENES["update_needed"](app); settle(app, 350)
        assert app.root.minsize()[1] <= 1080 / 1.5 - 80 - 4, app.root.minsize()
        print("WINDOW-OK")
    """, FONTCONFIG_FILE=str(conf))


def test_language_and_theme_switch_while_running_and_are_kept(tmp_path):
    (tmp_path / "client_config.json").write_text('{"theme": "light"}', encoding="utf-8")
    run_window(tmp_path, """
        from client.config import read_setting
        from client.gui.theme import DARK, LIGHT
        app = make()
        assert app.theme.palette is LIGHT and str(app.root["background"]) == LIGHT.bg, "the saved choice"
        SCENES["lap_valid"](app); SCENES["update_needed"](app); settle(app, 350)
        before = (app.time_label["text"], app.verdict["text"], list(app.log_box.entries))
        image = str(app.lmu_led.lamp["image"][0])
        app.set_theme("dark"); settle(app)
        assert app.theme.palette is DARK and str(app.root["background"]) == DARK.bg and read_setting("theme") == "dark"
        assert str(app.log_box.tree.tag_configure("text", "foreground")) == DARK.text, "the list follows"
        assert str(app.lmu_led.lamp["image"][0]) != image, "the lamp is drawn in the new palette"
        app.set_language("de"); settle(app)
        assert app.laptime_button["text"] == "Rundenanalyse" and app.verdict["text"] == "Gültig" and read_setting("language") == "de"
        assert (app.time_label["text"], "Valid", list(app.log_box.entries)) == before, "nothing was lost"
        assert str(app.last_lap_button["state"]) == "normal" and app.notice.visible and app.notice_button.winfo_ismapped()
        app.set_language("en"); settle(app)
        assert app.laptime_button["text"] == "LapTime Analyzer"
        print("WINDOW-OK")
    """)


def test_moving_to_a_screen_with_another_scaling_enlarges_everything(tmp_path):
    run_window(tmp_path, """
        from client.gui import windows
        app = make(); SCENES["lap_valid"](app); settle(app, 350)
        width, font = app.root.winfo_width(), app.theme.font("G16Time").measure("2:05.386")
        windows.dpi_of = lambda window: 144
        windows.mouse_button_is_down = lambda: True
        app._check_scaling()
        assert app.theme.scale == 1.0 and app._dpi_timer is not None, "still being dragged: later"
        windows.mouse_button_is_down = lambda: False
        settle(app, 500)
        assert app.theme.scale == 1.5 and app.root.winfo_width() == round(width * 1.5)
        assert 1.4 < app.theme.font("G16Time").measure("2:05.386") / font < 1.6 and app.time_label["text"] == "2:05.386"
        windows.dpi_of = lambda window: None
        app._check_scaling()
        assert app.theme.scale == 1.5
        print("WINDOW-OK")
    """)


def test_the_window_survives_a_bad_update_and_old_lines_go(tmp_path):
    run_window(tmp_path, """
        app = make()
        app.push(StatusUpdate(log_only=True, server=ServerStatus("no such state")))
        for i in range(250):
            app.push(StatusUpdate(log_only=True, log_line=f"line {i}"))
        settle(app, 500)
        text = app.log_box.texts()
        assert len(app.log_box.entries) == len(app.log_box.tree.get_children()) == 200 and text[0] == "line 50" and text[-1] == "line 249"
        print("WINDOW-OK")
    """.replace('app.push(StatusUpdate(log_only=True, server=ServerStatus("no such state")))',
                'import logging; logging.disable(50)\n        app.push(StatusUpdate(log_only=True, server=ServerStatus("no such state")))'))


def test_the_blocks_for_other_windows(tmp_path):
    """Banner, ElidedLabel, Tooltip, Dialog and the pulse, as client/gui/widgets.py describes them."""
    run_window(tmp_path, """
        from client.gui.theme import theme_of
        from client.gui.widgets import Banner, Card, Dialog, ElidedLabel, Lamp
        app = make(); settle(app)
        app.theme.animations = True                                     # whatever this PC prefers
        card = Card(app.page, "Title"); card.grid(row=9, column=0, sticky="ew")
        clicked = []
        banner = Banner(card.body, place=lambda b: b.pack(fill="x"))
        assert not banner.visible
        banner.show("Hello", "good", "Do it", lambda: clicked.append(1), closable=True); settle(app, 60)
        banner.action.invoke(); assert clicked == [1] and banner.visible
        banner.close.invoke(); assert not banner.visible
        banner.show("Again", "error"); settle(app, 60)
        assert banner.visible and not banner.action.winfo_ismapped() and not banner.close.winfo_ismapped()

        label = ElidedLabel(card.body, "Muted"); label.pack(fill="x")
        label.set("A very long name " * 20); settle(app, 60)
        assert label["text"].endswith("…") and label.winfo_reqwidth() < 100 and label.tooltip.current_text() == label.full_text
        label.set("Short"); settle(app, 60)
        assert label["text"] == "Short" and label.tooltip.current_text() == ""

        tip = app.server_led.tooltip; tip.show()
        assert tip._window is not None; tip.hide(); assert tip._window is None

        lamp = Lamp(card.body); lamp.pack(); lamp.set("busy"); steps = set()
        for _ in range(6):
            settle(app, 130); steps.add(lamp._step)
        assert len(steps) >= 3, "pulses"
        lamp.set("on"); assert lamp._timer is None
        try: lamp.set("blue")
        except ValueError: pass
        else: raise SystemExit("unknown state accepted")

        seen = []
        dialog = Dialog(app.root, "Settings")
        ttk.Label(dialog.body, text="Text").pack()
        save = dialog.add_button("Save", dialog.close, primary=True); cancel = dialog.add_button("Cancel", dialog.close)
        assert theme_of(dialog.body) is app.theme, "one theme for all windows"
        def look():
            seen.append((save.winfo_rootx() > cancel.winfo_rootx(), dialog.window.grab_current() is dialog.window)); save.invoke()
        app.root.after(150, look); dialog.run()
        assert seen == [(True, True)] and not dialog.window.winfo_exists()
        print("WINDOW-OK")
    """)
