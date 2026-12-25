"""hotkeys.py — two keys that work while the game is in front (Windows only, RegisterHotKey).

    Shift + F8   show or hide all overlays (in the pits and the menu with an example, process.py)
    Shift + F9   edit mode: move and resize

The game sees the keys as well, so they must mean nothing there. LMU's standard keys use Ctrl (clutch), Alt (gear) and F12
(screenshot), none of Shift, F8 and F9. A key another program already took is left to it, and the settings tab says so. It is asked for again for half a minute:
after a crash of the client the old overlay process holds the keys for up to 10 s.
Windows delivers the key to the thread that asked for it: that thread only puts it into a queue."""

from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
from ctypes import wintypes
from typing import Optional

logger = logging.getLogger("garage16.overlays")

SHOW, EDIT = 1, 2
KEYS = {SHOW: 0x77, EDIT: 0x78}               # VK_F8, VK_F9
_MOD_SHIFT, _MOD_NOREPEAT = 0x0004, 0x4000
_WM_HOTKEY, _WM_QUIT, _WM_TIMER = 0x0312, 0x0012, 0x0113
RETRY_MS, RETRIES = 3000, 10


def windows_calls():
    if sys.platform != "win32":
        return None
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    user.SetTimer.restype = ctypes.c_size_t
    user.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    return user


class Hotkeys:
    def __init__(self, user=None):
        self._user = user if user is not None else windows_calls()
        self.pressed: "queue.SimpleQueue[int]" = queue.SimpleQueue()
        self.failed = False
        self._thread: Optional[threading.Thread] = None

    def switch(self, on: bool) -> None:
        if on and self._thread is None and self._user is not None:
            self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
            self._thread.start()
        elif not on and self._thread is not None:
            thread, self._thread = self._thread, None
            self._user.PostThreadMessageW(thread.native_id, _WM_QUIT, 0, 0)
            thread.join(1.0)
            self.failed = False

    def _run(self) -> None:
        user = self._user
        def still_taken(numbers) -> list:
            return [number for number in numbers if not user.RegisterHotKey(None, number, _MOD_SHIFT | _MOD_NOREPEAT, KEYS[number])]

        taken = still_taken(KEYS)
        self.failed = bool(taken)
        timer, retries = 0, RETRIES
        if taken:
            logger.info("Overlay keys not available: another program uses %d of them", len(taken))
            timer = user.SetTimer(None, 0, RETRY_MS, None)       # its message comes to this thread, which must ask for the keys
        try:
            message = wintypes.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY:
                    self.pressed.put(int(message.wParam))
                elif message.message == _WM_TIMER and timer:
                    taken, retries = still_taken(taken), retries - 1
                    self.failed = bool(taken)
                    if not taken or retries <= 0:
                        user.KillTimer(None, timer)
                        timer = 0
        finally:
            if timer:
                user.KillTimer(None, timer)
            for number in KEYS:
                if number not in taken:
                    user.UnregisterHotKey(None, number)
