"""tray.py — the Garage16 icon in the notification area next to the clock (V1.0.9), with ctypes alone.

    tray = TrayIcon(icon_file, on_event)          # on_event("open" | "compact" | "settings" | "quit" | "ready" | "lost")
    tray.start(); tray.show(tooltip, menu)        # menu: ((event, text), …), "" = a line; both at any time, from any thread
    tray.present                                  # True only while Windows really shows the icon
    tray.stop()

  * Threads: Windows delivers the messages of a window only to the thread that made it. So one thread ("tray") makes a
    hidden window, the icon and the menu and pumps its messages; nothing else here touches them. `on_event` is called on
    THAT thread: the window (client/gui/app.py) only puts the event into its queue there, no tkinter call is ever made here.
  * The hidden window is a normal top-level window, not a "message-only" one: those do not get broadcasts, and
    "TaskbarCreated" (Explorer was restarted, all icons are gone) is one.
  * `present` never lies in the dangerous direction for long: the icon is asked for every CHECK_S seconds. When it is gone
    and cannot be made again, "lost" is told, and the window comes back to the taskbar.
  * The icon is taken from garage16.ico in the exact size of the taskbar's scaling (16 px at 100 % … 32 px at 200 %) and
    loaded again when that changes.

Everywhere but on Windows start() says False and nothing happens. Nothing here ever raises: without the icon Garage16 runs
as before. Tests: tests/client/test_v109_tray.py (a stand-in for Windows), tests_windows/ (the real one).
"""

from __future__ import annotations

import atexit
import ctypes
import itertools
import logging
import os
import sys
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Callable, Optional, Sequence, Tuple

logger = logging.getLogger("garage16.tray")

OPEN, COMPACT, SETTINGS, QUIT = "open", "compact", "settings", "quit"      # what the driver chose
READY, LOST = "ready", "lost"                                              # the icon appeared / disappeared
TIP_UNITS = 127                   # UTF-16 units of the tooltip, without the closing zero
CHECK_S = 30                      # how often the icon is looked after …
RETRY_S, QUICK_TRIES = 3, 20      # … and while it is missing (right after signing in, Explorer may not be ready yet)
STOP_TIMEOUT_S = 2.0

_WM_DESTROY, _WM_CLOSE, _WM_ENDSESSION, _WM_SETTINGCHANGE = 0x0002, 0x0010, 0x0016, 0x001A
_WM_NULL, _WM_CONTEXTMENU, _WM_DISPLAYCHANGE, _WM_TIMER, _WM_DPICHANGED = 0x0000, 0x007B, 0x007E, 0x0113, 0x02E0
_WM_LBUTTONUP, _WM_RBUTTONUP = 0x0202, 0x0205
_NIN_SELECT, _NIN_KEYSELECT = 0x0400, 0x0401
_WM_APP = 0x8000
_MSG_ICON, _MSG_REFRESH, _MSG_STOP = _WM_APP + 1, _WM_APP + 2, _WM_APP + 3
_NIM_ADD, _NIM_MODIFY, _NIM_DELETE, _NIM_SETVERSION = 0, 1, 2, 4
_NIF_MESSAGE, _NIF_ICON, _NIF_TIP, _NIF_SHOWTIP = 0x01, 0x02, 0x04, 0x80
_VERSION_4 = 4
_WS_POPUP, _WS_EX_TOOLWINDOW = 0x80000000, 0x00000080
_MF_STRING, _MF_SEPARATOR = 0x0000, 0x0800
_TPM_RIGHTBUTTON, _TPM_NONOTIFY, _TPM_RETURNCMD = 0x0002, 0x0080, 0x0100
_IMAGE_ICON, _LR_LOADFROMFILE, _SM_CXSMICON = 1, 0x0010, 49
_MSGFLT_ALLOW = 1
_ICON_ID, _TIMER_ID, _FIRST_COMMAND = 1, 1, 100

