"""The parts of the desktop client that only real Windows can prove (V1.0.7).

Not collected by the normal run (that one is Linux and uses stand-ins for kernel32); the workflow client-windows.yml runs
    python -m pytest --noconftest tests_windows
on windows-latest before a client is built. No game, no server and no network are needed. What still needs a PC with
LMU and two screens is in docs/CLIENT_BUILD.md."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
ROOT = Path(__file__).resolve().parents[1]


def _until(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class GameMemory:
    """Creates a shared memory the way LMU does (CreateFileMappingW), under a name of its own."""

    def __init__(self, size: int):
        self.name = f"Garage16Test{uuid.uuid4().hex}"
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileMappingW.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR]
        self.kernel.CreateFileMappingW.restype = wintypes.HANDLE
        self.kernel.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
        self.kernel.MapViewOfFile.restype = ctypes.c_void_p
        self.kernel.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle = self.kernel.CreateFileMappingW(wintypes.HANDLE(-1), None, 0x04, 0, size, self.name)
        assert self.handle, ctypes.get_last_error()
        self.address = self.kernel.MapViewOfFile(self.handle, 0x0002, 0, 0, size)
        assert self.address, ctypes.get_last_error()

    def quit(self):
        self.kernel.UnmapViewOfFile(self.address)
        self.kernel.CloseHandle(self.handle)


def test_the_end_of_the_game_is_noticed_although_our_own_view_keeps_its_memory_alive():
    from client.lmu.structs import SharedMemoryObjectOut
    from client.telemetry.reader import LMUSharedMemoryReader, SharedMemoryNotFound

    game = GameMemory(ctypes.sizeof(SharedMemoryObjectOut))
    data = SharedMemoryObjectOut.from_address(game.address)
    info, telemetry = data.scoring.scoring_info, data.telemetry
    info.track_name, info.session, info.max_laps, info.num_vehicles = b"Fuji Speedway", 1, 10, 1
    telemetry.active_vehicles, telemetry.player_vehicle_idx, telemetry.player_has_vehicle = 1, 0, True
    telemetry.telem_info[0].id = data.scoring.veh_scoring_info[0].id = 7
    telemetry.telem_info[0].lap_number = 3

    reader = LMUSharedMemoryReader(game.name)
    reader.open()
    frames, ended = 0, None
    started = time.monotonic()
    try:
        for frame in reader.stream(poll_hz=60.0, idle_seconds=0.5, still_after=1.0):
            now = time.monotonic() - started
            if ended is None:
                telemetry.telem_info[0].elapsed_time = now
                frames += frame is not None
                if now > 1.0:
                    game.quit()
                    ended = now
                    assert reader.read() is not None, "Windows keeps the memory for us: this is why the window said 'connected' for ever"
            assert now < 15, "the end was never noticed"
    except SharedMemoryNotFound:
        pass
    assert frames > 20 and time.monotonic() - started - ended < 8
    reader.close()
    with pytest.raises(SharedMemoryNotFound):
        reader.open()


def test_the_process_list_is_read():
    from client.lmu.process import _windows_process_names, lmu_is_running

    names = [name.lower() for name in _windows_process_names()]
    assert Path(sys.executable).name.lower() in names or any(name.startswith("python") for name in names), names[:20]
    assert lmu_is_running() is False


def test_only_one_client_and_the_second_start_wakes_the_first():
    from client import single_instance

    name, event = f"Local\\Garage16Test{uuid.uuid4().hex}", f"Local\\Garage16Test{uuid.uuid4().hex}"
    shown = []
    assert single_instance.acquire(name) is True
    assert single_instance.ask_to_show(event) is False, "nobody listens yet"
    assert single_instance.listen(lambda: shown.append(1), event) is True
    code = ("from client import single_instance as s; import sys; "
            f"sys.exit(0 if not s.acquire({name!r}) and s.ask_to_show({event!r}) else 1)")
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT, timeout=60).returncode == 0
    assert _until(lambda: shown == [1])


def test_the_login_is_encrypted_for_this_windows_user():
    from client import secret_store

    assert secret_store.available()
    stored = secret_store.protect("Geheim-äöü-123")
    assert stored.startswith("dpapi:") and "Geheim" not in stored
    assert secret_store.unprotect(stored) == "Geheim-äöü-123"
    broken = stored[:-8] + "AAAAAAA="
    with pytest.raises(secret_store.SecretUnavailable):
        secret_store.unprotect(broken)


def test_a_lap_is_written_checked_and_offered(tmp_path):
    from client.telemetry.recorder import LapRecorder
    from tests.client.test_recorder import _sample_lap

    recorder = LapRecorder(str(tmp_path / "Runden ä"))
    meta = recorder.save(_sample_lap())
    assert list(recorder.pending_uploads()) == [meta] and recorder.free_bytes() > 0
    recorder.mark_uploaded(meta)
    assert list(recorder.pending_uploads()) == []


def test_the_window_opens_and_comes_to_the_front(tmp_path):
    code = """
