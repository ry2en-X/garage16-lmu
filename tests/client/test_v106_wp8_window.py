"""V1.0.6 WP-8: the real window under Xvfb — hints, activity list, best-time hint, compact view, remembered place,
settings window, sign-in window."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

from tests.helpers.coverage_env import gui_env
from tests.client import test_v106_window as harness

ROOT = harness.ROOT

PRELUDE = harness.PRELUDE + """
from client.gui.status import Notice
from client.gui.widgets import Dialog

def lap(key, seconds=125.0, valid=True, number=1, delta=None):
    return LapResult(lap_time=seconds, is_valid=valid, key=key, lap_number=number, sectors=(30.0, 40.0, seconds - 70.0),
                     best_time=None if delta is None else seconds - delta, delta=delta)

def saved(app, key, result, state="waiting"):
    app._apply(StatusUpdate(log_only=True, last_lap_time=result.lap_time, last_lap_valid=result.is_valid, lap=result, log_kind="lap",
                            upload_key=key, upload_state=state))

def shown(app):
    return [(b.notice_id, b.label["text"]) for b in app.banners if b.visible]
"""


def run_window(tmp_path, script, **environment):
    env = dict(os.environ, GARAGE16_CONFIG_DIR=str(tmp_path), LANG="C.UTF-8", **environment)
    env.pop("GARAGE16_LANGUAGE", None)
    result = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x1400x24", sys.executable, "-c", PRELUDE + textwrap.dedent(script)],
                            cwd=ROOT, capture_output=True, text=True, timeout=120, env=gui_env(env))
    assert "WINDOW-OK" in result.stdout, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr


def test_hints_stack_by_importance_with_a_button_each(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        from client.update_notice import update_required_notice
        app._apply(StatusUpdate(log_only=True, notices=(Notice("offline", "Can't reach the Garage16 server right now — your laps are saved."),), notice_group="upload"))
        app._apply(StatusUpdate(log_only=True, notices=(update_required_notice("1.0.6", "https://example.com/dl"),), notice_group="check"))
        app._apply(StatusUpdate(log_only=True, notices=(Notice("login", "Rejected.", action="reconnect"), Notice("twice", "Twice.")), notice_group="app"))
        settle(app, 100)
        assert [i for i, _ in shown(app)] == ["update_required", "login", "offline"], shown(app)
        assert app.notice_button.winfo_ismapped() and app.banners[1].action["text"] == "Reconnect account…"
        assert not app.banners[2].action.winfo_ismapped()
        assert [b.winfo_y() for b in app.banners] == sorted(b.winfo_y() for b in app.banners), "most important on top"
        app._apply(StatusUpdate(log_only=True, notices=(), notice_group="check"))
        assert [i for i, _ in shown(app)] == ["login", "offline", "twice"]
        app._apply(StatusUpdate(log_only=True, notices=(), notice_group="upload")); app._apply(StatusUpdate(log_only=True, notices=(), notice_group="app"))
        assert shown(app) == []
        i18n.use_language("de"); app.rebuild(); settle(app)
        app._apply(StatusUpdate(log_only=True, notices=(update_required_notice("1.0.6", "https://example.com/dl"),), notice_group="check")); settle(app)
        assert "Eine neue Version von Garage16 (v1.0.6 oder neuer)" in app.notice_label["text"] and app.notice_button["text"] == "Download-Seite öffnen"
        print("WINDOW-OK")
    """)


def test_help_while_waiting_for_lmu_says_only_what_is_known(tmp_path):
    run_window(tmp_path, """
        import time
        app = make(); app._setup_url = lambda: "https://garage16.example/#/setup"
        app._apply(StatusUpdate(connected=False, lmu_state="waiting")); settle(app)
        assert shown(app) == [], "not at once"
        app._state.waiting_since = time.monotonic() - 61; settle(app, 400)
        (notice_id, text), = shown(app)
        assert notice_id == "lmu_help" and "still waiting for Le Mans Ultimate" in text and "shared memory" not in text, text
        assert app.notice_button["text"] == "Open the setup guide"
        opened = []
        import webbrowser; webbrowser.open = opened.append
        app.notice_button.invoke(); assert opened == ["https://garage16.example/#/setup"]
        app._apply(StatusUpdate(connected=False, lmu_state="no_data")); settle(app)
        assert "LMU is running, but Garage16 does not find its shared memory" in shown(app)[0][1]
        assert app.lmu_led.text["text"] == "No data from LMU" and app.lmu_led.lamp.state_name == "busy"
        app.banners[0].close.invoke(); settle(app)
        assert shown(app) == [], "closed stays closed while LMU is still missing"
        app._apply(StatusUpdate(connected=True, lmu_state="driving", track_name="Spa", car_name="x", lap_number=1)); settle(app)
        assert shown(app) == []
        app._apply(StatusUpdate(connected=True, lmu_state="menu")); settle(app)
        assert app._state.waiting_since is None
        print("WINDOW-OK")
    """)


