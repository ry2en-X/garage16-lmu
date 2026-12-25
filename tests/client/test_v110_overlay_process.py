"""V1.1, overlays: the real process under Xvfb beside the real telemetry loop — it may crash, hang around for nobody, be moved."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import client.config as client_config
from client.overlays import manager as manager_module, presets, settings as settings_module
from client.overlays.hotkeys import EDIT, KEYS, SHOW, Hotkeys
from client.overlays.manager import FAILED, OFF, RESTARTING, RUNNING, OverlayManager
from client.overlays.settings import OverlaySettings
from tests.client.test_v106_window import run_window


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(client_config, "CONFIG_PATH", tmp_path / "client_config.json")


class Process:
    def __init__(self, *args, **kwargs):
        self.code, self.waited = None, []

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.code = 0

    def kill(self):
        self.code = -9


def _manager(**options):
    made, told, now = [], [], [100.0]

    def popen(command, **kwargs):
        made.append(Process())
        return made[-1]
    manager = OverlayManager(on_problem=told.append, popen=popen, clock=lambda: now[0], **options)
    return manager, made, told, now


# ------------------------------------------------------------------ the client's side

def test_nothing_is_on_and_nothing_runs_until_the_driver_wants_it():
    manager, made, _, _ = _manager()
    manager.start()
    assert manager.settings == OverlaySettings() and manager.settings.shown == ()
    assert not made and manager._area is None and manager._thread is None and manager.state == OFF
    manager.frame(object())                                    # not even looked at
    manager.change(manager.settings.switched("delta", True))
    assert len(made) == 1 and manager.state == RUNNING
    manager.change(manager.settings.switched("delta", False))
    assert manager.state == OFF and made[0].code is None and manager._live is None, "the window does not wait for it"
    manager.close()


def test_a_process_that_keeps_ending_is_left_off_and_the_driver_can_try_again():
    manager, made, told, now = _manager()
    manager.change(OverlaySettings(shown=("delta",)))
    for _ in range(3):
        made[-1].code = 1
        manager.look()
        assert manager.state == RESTARTING
        now[0] += 60
        manager.look()
        assert manager.state == RUNNING
    made[-1].code = 1
    manager.look()
    assert manager.state == FAILED and len(made) == 4 and told == [manager_module.STOPPED_TEXT] and manager._live is None
    now[0] += 600
    manager.look()
    assert len(made) == 4
    manager.change(manager.settings.switched("delta", False))
    manager.change(manager.settings.switched("delta", True))
    assert manager.state == RUNNING and len(made) == 5
    manager.close()


def test_a_frame_that_cannot_be_handed_over_is_never_an_error_for_the_recording():
    manager, _, _, _ = _manager()
    manager.change(OverlaySettings(shown=("delta",)))
    for _ in range(manager_module.MAX_FRAME_ERRORS + 5):
        manager.frame(SimpleNamespace())                       # no telemetry in it at all
    assert manager._live is None, "after some errors it is not tried any more"
    manager.close()
    manager.frame(SimpleNamespace())


def test_a_program_that_cannot_be_started_does_not_reach_the_window():
    def popen(command, **kwargs):
        raise OSError("no")
    manager = OverlayManager(popen=popen)
    manager.change(OverlaySettings(shown=("delta",)))
    assert manager.state == RESTARTING
    manager.close()


def test_settings_survive_and_nonsense_becomes_the_standard(tmp_path):
    chosen = OverlaySettings(shown=("inputs", "delta"), source="team_best", opacity=70, keys=False, by_session=True)
    settings_module.save(chosen)
    assert settings_module.load() == chosen
    (tmp_path / "overlays.json").write_text('{"shown": 3, "source": "x", "opacity": 7, "keys": 1}', encoding="utf-8")
    assert settings_module.load() == OverlaySettings()
    (tmp_path / "overlays.json").write_text("{", encoding="utf-8")
    assert settings_module.load() == OverlaySettings()


def test_compilations_follow_the_session_and_are_offered_when_complete():
    kinds = {session: presets.for_session(session).key for session in (0, 1, 4, 5, 8, 9, 10, 13)}
    assert kinds == {0: "training", 1: "training", 4: "training", 5: "qualifying", 8: "qualifying", 9: "training", 10: "race", 13: "race"}
    existing = ("delta", "inputs", "biggest_loss")
    assert [preset.key for preset in presets.offered(existing)] == ["training"]
    settings = OverlaySettings(shown=("inputs", "gone"))
    assert presets.shown_keys(settings, 10, existing) == ("inputs",)
    assert presets.shown_keys(OverlaySettings(by_session=True), 5, existing) == ("delta",)


def test_the_keys_with_a_stand_in_for_windows():
    import queue

    class User:
        def __init__(self):
            self.registered, self.messages = {}, queue.Queue()

        def RegisterHotKey(self, window, number, modifiers, key):
            if number == EDIT:
                return 0                                       # another program has it
            self.registered[number] = (modifiers & 0xF, key)
            return 1

        def UnregisterHotKey(self, window, number):
            self.registered.pop(number)

        def GetMessageW(self, message, window, low, high):
            what = self.messages.get(timeout=5)
            message._obj.message, message._obj.wParam = 0x0312, what or 0
            return 1 if what else 0

        def PostThreadMessageW(self, *_):
            self.messages.put(None)

        def SetTimer(self, window, number, milliseconds, function):
            return 77

        def KillTimer(self, window, number):
            assert number == 77

    user = User()
    keys = Hotkeys(user)
    keys.switch(True)
    user.messages.put(SHOW)
    assert keys.pressed.get(timeout=5) == SHOW
    assert user.registered == {SHOW: (0x4, KEYS[SHOW])} and keys.failed, "Shift alone: Ctrl and Alt drive the car"
    keys.switch(False)
    assert user.registered == {} and not keys.failed


def test_keys_the_old_process_still_holds_are_asked_for_again():
    """N8: after a crash of the client its overlay process lives on for up to 10 s with the keys."""
    import queue

    class User:
        def __init__(self):
            self.held, self.registered, self.messages, self.timers = True, set(), queue.Queue(), []

        def RegisterHotKey(self, window, number, modifiers, key):
            if self.held:
                return 0
            self.registered.add(number)
            return 1

        def UnregisterHotKey(self, window, number):
            self.registered.discard(number)

        def GetMessageW(self, message, window, low, high):
            what = self.messages.get(timeout=5)
            message._obj.message, message._obj.wParam = what, 0
            return 1 if what != 0x0012 else 0

        def PostThreadMessageW(self, thread, what, *_):
            self.messages.put(what)

        def SetTimer(self, window, number, milliseconds, function):
            self.timers.append(milliseconds)
            return 5

        def KillTimer(self, window, number):
            self.timers.pop()

    import time
    user = User()
    keys = Hotkeys(user)
    keys.switch(True)
    user.messages.put(0x0113)                                  # still held
    until = time.monotonic() + 5
    while user.messages.qsize() or not user.timers:
        assert time.monotonic() < until
        time.sleep(0.01)
    assert keys.failed and user.timers and user.timers[0] >= 1000
    user.held = False
    user.messages.put(0x0113)
    while keys.failed or user.timers:
        assert time.monotonic() < until
        time.sleep(0.01)
    assert user.registered == {SHOW, EDIT}
    keys.switch(False)
    assert user.registered == set()


def test_switching_off_never_waits_and_a_stuck_process_is_ended_by_the_watching_thread():
    """N9: the settings window calls change(); it waited up to 4 s there."""
    manager, made, _, now = _manager()
    manager._watch = lambda: None                              # the rounds are made here
    on, off = OverlaySettings(shown=("delta",)), OverlaySettings()
    manager.change(on)
    made[0].wait = lambda timeout=None: pytest.fail("waited in the window's thread")
    manager.change(off)
    assert manager.state == OFF and manager._area.control.read().quit
    manager.look()
    manager.change(on)
    assert len(made) == 1 and manager.state == RESTARTING, "never two at once: both read the same area"
    manager.look()
    assert manager._area.control.read().quit and made[0].code is None
    now[0] += manager_module.END_WAIT_S
    manager.look()
    assert made[0].code == -9
    manager.look()
    assert len(made) == 2 and manager.state == RUNNING and not manager._area.control.read().quit
    manager.close()
    assert made[1].code == 0


# ------------------------------------------------------------------ the real process

def test_a_crash_of_the_overlay_process_does_not_stop_the_recording(tmp_path):
    run_window(tmp_path, f"""
        import os, signal
        from pathlib import Path
        from client.overlays import manager as manager_module
        from scripts.dev.overlay_benchmark import Run
        manager_module.RESTART_AFTER_S = (0.0, 0.0, 0.0)
        killed = []
        def every(second, manager):
            status = manager.status()
            due = second >= 4 if not killed else second >= 8 and len(killed) < 2       # a slow machine: wait for the new process
            if due and status is not None and status.pid not in killed:
                killed.append(status.pid)
                os.kill(status.pid, signal.SIGKILL)
        run = Run(Path({str(tmp_path)!r}), ("delta", "inputs"), 24, every)
        assert len(killed) == 2 and killed[0] != killed[1], killed
        moments = sorted(set(run.samples))
        assert max(b - a for a, b in zip(moments, moments[1:])) < 0.2, "the recording never stopped"
        assert run.lost <= 5, (run.lost, run.expected)          # a busy test machine loses single frames without any overlay, too
        assert run.manager._frame_errors == 0
        last = run.states[-1]
        assert last.pid not in killed and last.reference == 2 and last.fps > 20, last
        print("WINDOW-OK")
    """)


def test_the_process_ends_with_the_client(tmp_path):
    run_window(tmp_path, """
        import subprocess, sys, time
        from client.overlays import process as process_module
        from client.overlays.shared import Area
        from client.overlays.settings import OverlaySettings, save
        save(OverlaySettings(shown=("delta",)))
        area = Area.create()
        area.control.write(1, 0, 0, 0, 0, 0)
        process_module.LOST_AFTER_S = 1.0
        root = tk.Tk(); root.withdraw()
        began = time.monotonic()
        process_module.OverlayProcess(area, root).run()             # nobody gives a sign of life
        assert 0.9 < time.monotonic() - began < 5
        area.control.write(1, 0, 0, 0, 0, 0)
        child = subprocess.Popen([sys.executable, "-m", "client.main", "--overlays", area.name])
        end = time.monotonic() + 20
        while area.status.read() is None or area.status.read().pid != child.pid:
            assert time.monotonic() < end; time.sleep(0.1)
        area.control.write(2, 0, 0, 0, 0, 1)
        assert child.wait(5) == 0
        area.close()
        print("WINDOW-OK")
    """)


PROCESS = """
        import json, math
        from client.gui import placement
        from client.overlays import process as process_module, registry
        from client.overlays.demo import DemoView
        from client.overlays.reference import Loaded
        from client.overlays.settings import OverlaySettings, save, SETTINGS_FILE
        from client.overlays.shared import Area
        import client.config as config
        folder = config.CONFIG_PATH.parent
        save(OverlaySettings(shown=("delta", "inputs"), source="my_best"))
        area = Area.create()
        control = dict(beat=1, settings_serial=0, edit_serial=0, places_serial=0, edit=0, quit=0)
        def tell(**what):
            control.update(what); control["beat"] += 1
            area.control.write(*[control[name] for name in ("beat", "settings_serial", "edit_serial", "places_serial", "edit", "quit")])
        tell()
        class Loader:
            loaded = Loaded(state="ready")
            def load(self, context, in_the_pits=False): pass
        root = tk.Tk(); root.withdraw()
        now = [0.0]
        overlays = process_module.OverlayProcess(area, root, loader=Loader())
        moment = DemoView("my_best")
        number = [0]
        def step(**changes):
            number[0] += 1; now[0] += 3.0 if changes.pop("late", False) else 0.2
            if changes.pop("drive", True):
                area.state.write(*moment.state._replace(et=1000.0 + number[0], **changes))
            overlays.step(now[0])
        def alpha(key):
            return round(float(overlays.windows[key].window.attributes("-alpha")), 1)