import time
from client.gui.theme import prepare_process
prepare_process()
from client.gui.app import GarageApp
from client.gui.status import StatusUpdate
app = GarageApp(on_open_analysis=lambda *a, **k: None, start_minimized=True)
def turn(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update(); time.sleep(0.01)
turn(0.5)
assert app.root.state() == "iconic", app.root.state()
app.request_show(); turn(1.0)
assert app.root.state() == "normal", app.root.state()
app.push(StatusUpdate(connected=False, lmu_state="still")); turn(0.5)
app.enter_compact(); turn(0.5)
assert app.compact.visible
app.compact._check_scaling(); app.leave_compact(); turn(0.5)
app.close()
print("WINDOW-OK")
"""
    import os

    env = dict(os.environ, GARAGE16_CONFIG_DIR=str(tmp_path), PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert "WINDOW-OK" in done.stdout and "Traceback" not in done.stderr, done.stdout + done.stderr


# ------------------------------------------------------------------ V1.0.9: the notification area and the record window

ICON = ROOT / "client" / "assets" / "garage16.ico"


def _there_is_a_taskbar() -> bool:
    user = ctypes.WinDLL("user32")
    user.FindWindowW.argtypes, user.FindWindowW.restype = [wintypes.LPCWSTR, wintypes.LPCWSTR], ctypes.c_void_p
    return bool(user.FindWindowW("Shell_TrayWnd", None))


def test_the_structures_have_the_size_windows_expects():
    from client.gui import tray

    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(tray.NotifyIconData) == 976 and ctypes.sizeof(tray.WindowClass) == 80


@pytest.mark.parametrize("size", [16, 20, 24, 28, 32])
def test_the_icon_file_gives_a_picture_in_every_size_of_the_taskbar(size):
    from client.gui import tray

    class IconInfo(ctypes.Structure):
        _fields_ = [("fIcon", wintypes.BOOL), ("x", wintypes.DWORD), ("y", wintypes.DWORD), ("mask", ctypes.c_void_p), ("color", ctypes.c_void_p)]

    class Bitmap(ctypes.Structure):
        _fields_ = [("type", wintypes.LONG), ("width", wintypes.LONG), ("height", wintypes.LONG), ("bytes", wintypes.LONG), ("planes", wintypes.WORD),
                    ("bits", wintypes.WORD), ("data", ctypes.c_void_p)]

    icon = tray.TrayIcon(ICON, print, calls=tray.windows_calls())
    icon._small_icon_size = lambda: size
    icon._load_icon()
    assert icon._icon, "the icon was not loaded"
    user, gdi, info, bitmap = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), IconInfo(), Bitmap()
    user.GetIconInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(IconInfo)]
    gdi.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    gdi.DeleteObject.argtypes = [ctypes.c_void_p]
    assert user.GetIconInfo(icon._icon, ctypes.byref(info))
    assert gdi.GetObjectW(info.color, ctypes.sizeof(bitmap), ctypes.byref(bitmap))
    assert (bitmap.width, bitmap.height) == (size, size)
    gdi.DeleteObject(info.color)
    gdi.DeleteObject(info.mask)
    icon._calls.user32.DestroyIcon(icon._icon)


def test_the_icon_in_the_notification_area_lives_and_goes():
    """With a taskbar (a normal desktop) the icon must appear. Without one (some build machines) nothing may break."""
    from client.gui import tray

    events = []
    icon = tray.TrayIcon(ICON, events.append)
    icon.show("Garage16\nLMU: Verbunden\nServer: Verbunden " + "x" * 200, (("open", "Öffnen"), ("quit", "Beenden")))
    assert icon.start() and _until(lambda: icon._window)
    taskbar = _there_is_a_taskbar()
    try:
        if taskbar:
            assert _until(lambda: icon.present and "ready" in events, 20), events
            icon._post(icon._taskbar_created)                     # as after a restart of Explorer (here the icon is still there)
            icon.show("Garage16", (("open", "Öffnen"),))
            time.sleep(0.5)
            assert icon.present and "lost" not in events
        send = icon._calls.user32.PostMessageW
        send(icon._window, tray._MSG_ICON, 0, 0x0400 if icon._version_4 else 0x0202)
        assert _until(lambda: "open" in events), events
        send(icon._window, 0x0010, 0, 0)
        assert _until(lambda: "quit" in events) and icon._thread.is_alive(), "the window decides about the end"
    finally:
        icon.stop()
    assert not icon._thread.is_alive() and not icon.present and icon._window is None
    if not taskbar:
        pytest.skip("no taskbar on this machine: the icon itself was not proven, everything else was")


def _in_a_window(tmp_path, code):
    import os

    env = dict(os.environ, GARAGE16_CONFIG_DIR=str(tmp_path), PYTHONIOENCODING="utf-8")
    prelude = """
import ctypes, time
from client.gui.theme import prepare_process
prepare_process()
from client.gui import windows
from client.gui.app import GarageApp
from client.gui.status import Record
def turn(seconds, until=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.root.update(); time.sleep(0.01)
"""
    done = subprocess.run([sys.executable, "-c", prelude + code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert "WINDOW-OK" in done.stdout and "Traceback" not in done.stderr, done.stdout + done.stderr


def test_the_record_window_never_becomes_the_active_one(tmp_path):
    _in_a_window(tmp_path, """
opened = []
app = GarageApp(on_open_analysis=lambda *a, **k: opened.append(a))
turn(1.0)
user = ctypes.WinDLL("user32")
user.GetForegroundWindow.restype = ctypes.c_void_p
user.GetWindowLongPtrW.argtypes, user.GetWindowLongPtrW.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_ssize_t
user.GetAncestor.argtypes, user.GetAncestor.restype = [ctypes.c_void_p, ctypes.c_uint], ctypes.c_void_p
user.IsWindowVisible.argtypes = [ctypes.c_void_p]
before = user.GetForegroundWindow()
app.record_popup.show_own(Record("personal", 95.956, "Monza", "Ferrari 499P", 7))
handle = windows.window_handle(app.record_popup.window)
turn(0.5)
assert user.GetAncestor(handle, 2) == handle and user.IsWindowVisible(handle)
style = user.GetWindowLongPtrW(handle, -20)
assert style & 0x08000000 and style & 0x80 and style & 0x8, hex(style)      # NOACTIVATE, TOOLWINDOW, TOPMOST
assert user.GetForegroundWindow() == before != handle, (before, handle, user.GetForegroundWindow())
window = app.record_popup.window
if user.SetCursorPos(window.winfo_rootx() + 60, window.winfo_rooty() + window.winfo_height() - 20):       # a real click, where the machine allows it
    user.mouse_event(2, 0, 0, 0, 0); user.mouse_event(4, 0, 0, 0, 0)
    seen = []
    turn(1.0, lambda: seen.append(user.GetForegroundWindow()) or bool(opened))
    assert handle not in seen, "a click made it the active window"
    print("the click arrived" if opened == [(7,)] else "no click on this machine")
app.close()
print("WINDOW-OK")
""")


def test_minimized_to_the_notification_area_and_back(tmp_path):
    (tmp_path / "client_config.json").write_text('{"minimize_to_tray": true}', encoding="utf-8")
    _in_a_window(tmp_path, """
app = GarageApp(on_open_analysis=lambda *a, **k: None, start_minimized=True)
assert app.start_tray()
turn(15.0, lambda: app.tray.present and app.root.state() == "withdrawn")
there = app.tray.present
assert app.root.state() == ("withdrawn" if there else "iconic"), (there, app.root.state())
app.request_show(); turn(1.0)
assert app.root.state() == "normal", app.root.state()
app.root.iconify(); turn(1.0)
assert app.root.state() == ("withdrawn" if there else "iconic"), (there, app.root.state())
app.tray.present = False                          # as if Explorer were gone and the icon could not be made again
app._tray_event("lost"); turn(0.5)
assert app.root.state() == "iconic", app.root.state()
app.tray.present = there
app.enter_compact(); turn(0.5); app.compact.window.iconify(); turn(0.5)
assert app.compact.visible is not there
app._tray_event("open"); turn(0.5)
assert app.compact.visible and app.compact.window.state() == "normal"
app.close()
print("WINDOW-OK")
""")


def test_the_overlays_shared_area_and_a_window_the_mouse_goes_through():
    """V1.1 (client/overlays/): another process reads the named mapping; the window has the styles that leave the game alone."""
    import tkinter as tk

    from client.gui import windows
    from client.overlays.shared import Area

    area = Area.create()
    area.control.write(7, 1, 2, 3, 0, 0)
    read = subprocess.run([sys.executable, "-c", f"from client.overlays.shared import Area; print(Area({area.name!r}).control.read().beat)"],
                          cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert read.stdout.strip() == "7", read.stderr
    area.close()

    root = tk.Tk()
    root.withdraw()
    window = tk.Toplevel(root)
    window.withdraw()
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.attributes("-alpha", 0.0)
    window.geometry("200x80+50+50")
    user32 = windows._style_calls()
    windows.show_without_focus(window)
    for through in (True, False, True):
        assert windows.set_click_through(window, through)
        window.attributes("-alpha", 0.9)
        root.update()
        windows.set_click_through(window, through)
        style = user32.GetWindowLongPtrW(windows.window_handle(window), windows._GWL_EXSTYLE)
        assert bool(style & windows._WS_EX_TRANSPARENT) is through and style & windows._WS_EX_NOACTIVATE and style & windows._WS_EX_LAYERED
    root.destroy()