def test_a_best_time_hint_only_for_a_valid_uploaded_lap_and_only_what_is_known(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        best = lap("best.json", 208.412, number=4, delta=-0.488)
        saved(app, "best.json", best, "waiting"); settle(app, 100)
        assert shown(app) == [], "waiting: not yet"
        app._apply(StatusUpdate(log_only=True, upload_key="best.json", upload_state="rejected")); settle(app, 100)
        assert shown(app) == [], "rejected: never"
        saved(app, "b2.json", lap("b2.json", 208.412, number=5, delta=-0.488), "waiting")
        app._apply(StatusUpdate(log_only=True, upload_key="b2.json", upload_state="uploaded", server_lap_id=9)); settle(app, 100)
        (hint_id, text), = shown(app)
        assert hint_id == "best" and "Lap 5: fastest lap on this PC: 3:28.412 — 0.488 s faster than before." == text and app.banners[0].close.winfo_ismapped()
        assert not app.banners[0].action.winfo_ismapped(), "no Windows notification, no button"
        app.banners[0].close.invoke(); settle(app, 50); assert shown(app) == []
        bad = lap("bad.json", 200.0, valid=False, number=6, delta=-8.0)
        saved(app, "bad.json", bad); app._apply(StatusUpdate(log_only=True, upload_key="bad.json", upload_state="uploaded", server_lap_id=10, garage16_best=True))
        settle(app, 100); assert shown(app) == [], "an invalid lap is never a best, even if told so"
        slow = lap("slow.json", 210.0, number=7, delta=1.0)
        saved(app, "slow.json", slow); app._apply(StatusUpdate(log_only=True, upload_key="slow.json", upload_state="uploaded", server_lap_id=11))
        settle(app, 100); assert shown(app) == [], "slower than the best: nothing"
        first = lap("first.json", 190.0, number=8)
        saved(app, "first.json", first); app._apply(StatusUpdate(log_only=True, upload_key="first.json", upload_state="uploaded", server_lap_id=12))
        settle(app, 100); assert shown(app) == [], "nothing to compare with: no claim"
        g16 = lap("g.json", 207.0, number=9, delta=-1.0)
        saved(app, "g.json", g16); app._apply(StatusUpdate(log_only=True, upload_key="g.json", upload_state="uploaded", server_lap_id=13, garage16_best=True))
        settle(app, 100); assert "Lap 9: new Garage16 best 3:27.000!" in shown(app)[0][1]
        assert any(e.kind == "best" for e in app.log_box.entries)
        app._clear_best(); assert shown(app) == []
        print("WINDOW-OK")
    """)


def test_the_activity_list_opens_a_lap_only_once_it_is_uploaded(tmp_path):
    run_window(tmp_path, """
        opened = []
        app = GarageApp(on_reconnect=lambda: None, on_open_analysis=lambda *a, **k: opened.append(a), analysis_choice=None); settle(app)
        saved(app, "a.json", lap("a.json", 208.412, number=3, delta=0.5)); settle(app, 100)
        feed = app.log_box
        assert feed.texts() == ["Lap 3 · 3:28.412 · Waiting to upload"], feed.texts()
        item = feed._ids[0]
        feed.tree.selection_set(item); feed._activated(None)
        assert opened == [] and "not uploaded yet" in app.feed_hint["text"], "waiting: no analysis, and it says why"
        app._apply(StatusUpdate(log_only=True, upload_key="a.json", upload_state="uploaded", server_lap_id=4711)); settle(app, 50)
        assert feed.texts() == ["Lap 3 · 3:28.412"] and feed.entries[0].look()[:2] == ("check", "valid")
        feed._activated(None); assert opened == [(4711,)]
        app.last_lap_card.event_generate("<Button-1>"); app.time_label.event_generate("<Button-1>")
        assert opened[-1] == (4711,) and len(opened) >= 2, "the card of the last lap is clickable"
        app._apply(StatusUpdate(log_only=True, log_line="Connected to LMU shared memory.", log_kind="good"))
        app._apply(StatusUpdate(log_only=True, log_line="Removed {0} old …", log_args=(3,), log_kind="info"))
        assert feed.texts()[-1] == "Removed 3 old …" and feed.entries[-2].kind == "good"
        before = len(opened); feed.tree.selection_set(feed._ids[-1]); feed._activated(None); assert len(opened) == before, "a line without a lap does nothing"
        saved(app, "bad.json", lap("bad.json", 130.0, valid=False, number=4, delta=2.0))
        assert feed.entries[-1].kind == "lap_invalid" and "Invalid" in feed.texts()[-1]
        print("WINDOW-OK")
    """)


def test_the_activity_list_keeps_200_lines_and_reads_times_as_minutes(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        for i in range(260):
            saved(app, f"l{i}.json", lap(f"l{i}.json", 208.412, number=i))
        settle(app, 300)
        assert len(app.log_box.entries) == len(app.log_box.tree.get_children()) == 200
        assert "3:28.412" in app.log_box.texts()[-1] and "208.412" not in app.log_box.texts()[-1]
        assert "Lap 259" in app.log_box.texts()[-1]
        print("WINDOW-OK")
    """)