"""


def test_windows_come_and_go_with_what_can_be_said(tmp_path):
    run_window(tmp_path, PROCESS + """
        from client.overlays.shared import OUT_LAP, PITS, SPUN
        step()
        delta = overlays.windows["delta"].overlay
        text = lambda item: delta.canvas.itemcget(item, "text")
        assert text(delta.message) == "No reference lap yet" and alpha("delta") == 0.9
        overlays.loader.loaded = Loaded(None, moment.references, "ready")
        step()
        assert text(delta.message) == "" and text(delta.number) == "−0.18" and "1:47.321" in text(delta.caption)
        for hidden in (OUT_LAP, SPUN):
            step(hidden=hidden)
            assert alpha("delta") == 0.0, hidden
        assert alpha("inputs") == 0.9, "after a spin the pedals are still true"
        step(hidden=PITS)
        assert alpha("delta") == alpha("inputs") == 0.9 and text(delta.number) == "−0.18", "in the pits an example"
        step(); assert alpha("delta") == 0.9
        step(late=True, drive=False); assert alpha("delta") == alpha("inputs") == 0.0, "old data"
        step(); overlays.hotkeys.pressed.put(1); step(); assert alpha("delta") == 0.0
        overlays.hotkeys.pressed.put(1); step(); assert alpha("delta") == 0.9
        save(OverlaySettings(shown=("inputs",), opacity=50)); tell(settings_serial=1); step()
        assert list(overlays.windows) == ["inputs"] and alpha("inputs") == 0.5
        def broken(view): raise RuntimeError("one overlay")
        overlays.windows["inputs"].overlay.draw = broken
        import logging; logging.disable(logging.CRITICAL)
        step(); assert alpha("inputs") == 0.0 and overlays.running
        print("WINDOW-OK")
    """)


def test_the_overlays_are_there_in_the_pits_but_not_in_the_menu_and_the_key_says_what_it_did(tmp_path):
    """V1.1.1.1: in the garage nothing was shown and Shift + F8 switched something nobody could see."""
    run_window(tmp_path, PROCESS + """
        from client.overlays.shared import MENU, PITS
        overlays.loader.loaded = Loaded(None, moment.references, "ready")
        press = lambda: overlays.hotkeys.pressed.put(1)
        shown = lambda: (alpha("delta"), alpha("inputs"))
        said = lambda: overlays.notice.text if float(overlays.notice.window.attributes("-alpha")) > 0 else None
        ON, OFF, LATER = "Overlays on", "Overlays off", "You see them as soon as you are in the car"
        window = overlays.windows["delta"]

        step(hidden=PITS); assert shown() == (0.9, 0.9) and said() is None, "in the pits without any key"
        tag = [window.canvas.itemcget(item, "text") for item in window.canvas.find_withtag("example") if window.canvas.type(item) == "text"]
        assert tag == ["Example"], "made-up numbers say so"
        step(); assert shown() == (0.9, 0.9) and not window.canvas.find_withtag("example"), "on track the real ones"
        step(hidden=PITS | MENU); assert shown() == (0.0, 0.0), "the garage menu"
        step(hidden=MENU); assert shown() == (0.0, 0.0), "the menu while the car is on track"
        step(hidden=PITS); assert shown() == (0.9, 0.9)
        step(hidden=PITS, late=True, drive=False); assert shown() == (0.0, 0.0), "paused: LMU's clock stands still"

        press(); step(hidden=PITS); assert shown() == (0.0, 0.0) and said() == (OFF, "")
        step(); assert shown() == (0.0, 0.0), "off is off, also on track"
        press(); step(); assert shown() == (0.9, 0.9) and said() == (ON, "")
        step(late=True, drive=False); assert said() is None, "gone after a moment"
        press(); step(hidden=MENU); assert said() == (OFF, "")
        press(); step(hidden=MENU); assert said() == (ON, LATER) and shown() == (0.0, 0.0), "the menu stays free"
        step(hidden=PITS); assert shown() == (0.9, 0.9)

        overlays.hotkeys.pressed.put(2); step(drive=False); press(); step(drive=False)
        assert overlays.editing and shown() == (1.0, 1.0) and not window.canvas.find_withtag("example") and said() == (ON, "")
        overlays.hotkeys.pressed.put(2); step()
        assert shown() == (0.9, 0.9), "the key in edit mode does not switch them off"
        print("WINDOW-OK")
    """)


def test_moving_resizing_and_a_screen_that_is_gone(tmp_path):
    run_window(tmp_path, PROCESS + """
        layout = folder / "overlays_layout.json"
        window = overlays.windows["delta"]
        def mouse(points):
            for name, (x, y) in points:
                window.canvas.event_generate(name, x=x, y=y, rootx=window.window.winfo_x() + x, rooty=window.window.winfo_y() + y); root.update()
        step(drive=False)
        before = (window.x, window.y)
        mouse([("<ButtonPress-1>", (50, 40)), ("<B1-Motion>", (90, 60)), ("<ButtonRelease-1>", (90, 60))])
        assert (window.x, window.y) == before and not layout.exists(), "only in edit mode"
        tell(edit=1, edit_serial=1); step(drive=False)
        assert overlays.editing and float(window.window.attributes("-alpha")) == 1.0, "also while LMU is closed"
        mouse([("<ButtonPress-1>", (50, 40)), ("<B1-Motion>", (90, 60)), ("<ButtonRelease-1>", (50, 40))])
        assert (window.x, window.y) == (before[0] + 40, before[1] + 20)
        width, height = window.overlay.width, window.overlay.height
        class At:                                                      # the corner
            pass
        event = At(); event.x, event.y, event.x_root, event.y_root = width - 3, height - 3, 500, 500
        window._press(event); event.x_root, event.y_root = 560, 530; window._motion(event); window._release(event)
        saved = json.loads(layout.read_text())["delta"]
        assert (saved["w"], saved["h"]) == (width + 60, height + 30) == (window.overlay.width, window.overlay.height)
        window.canvas.event_generate("<Motion>"); overlays.set_editing(False)
        step(); step(drive=False)
        again = process_module.OverlayWindow(root, registry.BY_KEY["delta"], overlays.look, saved, 90, lambda *a: None, lambda: None)
        assert (again.x, again.y, again.overlay.width) == (window.x, window.y, width + 60)

        # it was on a second screen, and that one is unplugged
        two = [(0, 0, 1600, 1400), (1600, 0, 3200, 900)]
        placement.screens_of = lambda root: two
        overlays.layout.put("delta", {**saved, "x": 2500, "y": 300}); step(late=True)
        assert (window.x, window.y) == (2500, 300)
        placement.screens_of = lambda root: two[:1]
        step(late=True)
        assert 0 <= window.x <= 1600 - window.overlay.width and 0 <= window.y < 1400 and window.overlay.width == width + 60
        tell(places_serial=1); step()
        assert not layout.exists() and window.overlay.width == width and (window.x, window.y) == before
        print("WINDOW-OK")
    """)


@pytest.mark.parametrize("language, theme", [("de", "dark"), ("en", "light")])
def test_the_tab(tmp_path, language, theme):
    run_window(tmp_path, f"""
        i18n.use_language({language!r})
        from client.overlays.manager import OverlayManager
        class Never:
            def poll(self): return None
            def wait(self, timeout=None): return 0
        overlays = OverlayManager(popen=lambda *a, **k: Never())
        app = make(overlays=overlays)
        def look():
            window = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()][-1]
            tabs = [w for w in walk(window) if isinstance(w, ttk.Notebook)][0]
            assert tabs.tab(tabs.select(), "text") == "Overlays (Beta)"
            page = tabs.nametowidget(tabs.select())
            boxes = [w for w in walk(page) if isinstance(w, ttk.Checkbutton)]
            assert [b["text"] for b in boxes][:2] == (["Delta", "Eingaben"] if {language!r} == "de" else ["Delta", "Inputs"])
            assert not boxes[0].instate(["selected"]) and overlays.state == "off"
            boxes[1].invoke(); assert overlays.settings.shown == ("inputs",) and overlays.state == "running"
            assert boxes[1].instate(["selected"])
            choices = [w for w in walk(page) if isinstance(w, ttk.Combobox)]
            assert choices[0].current() == 1, "the preview shows what was switched on"
            choices[1].current(3); choices[1].event_generate("<<ComboboxSelected>>"); app.root.update()
            assert overlays.settings.source == "garage16_best"
            for w in walk(page):
                if isinstance(w, (ttk.Label, ttk.Button, ttk.Checkbutton)) and w.winfo_viewable():
                    assert w.winfo_width() >= w.winfo_reqwidth(), w["text"]
            boxes[1].invoke(); assert overlays.state == "off"
            window.destroy(); app.root.after(50, app.root.quit)
        app.root.after(500, look)
        app.open_settings("overlays")
        app.root.mainloop()
        overlays.close()
        print("WINDOW-OK")
    """, GARAGE16_THEME=theme)