_LRESULT = ctypes.c_ssize_t
WNDPROC = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_uint8 * 8)]


class NotifyIconData(ctypes.Structure):
    """NOTIFYICONDATAW. The texts are UTF-16 units, not c_wchar: so a text can be cut without splitting a character, and
    the size (976 bytes on 64-bit Windows) can be checked on any system."""
    _fields_ = [("cbSize", ctypes.c_uint32), ("hWnd", ctypes.c_void_p), ("uID", ctypes.c_uint32), ("uFlags", ctypes.c_uint32),
                ("uCallbackMessage", ctypes.c_uint32), ("hIcon", ctypes.c_void_p), ("szTip", ctypes.c_uint16 * (TIP_UNITS + 1)),
                ("dwState", ctypes.c_uint32), ("dwStateMask", ctypes.c_uint32), ("szInfo", ctypes.c_uint16 * 256),
                ("uVersion", ctypes.c_uint32), ("szInfoTitle", ctypes.c_uint16 * 64), ("dwInfoFlags", ctypes.c_uint32),
                ("guidItem", _Guid), ("hBalloonIcon", ctypes.c_void_p)]


class WindowClass(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p),
                ("hbrBackground", ctypes.c_void_p), ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", ctypes.c_void_p)]


def tip_units(text: str) -> bytes:
    """The tooltip as UTF-16, at most TIP_UNITS units, never ending in half a character; too long ends in "…"."""
    data = text.encode("utf-16-le", errors="replace")
    if len(data) <= 2 * TIP_UNITS:
        return data
    return data[:2 * (TIP_UNITS - 1)].decode("utf-16-le", errors="ignore").encode("utf-16-le") + "…".encode("utf-16-le")


def windows_calls():
    """The libraries with every signature spelled out: without it ctypes passes 64-bit handles as 32-bit numbers."""
    void, dword, uint, integer, text = ctypes.c_void_p, wintypes.DWORD, wintypes.UINT, ctypes.c_int, wintypes.LPCWSTR
    pointer = ctypes.POINTER

    class Calls:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def sign(library, table) -> None:
        for name, (result, *arguments) in table.items():
            function = getattr(library, name, None)
            if function is not None:                              # a few came with later versions of Windows
                function.restype, function.argtypes = result, arguments

    sign(Calls.kernel32, {"GetModuleHandleW": (void, text)})
    sign(Calls.shell32, {"Shell_NotifyIconW": (integer, dword, pointer(NotifyIconData))})
    sign(Calls.user32, {
        "RegisterClassExW": (wintypes.ATOM, pointer(WindowClass)), "UnregisterClassW": (integer, text, void),
        "CreateWindowExW": (void, dword, text, text, dword, integer, integer, integer, integer, void, void, void, void),
        "DestroyWindow": (integer, void), "PostQuitMessage": (None, integer),
        "DefWindowProcW": (_LRESULT, void, uint, wintypes.WPARAM, wintypes.LPARAM),
        "GetMessageW": (integer, pointer(wintypes.MSG), void, uint, uint), "TranslateMessage": (integer, pointer(wintypes.MSG)),
        "DispatchMessageW": (_LRESULT, pointer(wintypes.MSG)), "PostMessageW": (integer, void, uint, wintypes.WPARAM, wintypes.LPARAM),
        "RegisterWindowMessageW": (uint, text), "ChangeWindowMessageFilterEx": (integer, void, uint, dword, void),
        "SetTimer": (void, void, void, uint, void),
        "CreatePopupMenu": (void,), "AppendMenuW": (integer, void, uint, void, text), "SetMenuDefaultItem": (integer, void, uint, uint),
        "TrackPopupMenu": (integer, void, uint, integer, integer, integer, void, void), "DestroyMenu": (integer, void), "EndMenu": (integer,),
        "SetForegroundWindow": (integer, void), "GetCursorPos": (integer, pointer(wintypes.POINT)),
        "FindWindowW": (void, text, text), "GetDpiForWindow": (uint, void), "GetDpiForSystem": (uint,),
        "GetSystemMetrics": (integer, integer), "GetSystemMetricsForDpi": (integer, integer, uint),
        "LoadImageW": (void, void, text, uint, integer, integer, uint), "DestroyIcon": (integer, void)})
    try:
        Calls.comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
        Calls.comctl32.LoadIconWithScaleDown.restype = ctypes.c_long
        Calls.comctl32.LoadIconWithScaleDown.argtypes = [void, text, integer, integer, pointer(void)]
    except (OSError, AttributeError):                             # version 5 of that library: LoadImageW does it then
        Calls.comctl32 = None
    return Calls