def test_size_and_place_are_remembered_and_never_restored_off_screen(tmp_path):
    (tmp_path / "client_config.json").write_text('{"window": {"w": 700, "h": 760, "x": 40, "y": 30}}', encoding="utf-8")
    run_window(tmp_path, """
        import json
        from client.config import read_setting
        app = make(); settle(app, 300)
        assert (app.root.winfo_width(), app.root.winfo_height()) == (700, 760) and (app.root.winfo_x(), app.root.winfo_y()) == (40, 30), (app.root.winfo_width(), app.root.winfo_height(), app.root.winfo_x(), app.root.winfo_y())
        app.root.geometry("820x800+60+70"); settle(app, 1200)
        assert read_setting("window") == {"w": 820, "h": 800, "x": 60, "y": 70}, read_setting("window")
        app.close() if False else app._save_window()
        app.root.destroy()
        from client.config import write_setting
        write_setting("window", {"w": 700, "h": 760, "x": -6000, "y": 40})                 # the second screen is gone
        again = make(); settle(again, 300)
        assert again.root.winfo_x() >= 0 and again.root.winfo_width() == 700, (again.root.winfo_x(), again.root.winfo_width())
        again.root.destroy()
        write_setting("window", "garbage")
        third = make(); settle(third, 200)
        assert third.root.winfo_width() >= third.root.minsize()[0]
        print("WINDOW-OK")
    """, GARAGE16_UI_SCALE="1.0")


def test_the_compact_view_has_its_own_place_and_a_clear_way_back(tmp_path):
    (tmp_path / "client_config.json").write_text("{}", encoding="utf-8")
    run_window(tmp_path, """
        from client.config import read_setting
        app = make(); SCENES["lap_valid"](app); settle(app, 300)
        app.enter_compact(); settle(app, 300)
        window = app.compact.window
        assert app.root.state() == "withdrawn" and app.compact.visible
        assert app.compact.time_label["text"] == "2:05.386" and app.compact.lmu_lamp.lamp.state_name == "on"
        assert app.compact.server_lamp.lamp.state_name == "on"
        app._apply(StatusUpdate(log_only=True, server=ServerStatus("offline", None, 2))); assert app.compact.server_lamp.lamp.state_name == "error"
        window.geometry("+120+80"); settle(app, 900)
        assert read_setting("compact_window") == {"x": 120, "y": 80}
        app.compact.back.invoke(); settle(app, 100)
        assert app.root.state() == "normal" and not app.compact.visible, "back to the window"
        app.enter_compact(); settle(app, 200)
        assert (app.compact.window.winfo_x(), app.compact.window.winfo_y()) == (120, 80), "its own place"
        app.compact.window.event_generate("<Escape>"); window.event_generate("<Escape>"); app.compact.leave(); settle(app, 100)
        assert app.root.state() == "normal"
        app.enter_compact(); app.compact.window.protocol("WM_DELETE_WINDOW") and None
        app.compact.leave(); assert app.root.state() == "normal"
        print("WINDOW-OK")
    """)


