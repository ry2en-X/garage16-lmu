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
