"""V1.0.9: the icon in the notification area — against a stand-in for Windows that keeps a real message queue. The real
Windows: tests_windows/test_windows_real.py."""

from __future__ import annotations

import ctypes
import queue
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from client.gui import tray
from tests.client.test_v106_wp8_window import run_window

ICON = Path(__file__).resolve().parents[2] / "client" / "assets" / "garage16.ico"
CREATED = 0xC123
MENU = (("open", "Open"), ("compact", "Compact & small"), ("", ""), ("quit", "Quit"))
WINDOW, FIRST_ICON = 0x7FFF_0000_1234, 0x7FFF_0000_9000            # handles that do not fit into 32 bits


def _until(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return False


class FakeWindows:
    """user32, shell32, kernel32 and comctl32 as far as tray.py uses them. Explorer's side: .icon, .explorer_answers."""

    def __init__(self, dpi=96, version_4=True):
        self.user32 = self.shell32 = self.kernel32 = self.comctl32 = self
        self.messages: "queue.Queue[tuple]" = queue.Queue()
        self.dpi, self.takes_version_4 = dpi, version_4
        self.icon, self.explorer_answers = None, True
        self.calls, self.log, self.timers = [], [], []
        self.loaded, self.destroyed, self.choice, self.menu, self.menus_open = [], [], 0, [], 0
        self.procedure = None

    def send(self, message, wparam=0, lparam=0):
        self.messages.put((message, wparam, lparam))

    # --- the window
    def GetModuleHandleW(self, _name): return 0x400000

    def RegisterClassExW(self, reference):
        self.procedure = reference._obj.lpfnWndProc
        return 1

    def UnregisterClassW(self, name, _instance): self.log.append("unregistered")
    def RegisterWindowMessageW(self, name): return CREATED if name == "TaskbarCreated" else 0
    def CreateWindowExW(self, *arguments): return WINDOW
    def ChangeWindowMessageFilterEx(self, window, message, action, _x): self.log.append(("allowed", message)); return 1
    def PostMessageW(self, window, message, w, l): self.messages.put((message, w, l)); return 1
    def DefWindowProcW(self, *arguments): return 0

    def GetMessageW(self, reference, *_filter):
        message, w, l = self.messages.get(timeout=20)
        reference._obj.message, reference._obj.wParam, reference._obj.lParam = message, w, l
        return 0 if message == 0x0012 else 1

    def TranslateMessage(self, _m): return 0
    def DispatchMessageW(self, reference): return self.procedure(WINDOW, reference._obj.message, reference._obj.wParam, reference._obj.lParam)
    def DestroyWindow(self, window): self.procedure(window, 0x0002, 0, 0); return 1
    def PostQuitMessage(self, code): self.messages.put((0x0012, code, 0))
    def SetTimer(self, window, number, ms, _procedure): self.timers.append(ms); return 1

    # --- Explorer
    def Shell_NotifyIconW(self, what, reference):
        data = reference._obj
        assert data.cbSize == ctypes.sizeof(tray.NotifyIconData) and data.hWnd == WINDOW
        self.calls.append(what)
        if what == 4:
            return int(self.takes_version_4)
        if not self.explorer_answers:
            return 0
        if what == 2:
            self.icon = None
            return 1
        if (what == 0) == (self.icon is not None):
            return 0                                      # already there / not there
        self.icon = {"tip": bytes(memoryview(data.szTip)).decode("utf-16-le").split("\0")[0], "handle": data.hIcon, "flags": data.uFlags}
        return 1

    # --- the picture
    def FindWindowW(self, name, _title): return 7 if name == "Shell_TrayWnd" else 0
    def GetDpiForWindow(self, _window): return self.dpi
    def GetDpiForSystem(self): return 96
    def GetSystemMetricsForDpi(self, what, dpi): assert what == 49; return round(16 * dpi / 96)
    def GetSystemMetrics(self, what): return 16

    def LoadIconWithScaleDown(self, _instance, name, width, height, reference):
        assert Path(name).is_file() and width == height
        self.loaded.append(width)
        reference._obj.value = FIRST_ICON + len(self.loaded)
        return 0

    def LoadImageW(self, _instance, name, kind, width, height, flags):
        assert (kind, flags) == (1, 0x10)
        self.loaded.append(-width)
        return FIRST_ICON + len(self.loaded)

    def DestroyIcon(self, handle): self.destroyed.append(handle); return 1

    # --- the menu
    def CreatePopupMenu(self): self.menu = []; self.menus_open += 1; return 55
    def DestroyMenu(self, _menu): self.menus_open -= 1; return 1
    def AppendMenuW(self, _menu, flags, number, text): self.menu.append((flags, number, text)); return 1
    def SetMenuDefaultItem(self, _menu, number, _by): self.log.append(("bold", number)); return 1
    def GetCursorPos(self, reference): reference._obj.x, reference._obj.y = -300, 900; return 1
    def SetForegroundWindow(self, window): self.log.append("front"); return 1
    def EndMenu(self): self.log.append("menu ended"); return 1

    def TrackPopupMenu(self, _menu, flags, x, y, _r, window, _rect):
        self.log.append(("menu", flags, x, y))
        return self.choice() if callable(self.choice) else self.choice


@pytest.fixture
def icon():
    made = []

    def make(windows=None, **kw):
        windows, events = windows or FakeWindows(**kw), []
        one = tray.TrayIcon(ICON, events.append, calls=windows)
        made.append(one)
        return one, windows, events
    yield make
    for one in made:
        one.stop()
        assert one._thread is None or not one._thread.is_alive()


def test_the_structure_is_the_one_windows_expects():
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(tray.NotifyIconData) == 976 and tray.NotifyIconData.szTip.offset == 40


def test_a_long_tooltip_is_cut_without_half_a_character():
    assert tray.tip_units("a" * 127).decode("utf-16-le") == "a" * 127
    assert tray.tip_units("a" * 128).decode("utf-16-le") == "a" * 126 + "…"
    cut = tray.tip_units("a" * 125 + "\U0001F3C1" * 3).decode("utf-16-le")
    assert cut == "a" * 125 + "…"


def test_the_icon_appears_follows_the_status_and_goes(icon):
    one, windows, events = icon()
    assert one.start() and not one.start(), "one icon, however often it is asked for"
    assert _until(lambda: events == ["ready"]) and one.present
    assert windows.icon["flags"] == 0x87 and ("allowed", CREATED) in windows.log
    one.show("Garage16\nLMU: Verbunden", MENU)
    assert _until(lambda: windows.icon["tip"] == "Garage16\nLMU: Verbunden")
    changes = len(windows.calls)
    one.show("Garage16\nLMU: Verbunden", MENU)
    one.show("Garage16\nLMU: Verbunden", MENU[:1])
    time.sleep(0.05)
    assert len(windows.calls) == changes, "the same tooltip: nothing to tell Explorer"
    one.stop()
    assert windows.icon is None and not one.present and windows.log[-1] == "unregistered"
    assert windows.destroyed == [FIRST_ICON + 1] and events == ["ready"]
    one.stop()


def test_click_and_menu(icon):
    one, windows, events = icon()
    one.show("x", MENU)
    one.start()
    assert _until(lambda: "ready" in events)
    windows.send(tray._MSG_ICON, 0, 1 << 16 | 0x0400)
    windows.send(tray._MSG_ICON, 0, 1 << 16 | 0x0401)             # the keyboard: Enter on the icon
    windows.send(tray._MSG_ICON, 0, 1 << 16 | 0x0202)             # the plain mouse message that comes as well: not twice
    assert _until(lambda: events.count("open") == 2) and windows.log.count("front") == 2
    windows.choice = 103
    windows.send(tray._MSG_ICON, 0, 1 << 16 | 0x007B)
    assert _until(lambda: events[-1] == "quit")
    assert windows.menu == [(0, 100, "Open"), (0, 101, "Compact && small"), (0x800, 102, None), (0, 103, "Quit")]
    assert ("bold", 100) in windows.log and windows.menus_open == 0
    where = windows.log.index(("menu", 0x182, -300, 900))
    assert windows.log[where - 1] == "front", "without it the menu would not close when the driver clicks elsewhere"
    windows.choice = 0
    seen = len(events)
    windows.send(tray._MSG_ICON, 0, 1 << 16 | 0x007B)
    assert _until(lambda: sum(x[0] == "menu" for x in windows.log if isinstance(x, tuple)) == 2) and len(events) == seen, "closed without a choice"


def test_an_older_shell_sends_plain_mouse_messages(icon):
    one, windows, events = icon(version_4=False)
    one.show("x", MENU)
    one.start()
    assert _until(lambda: "ready" in events)
    windows.send(tray._MSG_ICON, 1, 0x0202)
    assert _until(lambda: events[-1] == "open")
    windows.choice = 101
    windows.send(tray._MSG_ICON, 1, 0x0205)
    assert _until(lambda: events[-1] == "compact")


def test_explorer_starts_again_and_the_icon_comes_back(icon):
    one, windows, events = icon()
    one.start()
    assert _until(lambda: "ready" in events)
    windows.icon = None                                           # Explorer ended …
    windows.send(CREATED)                                         # … and is back
    assert _until(lambda: windows.icon is not None) and _until(lambda: one.present)
    assert events == ["ready"], "the window was never out of reach: nothing to tell"
    windows.send(CREATED)                                         # also sent when only the scaling changed: the icon is still there
    windows.send(0x0400 + 77)
    assert _until(windows.messages.empty) and one.present and events == ["ready"]


def test_a_lost_icon_is_noticed_told_and_made_again(icon):
    one, windows, events = icon()
    one.start()
    assert _until(lambda: "ready" in events) and windows.timers[-1] == tray.CHECK_S * 1000
    windows.icon, windows.explorer_answers = None, False
    windows.send(0x0113)
    assert _until(lambda: events == ["ready", "lost"]) and not one.present
    assert windows.timers[-1] == tray.RETRY_S * 1000
    windows.explorer_answers = True
    windows.send(0x0113)
    assert _until(lambda: events == ["ready", "lost", "ready"]) and one.present


def test_right_after_signing_in_explorer_is_not_ready_yet(icon):
    one, windows, events = icon()
    windows.explorer_answers = False
    one.start()
    assert _until(lambda: windows.timers)
    for _ in range(tray.QUICK_TRIES + 2):
        windows.send(0x0113)
    assert _until(lambda: windows.timers[-1] == tray.CHECK_S * 1000), "after a minute it asks less often"
    assert events == [] and not one.present
    windows.explorer_answers = True
    windows.send(0x0113)
    assert _until(lambda: events == ["ready"])


@pytest.mark.parametrize("dpi,size", [(96, 16), (120, 20), (144, 24), (168, 28), (192, 32)])
def test_the_picture_has_the_size_of_the_taskbars_scaling(icon, dpi, size):
    one, windows, events = icon(dpi=dpi)
    one.start()
    assert _until(lambda: "ready" in events) and windows.loaded == [size]


def test_another_scaling_brings_another_picture_and_the_old_one_is_freed(icon):
    windows = FakeWindows()
    windows.comctl32 = None                                       # version 5 of that library
    one, windows, events = icon(windows)
    one.start()
    assert _until(lambda: "ready" in events) and windows.loaded == [-16]
    windows.dpi = 192
    windows.send(0x02E0)
    assert _until(lambda: windows.loaded == [-16, -32]) and _until(lambda: windows.destroyed == [FIRST_ICON + 1])
    assert windows.icon["handle"] == FIRST_ICON + 2


def test_closing_from_outside_ends_the_program_and_takes_the_icon_along(icon):
    one, windows, events = icon()
    one.start()
    assert _until(lambda: "ready" in events)
    windows.send(0x0010)
    assert _until(lambda: events[-1] == "quit") and windows.icon is not None, "the window decides, not this one"
    windows.send(0x0016, 0)
    windows.send(0x0016, 1)                                       # signing out, or the installer
    assert _until(lambda: windows.icon is None) and events == ["ready", "quit", "quit"]


def test_stopping_while_the_menu_is_open(icon):
    one, windows, events = icon()
    one.show("x", MENU)
    one.start()
    assert _until(lambda: "ready" in events)

    def stop_meanwhile():                                         # the menu has a message loop of its own
        windows.procedure(WINDOW, tray._MSG_ICON, 0, 1 << 16 | 0x007B)
        windows.procedure(WINDOW, tray._MSG_STOP, 0, 0)
        return 0
    windows.choice = stop_meanwhile
    windows.send(tray._MSG_ICON, 0, 1 << 16 | 0x007B)
    one._thread.join(5)
    assert not one._thread.is_alive() and "menu ended" in windows.log and windows.icon is None
    assert sum(x[0] == "menu" for x in windows.log if isinstance(x, tuple)) == 1, "no second menu above the first"


def test_a_failure_never_reaches_the_program(icon, monkeypatch):
    one, windows, events = icon()
    windows.RegisterClassExW = lambda _c: 0
    assert one.start() and _until(lambda: not one._thread.is_alive()) and not one.present and events == []
    one, windows, events = icon()
    windows.CreateWindowExW = lambda *a: 0
    assert one.start() and _until(lambda: not one._thread.is_alive()) and not one.present
    one, windows, events = icon()
    windows.LoadIconWithScaleDown, windows.LoadImageW = (lambda *a: -1), (lambda *a: 0)
    one.start()
    assert _until(lambda: events == ["ready"]), "an icon without a picture is still the way back"
    windows.Shell_NotifyIconW = lambda *a: 1 / 0
    windows.send(0x0113)
    time.sleep(0.05)
    assert one._thread.is_alive(), "an error in one message does not end the thread"
    windows.Shell_NotifyIconW = lambda *a: 0

    def broken(*_a):
        raise OSError("message loop")
    windows.GetMessageW = broken
    windows.send(0x0400 + 5)
    assert _until(lambda: not one._thread.is_alive()) and events[-1] == "lost", "the window has to come back"
    assert tray.TrayIcon(None, events.append, calls=windows).start() is False
    monkeypatch.setattr(tray, "windows_calls", lambda: 1 / 0)
    monkeypatch.setattr(tray.sys, "platform", "win32")
    assert tray.TrayIcon(ICON, events.append).start() is False


def test_stopped_before_its_window_exists(icon):
    one, windows, events = icon()
    create = windows.CreateWindowExW

    def slow(*arguments):
        time.sleep(0.2)
        return create(*arguments)
    windows.CreateWindowExW = slow
    one.start()
    one.stop()
    assert not one._thread.is_alive() and events == [] and windows.icon is None


@pytest.mark.skipif(sys.platform == "win32", reason="a stand-in; the real one: tests_windows/")
def test_elsewhere_there_is_no_icon_and_every_signature_is_given(monkeypatch):
    assert tray.TrayIcon(ICON, print).start() is False

    class Library:
        def __init__(self, name, **_kw): self.name = name

        def __getattr__(self, function):
            if function in ("GetDpiForSystem", "LoadIconWithScaleDown"):
                raise AttributeError(function)
            made = SimpleNamespace()
            setattr(self, function, made)
            return made
    monkeypatch.setattr(ctypes, "WinDLL", Library, raising=False)
    calls = tray.windows_calls()
    assert calls.comctl32 is None, "the old common controls: LoadImageW is used"
    signed = {name: f for library in (calls.user32, calls.shell32, calls.kernel32) for name, f in vars(library).items() if name != "name"}
    assert len(signed) >= 28 and all(hasattr(f, "argtypes") and hasattr(f, "restype") for f in signed.values())
    assert signed["CreateWindowExW"].restype is signed["LoadImageW"].restype is ctypes.c_void_p and len(signed["CreateWindowExW"].argtypes) == 12
    assert len(signed["TrackPopupMenu"].argtypes) == 7 and signed["DefWindowProcW"].restype is ctypes.c_ssize_t


# ------------------------------------------------------------------ the window and its icon

APP = """
        import json, pathlib, os
        from client.gui import tray
        settings = pathlib.Path(os.environ["GARAGE16_CONFIG_DIR"]) / "client_config.json"
        def setting(**values): settings.write_text(json.dumps(values), encoding="utf-8")
        class Icon:
            works, present, last = True, True, None
            def __init__(self, icon_file, on_event):
                assert icon_file.name == "garage16.ico"
                self.tell, self.shown, self.stops = on_event, [], 0; Icon.last = self
            def start(self): return self.works
            def show(self, tooltip, menu): self.shown.append((tooltip, menu))
            def stop(self): self.stops += 1
        def event(app, name): Icon.last.tell(name); settle(app, 450)

        # Xvfb has no window manager, and without one Tk cannot minimise: the states as Windows has them
        real = {name: getattr(tk.Wm, "wm_" + name) for name in ("iconify", "deiconify", "withdraw", "state")}
        def iconify(w): real["withdraw"](w); w._iconic = True
        def deiconify(w): w._iconic = False; real["deiconify"](w)
        def withdraw(w): w._iconic = False; real["withdraw"](w)
        def state(w, newstate=None): return "iconic" if getattr(w, "_iconic", False) else real["state"](w, newstate)
        tk.Wm.iconify, tk.Wm.deiconify, tk.Wm.withdraw, tk.Wm.state = iconify, deiconify, withdraw, state
"""


def test_minimized_the_window_goes_to_the_icon_only_when_wanted_and_only_when_it_is_there(tmp_path):
    run_window(tmp_path, APP + """
        app = make(); settle(app)
        app.root.iconify(); settle(app); assert app.root.state() == "iconic", "no icon: as before"
        app.request_show(); settle(app, 450); assert app.root.state() == "normal"
        assert app.start_tray(Icon) is True
        setting(); app.root.iconify(); settle(app); assert app.root.state() == "iconic", "off by default"
        app.request_show(); settle(app, 450)
        setting(minimize_to_tray="yes"); app.root.iconify(); settle(app); assert app.root.state() == "iconic", "nonsense is off"
        app.request_show(); settle(app, 450)
        setting(minimize_to_tray=True)
        Icon.last.present = False; app.root.iconify(); settle(app)
        assert app.root.state() == "iconic", "the icon is missing right now: the window stays reachable"
        Icon.last.present = True; event(app, "ready"); assert app.root.state() == "withdrawn"
        event(app, "open"); assert app.root.state() == "normal"
        app.root.iconify(); settle(app); assert app.root.state() == "withdrawn"
        app.request_show(); settle(app, 450); assert app.root.state() == "normal", "a second start brings it back"
        app.root.iconify(); settle(app)
        Icon.last.present = False; event(app, "lost"); assert app.root.state() == "iconic", "back in the taskbar, without the focus"
        event(app, "lost"); assert app.root.state() == "iconic"
        app.close(); assert Icon.last.stops == 1
        print("WINDOW-OK")
    """)


def test_the_minimized_start_waits_for_the_icon(tmp_path):
    run_window(tmp_path, APP + """
        setting(minimize_to_tray=True)
        app = make(start_minimized=True); app.start_tray(Icon); Icon.last.present = False; settle(app)
        assert app.root.state() == "iconic"
        Icon.last.present = True; event(app, "ready"); assert app.root.state() == "withdrawn"
        event(app, "open"); assert app.root.state() == "normal" and app.content.winfo_ismapped()
        app.close()
        Icon.works = False
        app = make(start_minimized=True); assert app.start_tray(Icon) is False and app.tray is None
        settle(app); assert app.root.state() == "iconic"
        app.stop_tray(); app.close()
        print("WINDOW-OK")
    """)


def test_the_menu_works_from_every_state_and_speaks_the_language_of_the_window(tmp_path):
    run_window(tmp_path, APP + """
        setting(minimize_to_tray=True)
        opened = []
        app = make(); app.start_tray(Icon); settle(app); icon = Icon.last
        app.open_settings = lambda: opened.append(app.root.state())
        tooltip, menu = icon.shown[-1]
        assert tooltip == "Garage16\\nLMU: Starting\\nServer: Connecting", tooltip
        assert menu == (("open", "Open"), ("compact", "Compact view"), ("settings", "Settings"), ("", ""), ("quit", "Quit")), menu
        app.push(StatusUpdate(connected=True, lmu_state="menu")); app.push(StatusUpdate(log_only=True, server=ServerStatus("offline"))); settle(app, 450)
        assert icon.shown[-1][0] == "Garage16\\nLMU: Connected\\nServer: Not reachable", icon.shown[-1]
        app.set_language("de"); settle(app)
        assert icon.shown[-1] == ("Garage16\\nLMU: Verbunden\\nServer: Nicht erreichbar", (("open", "Öffnen"), ("compact", "Kompaktansicht"),
                                  ("settings", "Einstellungen"), ("", ""), ("quit", "Beenden"))), icon.shown[-1]
        app.root.iconify(); settle(app); assert app.root.state() == "withdrawn"
        event(app, "compact"); assert app.compact.visible and app.root.state() == "withdrawn"
        event(app, "compact"); assert app.compact.visible, "chosen twice"
        app.compact.window.iconify(); settle(app); assert not app.compact.visible, "the compact view goes to the icon as well"
        app.set_language("en"); settle(app)
        event(app, "open"); assert app.compact.visible and app.root.state() == "withdrawn", "and comes back as the compact view"
        app.compact.window.iconify(); settle(app)
        icon.present = False; event(app, "lost"); assert app.compact.visible; icon.present = True
        app.compact.window.iconify(); settle(app)
        event(app, "settings"); assert not app.compact.visible and app.root.state() == "normal" and opened == ["normal"], (app.root.state(), opened)
        app.root.iconify(); settle(app)
        event(app, "settings"); assert opened == ["normal", "normal"]
        app._dialog_is_open = lambda: True
        event(app, "settings"); event(app, "compact"); assert len(opened) == 2 and not app.compact.visible, "a dialog is open: it comes to the front"
        Icon.last.tell("quit"); app.root.mainloop()
        assert icon.stops == 1
        try: app.root.winfo_exists(); raise SystemExit("still there")
        except tk.TclError: print("WINDOW-OK")
    """)


def test_a_real_dialog_is_recognised(tmp_path):
    run_window(tmp_path, APP + """
        app = make(); app.start_tray(Icon); settle(app)
        assert app._dialog_is_open() is False
        seen = []
        def look():
            tops = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel" and w is not app.compact.window]
            seen.append((app._dialog_is_open(), len(tops)))
            Icon.last.tell("settings"); app.root.after(500, again)
        def again():
            tops = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel" and w is not app.compact.window]
            seen.append(len(tops)); [w.destroy() for w in tops]
        Icon.last.tell("settings")
        app.root.after(700, look); settle(app, 1800)
        assert seen == [(True, 1), 1], seen
        Icon.last.tell("settings"); app.root.after(700, lambda: Icon.last.tell("quit")); app.root.mainloop()
        assert Icon.last.stops == 1, "quit works although a dialog is open"
        print("WINDOW-OK")
    """)


# ------------------------------------------------------------------ the whole program

def test_the_program_puts_the_icon_up_and_takes_it_away_after_an_error(monkeypatch, tmp_path):
    import client.main as main

    seen, threads = [], []

    class App:
        def __init__(self, **options): self.options = options; seen.append(self)
        request_show = push = None
        def start_tray(self): seen.append("tray")
        def stop_tray(self): seen.append("no tray")
        def run(self): raise RuntimeError("the window broke")
    settings = SimpleNamespace(api_url="https://g.example", auth_token="t", client_secret="s")
    monkeypatch.setattr(sys, "argv", ["Garage16.exe", "--minimized"])
    monkeypatch.setattr(main, "_attach_file_logging", lambda: None)
    monkeypatch.setattr("client.gui.theme.prepare_process", lambda: None)
    monkeypatch.setattr("client.single_instance.acquire", lambda: True)
    monkeypatch.setattr("client.single_instance.listen", lambda show: True)
    monkeypatch.setattr(main, "load_config", lambda **_k: settings)
    monkeypatch.setattr(main, "_from_file", lambda: settings)
    monkeypatch.setattr(main, "resolve_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "GarageApp", App)
    monkeypatch.setattr(main, "run_in_background", lambda target, *a: threads.append((target, a)))
    with pytest.raises(RuntimeError):
        main.main()
    app = seen[0]
    assert app.options["start_minimized"] is True and seen[1:] == ["tray", "no tray"]
    reader = dict(threads)[main.telemetry_loop][-1]
    reader.reads, reader.torn_reads = 400, 1
    written = {}
    monkeypatch.setattr("client.diagnostics.write_export", lambda folder, info, logs, words: written.update(info))
    app.options["make_diagnostics"]()
    assert written["shared_memory"] == {"reads": 400, "torn": 1, "torn_percent": 0.25}, "the counters of the reader that is really used"