_numbers = itertools.count(1)


class TrayIcon:
    def __init__(self, icon_file: Optional[Path], on_event: Callable[[str], None], calls=None):
        self._icon_file, self._on_event, self._calls = icon_file, on_event, calls
        self._lock = threading.Lock()                             # for the two texts below
        self._tooltip, self._menu = "Garage16", ()
        self._thread: Optional[threading.Thread] = None
        self._window = None
        self._icon, self._icon_size = None, 0
        self._version_4 = False
        self._menu_open = False
        self._tries = 0
        self._taskbar_created = 0
        self._stopping = self._made = False                       # _made: Windows may have the icon, it must be taken away at the end
        self._class_name = f"Garage16Tray{os.getpid()}_{next(_numbers)}"
        self._procedure = WNDPROC(self._message)                  # kept here: Windows only holds the bare address
        self.present = False

    # ------------------------------------------------------------------ from any thread

    def start(self) -> bool:
        """False where there is no notification area (not Windows, no icon file)."""
        if self._thread is not None or self._icon_file is None or (self._calls is None and sys.platform != "win32"):
            return False
        try:
            self._calls = self._calls or windows_calls()
            self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
            self._thread.start()
        except Exception:  # noqa: BLE001 — a convenience, never a reason not to run
            logger.exception("No icon in the notification area")
            return False
        atexit.register(self.stop)                                # also when the program ends through an error
        return True

    def show(self, tooltip: str, menu: Sequence[Tuple[str, str]]) -> None:
        with self._lock:
            if (tooltip, tuple(menu)) == (self._tooltip, self._menu):
                return
            changed = tooltip != self._tooltip
            self._tooltip, self._menu = tooltip, tuple(menu)
        if changed:
            self._post(_MSG_REFRESH)                              # the menu is made anew each time it opens

    def stop(self) -> None:
        """Takes the icon away and waits (shortly) until it is gone."""
        atexit.unregister(self.stop)
        self._stopping = True
        thread = self._thread
        if thread is None or not thread.is_alive():
            return
        self._post(_MSG_STOP)
        if thread is not threading.current_thread():
            thread.join(STOP_TIMEOUT_S)

    def _post(self, message: int) -> None:
        window = self._window
        if window:
            self._calls.user32.PostMessageW(window, message, 0, 0)

    # ------------------------------------------------------------------ the thread of the icon

    def _run(self) -> None:
        user = self._calls.user32
        try:
            if not self._make_window():
                return
            if self._stopping:                                    # stopped before there was a window to tell it to
                user.DestroyWindow(self._window)
                return
            self._look_after()
            message = wintypes.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user.TranslateMessage(ctypes.byref(message))
                user.DispatchMessageW(ctypes.byref(message))
        except Exception:  # noqa: BLE001
            logger.exception("The icon in the notification area ended")
        finally:
            was = self.present                                    # still True only when the thread ends through an error
            self._remove()
            if was:
                self._tell(LOST)
            self._window = None
            if self._icon:
                user.DestroyIcon(self._icon)
                self._icon = None
            user.UnregisterClassW(self._class_name, self._calls.kernel32.GetModuleHandleW(None))

    def _make_window(self) -> bool:
        user, instance = self._calls.user32, self._calls.kernel32.GetModuleHandleW(None)
        look = WindowClass(cbSize=ctypes.sizeof(WindowClass), lpfnWndProc=self._procedure, hInstance=instance, lpszClassName=self._class_name)
        if not user.RegisterClassExW(ctypes.byref(look)):
            logger.warning("No icon in the notification area: the window class was refused")
            return False
        self._taskbar_created = user.RegisterWindowMessageW("TaskbarCreated")
        window = user.CreateWindowExW(_WS_EX_TOOLWINDOW, self._class_name, "Garage16", _WS_POPUP, 0, 0, 0, 0, None, None, instance, None)
        if not window:
            logger.warning("No icon in the notification area: its window could not be made")
            return False
        allow = getattr(user, "ChangeWindowMessageFilterEx", None)
        for message in (self._taskbar_created, _MSG_ICON):        # Garage16 started as administrator: Explorer may still talk to it
            if allow is not None and message:
                allow(window, message, _MSGFLT_ALLOW, None)
        self._window = window
        return True

    def _message(self, window, message, wparam, lparam) -> int:
        """The window procedure. An exception must not reach Windows."""
        user = self._calls.user32
        try:
            if message == _MSG_ICON:
                self._icon_used(lparam & 0xFFFF)
                return 0
            if message == _MSG_REFRESH or message in (_WM_DPICHANGED, _WM_DISPLAYCHANGE, _WM_SETTINGCHANGE):
                self._look_after()
                return 0
            if message == _WM_TIMER:
                self._look_after()
                return 0
            if message and message == self._taskbar_created:      # a new taskbar: every icon has to be made again
                self.present, was = False, self.present
                self._tries = 0
                self._look_after(told=was)
                return 0
            if message == _MSG_STOP:
                if self._menu_open:
                    user.EndMenu()
                user.DestroyWindow(window)
                return 0
            if message == _WM_CLOSE:                              # from outside (the installer, the task manager): the whole program ends
                self._tell(QUIT)
                return 0
            if message == _WM_ENDSESSION and wparam:              # signing out, or the installer closes Garage16
                self._remove()
                self._tell(QUIT)
                return 0
            if message == _WM_DESTROY:
                self._remove()
                user.PostQuitMessage(0)
                return 0
        except Exception:  # noqa: BLE001
            logger.exception("Message of the notification area not handled")
        return user.DefWindowProcW(window, message, wparam, lparam)

    def _tell(self, event: str) -> None:
        try:
            self._on_event(event)
        except Exception:  # noqa: BLE001
            logger.exception("The window did not take the event %s", event)

    # ------------------------------------------------------------------ the icon

    def _data(self, flags: int) -> NotifyIconData:
        data = NotifyIconData(cbSize=ctypes.sizeof(NotifyIconData), hWnd=self._window, uID=_ICON_ID, uFlags=flags,
                              uCallbackMessage=_MSG_ICON, hIcon=self._icon, uVersion=_VERSION_4)
        with self._lock:
            tip = tip_units(self._tooltip)
        ctypes.memmove(data.szTip, tip, len(tip))
        return data

    def _notify(self, what: int, flags: int = 0) -> bool:
        return bool(self._calls.shell32.Shell_NotifyIconW(what, ctypes.byref(self._data(flags))))

    def _look_after(self, told: Optional[bool] = None) -> None:
        """The icon is there and shows the right picture and tooltip — or is made. Tells the window when that changes."""
        was = self.present if told is None else told
        old = self._load_icon()
        flags = _NIF_MESSAGE | _NIF_ICON | _NIF_TIP | _NIF_SHOWTIP
        there = self._notify(_NIM_MODIFY, flags) if self.present else False
        if not there:
            # a busy Explorer may say no although the icon is there: then the second question finds it
            self._made = True
            there = self._notify(_NIM_ADD, flags) or self._notify(_NIM_MODIFY, flags)
            if there:
                self._version_4 = self._notify(_NIM_SETVERSION)
        if old:
            self._calls.user32.DestroyIcon(old)
        self.present = there
        self._tries = 0 if there else self._tries + 1
        wait = RETRY_S if not there and self._tries <= QUICK_TRIES else CHECK_S
        self._calls.user32.SetTimer(self._window, _TIMER_ID, wait * 1000, None)
        if there != was:
            logger.info("Icon in the notification area: %s", "there" if there else "gone")
            self._tell(READY if there else LOST)

    def _remove(self) -> None:
        self.present = False
        if self._made:
            self._made = False
            self._notify(_NIM_DELETE)

    def _small_icon_size(self) -> int:
        """The pixels of a small icon at the taskbar's scaling: 16 at 100 %, 20 at 125 %, 24 at 150 %, 32 at 200 %."""
        user = self._calls.user32
        try:
            taskbar = user.FindWindowW("Shell_TrayWnd", None)
            dpi = (user.GetDpiForWindow(taskbar) if taskbar else 0) or user.GetDpiForSystem()
            size = user.GetSystemMetricsForDpi(_SM_CXSMICON, dpi)
        except AttributeError:                                    # before Windows 10 1607
            size = user.GetSystemMetrics(_SM_CXSMICON)
        return size if 8 <= size <= 256 else 16

    def _load_icon(self):
        """Loads the picture when there is none yet or the size changed. Returns the one that is no longer needed."""
        size = self._small_icon_size()
        if self._icon and size == self._icon_size:
            return None
        handle, name = ctypes.c_void_p(), str(self._icon_file)
        library = self._calls.comctl32
        if library is not None and library.LoadIconWithScaleDown(None, name, size, size, ctypes.byref(handle)) == 0:
            new = handle.value                                    # sizes the file does not have (20, 28) are made from a larger one
        else:
            new = self._calls.user32.LoadImageW(None, name, _IMAGE_ICON, size, size, _LR_LOADFROMFILE)
        if not new:
            logger.warning("The icon file could not be loaded in %d px", size)
            return None
        old, self._icon, self._icon_size = self._icon, new, size
        return old

    # ------------------------------------------------------------------ click and menu

    def _icon_used(self, what: int) -> None:
        opens = (_NIN_SELECT, _NIN_KEYSELECT) if self._version_4 else (_WM_LBUTTONUP,)
        if what in opens:
            self._calls.user32.SetForegroundWindow(self._window)      # the click gives this program the right to be in front; the window uses it
            self._tell(OPEN)
        elif what == (_WM_CONTEXTMENU if self._version_4 else _WM_RBUTTONUP) and not self._menu_open:
            self._open_menu()

    def _open_menu(self) -> None:
        user = self._calls.user32
        with self._lock:
            entries = self._menu
        menu = user.CreatePopupMenu()
        if not menu or not entries:
            return
        self._menu_open = True
        try:
            for index, (event, text) in enumerate(entries):
                user.AppendMenuW(menu, _MF_STRING if event else _MF_SEPARATOR, _FIRST_COMMAND + index, text.replace("&", "&&") if event else None)
                if event == OPEN:
                    user.SetMenuDefaultItem(menu, _FIRST_COMMAND + index, 0)          # bold: what a click on the icon does
            spot = wintypes.POINT()
            user.GetCursorPos(ctypes.byref(spot))
            user.SetForegroundWindow(self._window)                # or the menu stays open when the driver clicks elsewhere …
            chosen = user.TrackPopupMenu(menu, _TPM_RIGHTBUTTON | _TPM_NONOTIFY | _TPM_RETURNCMD, spot.x, spot.y, 0, self._window, None)
            user.PostMessageW(self._window, _WM_NULL, 0, 0)       # … and this one, or it does not open the second time (both documented)
        finally:
            self._menu_open = False
            user.DestroyMenu(menu)
        if _FIRST_COMMAND <= chosen < _FIRST_COMMAND + len(entries):
            self._tell(entries[chosen - _FIRST_COMMAND][0])
