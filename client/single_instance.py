"""V1.0.4: only one recording Garage16 per user.

Two copies read the same LMU shared memory, so both recorded every lap and both uploaded it — the
files differ by a few samples, so the server stored the lap twice (since V1.0.4 the server also
recognises that, see server/api/v1/telemetry.py, step 5b). The second start now exits with a short
message instead.

Windows: a named mutex in the user's session ("Local\\Garage16Client") — Windows releases it when
the process ends, also after a crash, so a stale lock cannot block the next start. V1.0.7: the second
start no longer only says "already running" — it asks the first one to come to the front, through a named
event ("Local\\Garage16ClientShow", no port, no file), and ends silently. Elsewhere
(development on Linux/macOS): an exclusive lock on a file in the temp folder, released the same way.
The analysis window (--analysis-window), --version and the self test do not take the lock.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading

from client.i18n import N_, t

logger = logging.getLogger("garage16.single_instance")

MUTEX_NAME = "Local\\Garage16Client"
ERROR_ALREADY_EXISTS = 183
_held = []   # keeps the handle / file object alive for the life of the process


def acquire(name: str = MUTEX_NAME) -> bool:
    """True when this process is the only Garage16 client (and now holds the lock)."""
    try:
        if os.name == "nt":
            return _acquire_windows(name)
        return _acquire_file(name)
    except Exception:   # noqa: BLE001 — never keep the client from starting because of the lock
        logger.exception("Single-instance check failed — starting anyway.")
        return True


def _acquire_windows(name: str) -> bool:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return True
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _held.append(handle)
    return True


def _acquire_file(name: str) -> bool:
    import fcntl

    safe = "".join(c if c.isalnum() else "_" for c in name)
    path = os.path.join(tempfile.gettempdir(), f"{safe}-{os.getuid()}.lock")
    handle = open(path, "a+")   # noqa: SIM115 — must stay open while the process runs
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    _held.append(handle)
    return True


def release() -> None:
    """For tests: gives the lock back."""
    while _held:
        item = _held.pop()
        try:
            if os.name == "nt":
                import ctypes

                ctypes.WinDLL("kernel32").CloseHandle(item)
            else:
                item.close()
        except Exception:   # noqa: BLE001
            pass


SHOW_EVENT_NAME = "Local\\Garage16ClientShow"
_EVENT_MODIFY_STATE = 0x0002
_WAIT_OBJECT_0 = 0
_WAIT_FOREVER = 0xFFFFFFFF


def listen(on_show, name: str = SHOW_EVENT_NAME) -> bool:
    """The first start: calls `on_show()` (from a thread of its own) whenever Garage16 is started again.
    False where that is not possible — the second start then shows its message as before."""
    if os.name != "nt":
        return False
    try:
        kernel32 = _kernel32()
        handle = kernel32.CreateEventW(None, False, False, name)      # auto-reset: one call per start
        if not handle:
            return False
        _held.append(handle)
        threading.Thread(target=_wait_for_starts, args=(kernel32, handle, on_show), name="second-start", daemon=True).start()
        return True
    except Exception:   # noqa: BLE001 — a convenience, never a reason not to start
        logger.exception("Listening for a second start is not possible")
        return False


def _wait_for_starts(kernel32, handle, on_show) -> None:
    while kernel32.WaitForSingleObject(handle, _WAIT_FOREVER) == _WAIT_OBJECT_0:
        try:
            on_show()
        except Exception:   # noqa: BLE001
            logger.exception("The window could not be shown")


def ask_to_show(name: str = SHOW_EVENT_NAME) -> bool:
    """The second start: asks the running Garage16 to come to the front. False when nobody listens
    (a version before 1.0.7, or not Windows)."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        kernel32 = _kernel32()
        handle = kernel32.OpenEventW(_EVENT_MODIFY_STATE, False, name)
        if not handle:
            return False
        try:
            # This process was just started by the user and may hand over the right to be in front
            ctypes.WinDLL("user32").AllowSetForegroundWindow(0xFFFFFFFF)
            return bool(kernel32.SetEvent(handle))
        finally:
            kernel32.CloseHandle(handle)
    except Exception:   # noqa: BLE001
        logger.exception("The running Garage16 could not be asked to show its window")
        return False


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenEventW.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.SetEvent.argtypes = kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel32


MESSAGE = N_("Garage16 is already running — look for its window or its icon in the taskbar. "
             "A second copy would record every lap twice.")


def show_already_running() -> None:
    """A small message box (Tk is part of the client anyway); on a headless machine just the log."""
    try:
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        messagebox.showinfo("Garage16", t(MESSAGE), parent=root)
        root.destroy()
    except Exception:   # noqa: BLE001
        print(t(MESSAGE))