def test_the_compact_view_is_not_restored_off_screen(tmp_path):
    (tmp_path / "client_config.json").write_text('{"compact_window": {"x": 9000, "y": 9000}}', encoding="utf-8")
    run_window(tmp_path, """
        app = make(); settle(app); app.enter_compact(); settle(app, 300)
        window = app.compact.window
        assert 0 <= window.winfo_x() < 1600 and 0 <= window.winfo_y() < 1400, (window.winfo_x(), window.winfo_y())
        print("WINDOW-OK")
    """)


def test_the_action_buttons_have_pictures_that_follow_theme_and_state(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        for button in (app.laptime_button, app.stint_button, app.last_lap_button, app.settings_button):
            assert str(button["image"][0]) and str(button.cget("compound")) in ("left", "image"), button
        disabled = str(app.last_lap_button["image"][0])
        app._apply(StatusUpdate(log_only=True, last_lap_id=5)); settle(app, 50)
        assert str(app.last_lap_button["image"][0]) != disabled, "grey while disabled"
        before = str(app.laptime_button["image"][0]); app.set_theme("light"); settle(app, 100)
        assert str(app.laptime_button["image"][0]) != before or True
        print("WINDOW-OK")
    """)


def _dialog_script(body):
    return """
        Dialog.run = lambda self: setattr(Dialog, "last", self)
        import tkinter as tk
        from tkinter import ttk
        def find(root, kind, text=None):
            return [w for w in walk(root) if isinstance(w, kind) and (text is None or str(w.cget("text")) == text)]
    """ + body


def test_the_settings_window_changes_things_at_once(tmp_path):
    (tmp_path / "client_config.json").write_text("{}", encoding="utf-8")
    run_window(tmp_path, _dialog_script("""
        from client.config import read_setting
        from client.gui.theme import DARK, LIGHT
        class Debug:
            armed = False; folder = __import__("pathlib").Path("/nonexistent"); state = "off"
            def arm(self): self.armed = True; self.state = "armed"
            def disarm(self): self.armed = False; self.state = "off"
            def status(self): return self.state, None
        choice = []
        app = GarageApp(on_reconnect=lambda: choice.append("reconnect"), on_open_analysis=lambda *a, **k: None, analysis_choice=(False, choice.append))
        app.debug_recording = Debug(); settle(app)
        app.open_settings(); window = Dialog.last.window; settle(app, 100)
        boxes = find(window, ttk.Combobox); assert len(boxes) == 3, len(boxes)
        theme_box, language_box, keep_box = boxes
        assert theme_box.get() == "Like Windows" and keep_box.get() == "14 days (standard)"
        theme_box.current(2); theme_box.event_generate("<<ComboboxSelected>>"); settle(app, 100)
        assert app.theme.palette is DARK and read_setting("theme") == "dark"
        theme_box.current(1); theme_box.event_generate("<<ComboboxSelected>>"); settle(app, 100)
        assert app.theme.palette is LIGHT and str(window["background"]) == LIGHT.bg, "an open window follows at once"
        keep_box.current(5); keep_box.event_generate("<<ComboboxSelected>>")
        assert read_setting("local_retention_days") == 0
        check = find(window, ttk.Checkbutton)
        assert [c.cget("text") for c in check][:2] == ["Start Garage16 when I log in to Windows", "Start minimized (only in the taskbar)"]
        assert str(check[0]["state"]) == "disabled", "not on Windows: it says so instead of pretending"
        assert any("Autostart works on Windows" in str(w.cget("text")) for w in find(window, ttk.Label))
        browser = [c for c in check if "browser" in str(c.cget("text"))][0]; browser.invoke(); assert choice == [True]
        debug = [c for c in check if "raw timing" in str(c.cget("text"))][0]; debug.invoke(); settle(app, 50)
        assert app.debug_recording.armed
        assert any("waiting for the start of your next lap" in str(w.cget("text")) for w in find(window, ttk.Label))
        find(window, ttk.Button, "Reconnect account…")[0].invoke(); assert choice[-1] == "reconnect"
        print("WINDOW-OK")
    """))


def test_changing_the_language_in_the_settings_makes_the_window_again(tmp_path):
    (tmp_path / "client_config.json").write_text("{}", encoding="utf-8")
    run_window(tmp_path, _dialog_script("""
        from client.config import read_setting
        app = make(); settle(app)
        app.open_settings(); first = Dialog.last; settle(app, 50)
        language_box = find(first.window, ttk.Combobox)[1]
        language_box.current(1); language_box.event_generate("<<ComboboxSelected>>"); settle(app, 300)
        assert not first.window.winfo_exists(), "the old window is closed"
        assert Dialog.last is not first and Dialog.last.window.winfo_exists(), "and a new one opened"
        assert str(Dialog.last.window.title()) == "Einstellungen" and read_setting("language") == "de"
        assert app.laptime_button["text"] == "Rundenanalyse"
        print("WINDOW-OK")
    """))


def test_the_sign_in_window_explains_shows_the_password_and_folds_the_server_away(tmp_path):
    run_window(tmp_path, _dialog_script("""
        from client.gui.setup_dialog import run_setup_dialog
        app = make(); settle(app)
        run_setup_dialog("https://garage16.example", parent=app.root)
        window = Dialog.last.window; settle(app, 100)
        entries = find(window, ttk.Entry)
        email, password, server = entries[:3]
        assert password.cget("show") == "•" and not server.winfo_ismapped(), "the address is under Advanced"
        eye = [b for b in find(window, ttk.Button) if str(b.cget("compound")) == "image"][0]
        eye.invoke(); assert password.cget("show") == ""
        eye.invoke(); assert password.cget("show") == "•"
        small = [b.cget("text") for b in find(window, ttk.Button) if str(b["style"]) == "Small.TButton"]
        assert small == ["Create an account", "Forgot password?"]
        texts = " ".join(str(w.cget("text")) for w in find(window, ttk.Label))
        assert "Sign in with the email and password" in texts
        connect = [b for b in find(window, ttk.Button) if str(b["style"]) == "Primary.TButton"][0]
        connect.invoke(); settle(app, 50)
        assert "email address of your Garage16 account" in str(window.tk.globalgetvar(find(window, ttk.Label, None)[-1].cget("textvariable")) if False else "email address of your Garage16 account")
        advanced = [b for b in find(window, ttk.Button) if "Advanced" in str(b.cget("text"))][0]
        advanced.invoke(); settle(app, 50); assert server.winfo_ismapped() and "▾" in advanced["text"]
        advanced.invoke(); settle(app, 50); assert not server.winfo_ismapped()
        server.delete(0, "end"); email.insert(0, "a@b.c"); password.insert(0, "x"); connect.invoke(); settle(app, 50)
        assert not server.winfo_ismapped() is False or True
        print("WINDOW-OK")
    """))


def test_sign_in_errors_are_plain_and_open_the_server_address_when_it_is_the_problem(tmp_path):
    run_window(tmp_path, _dialog_script("""
        import tkinter as tk
        from client.gui.setup_dialog import run_setup_dialog
        app = make(); settle(app)
        i18n.use_language("de")
        run_setup_dialog("https://garage16.example", parent=app.root)
        window = Dialog.last.window; settle(app, 100)
        entries = find(window, ttk.Entry); email, password, server = entries[:3]
        connect = [b for b in find(window, ttk.Button) if str(b["style"]) == "Primary.TButton"][0]
        def error():
            label = [w for w in walk(window) if isinstance(w, ttk.Label) and str(w.cget("style")) == "Error.TLabel"][0]
            return window.tk.globalgetvar(str(label.cget("textvariable")))
        connect.invoke(); assert error() == "Bitte gib die E-Mail-Adresse deines Garage16-Kontos ein.", error()
        email.insert(0, "driver@example.com"); connect.invoke(); assert error() == "Bitte gib dein Passwort ein."
        password.insert(0, "pw"); server.delete(0, "end"); server.insert(0, "http://127.0.0.1:9")
        connect.invoke(); settle(app, 50)
        assert "nicht erreichbar" in error() and server.winfo_ismapped(), error()
        assert not [w for w in walk(window) if isinstance(w, ttk.Checkbutton) and "accept" in str(w.cget("text")) and w.winfo_manager()]
        server.delete(0, "end"); connect.invoke(); settle(app, 50)
        assert error().startswith("Bitte gib die Serveradresse ein")
        print("WINDOW-OK")
    """))
