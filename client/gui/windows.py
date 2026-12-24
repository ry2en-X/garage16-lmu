"""windows.py — the few Windows calls behind a proper window: sharp on scaled screens, a title bar in the
window's colour, the app's own fonts, "dark or light like Windows".

Every function does nothing (and says so in its return value) anywhere but on Windows, and never raises:
all of this is looks, none of it may stop the client from recording. ctypes only, no extra package.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

logger = logging.getLogger("garage16.windows")

BASE_DPI = 96

_PER_MONITOR_AWARE_V2 = -4
_PER_MONITOR_AWARE = -3
_PROCESS_PER_MONITOR_DPI_AWARE = 2
_E_ACCESSDENIED = -2147024891            # already decided (a manifest, or a second call): fine

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19  # Windows 10 before 2004
_DWMWA_CAPTION_COLOR = 35                # Windows 11
_DWMWA_TEXT_COLOR = 36

_FR_PRIVATE = 0x10
_SPI_GETCLIENTAREAANIMATION = 0x1042
_WM_NCACTIVATE = 0x0086

_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def is_windows() -> bool:
    return sys.platform == "win32"


def enable_dpi_awareness() -> str:
    """Tells Windows that this process draws at the screen's real resolution. Must run before the first Tk
    window exists. Without it Windows enlarges the finished picture and everything is blurred at 125–200 %.
    Returns what worked: "per-monitor-v2", "per-monitor", "system" or "" (nothing / not Windows)."""
    if not is_windows():
        return ""
    import ctypes

    try:                                                                  # Windows 10 1703 and later
        set_context = ctypes.windll.user32.SetProcessDpiAwarenessContext
        set_context.argtypes, set_context.restype = [ctypes.c_void_p], ctypes.c_int
        for context, name in ((_PER_MONITOR_AWARE_V2, "per-monitor-v2"), (_PER_MONITOR_AWARE, "per-monitor")):
            if set_context(ctypes.c_void_p(context)):
                return name
    except Exception:  # noqa: BLE001
        logger.debug("SetProcessDpiAwarenessContext is not available", exc_info=True)
    try:                                                                  # Windows 8.1
        if ctypes.windll.shcore.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE) in (0, _E_ACCESSDENIED):
            return "per-monitor"
    except Exception:  # noqa: BLE001
        logger.debug("SetProcessDpiAwareness is not available", exc_info=True)
    try:
        if ctypes.windll.user32.SetProcessDPIAware():
            return "system"
    except Exception:  # noqa: BLE001
        logger.debug("SetProcessDPIAware is not available", exc_info=True)
    return ""


def window_handle(window) -> Optional[int]:
    """The handle of a Tk window's frame (the one with the title bar)."""
    try:
        return int(window.wm_frame(), 16) or None
    except Exception:  # noqa: BLE001
        return None


def dpi_of(window) -> Optional[int]:
    """The DPI of the screen this window is on (96 = 100 %), None when it cannot be told."""
    if not is_windows():
        return None
    import ctypes

    user32 = ctypes.windll.user32
    for ask in (lambda: user32.GetDpiForWindow(ctypes.c_void_p(window_handle(window) or 0)), lambda: user32.GetDpiForSystem()):
        try:
            dpi = int(ask())
        except Exception:  # noqa: BLE001 — before Windows 10 1607
            continue
        if 48 <= dpi <= 960:
            return dpi
    return None


def mouse_button_is_down() -> bool:
    """True while the user still drags the window (left or, with swapped buttons, right)."""
    if not is_windows():
        return False
    try:
        import ctypes

        return any(ctypes.windll.user32.GetAsyncKeyState(button) & 0x8000 for button in (1, 2))
    except Exception:  # noqa: BLE001
        return False


def bring_to_front(window) -> bool:
    """Asks Windows to make this window the active one. False when it stayed behind (Windows protects the program the
    user is working in). Elsewhere Tk's own lift() is all there is: True."""
    if not is_windows():
        return True
    handle = window_handle(window)
    if handle is None:
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.SetForegroundWindow(ctypes.c_void_p(handle))
        return user32.GetForegroundWindow() == handle
    except Exception:  # noqa: BLE001
        logger.debug("Window not brought to the front", exc_info=True)
        return False


def flash_taskbar(window) -> None:
    """The button in the taskbar flashes until the window is opened (FlashWindowEx)."""
    if not is_windows():
        return
    try:
        import ctypes
        from ctypes import wintypes

        class FlashInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", ctypes.c_void_p), ("dwFlags", wintypes.DWORD),
                        ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]

        tray_until_foreground = 0x2 | 0xC
        info = FlashInfo(ctypes.sizeof(FlashInfo), window_handle(window), tray_until_foreground, 5, 0)
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception:  # noqa: BLE001
        logger.debug("Taskbar button not flashed", exc_info=True)


def prefers_light() -> Optional[bool]:
    """Windows Settings → Personalisation → Colours, "app mode". None when it cannot be read."""
    if not is_windows():
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return bool(value)
    except (ImportError, OSError):
        return None


def animations_enabled() -> bool:
    """False when the user switched animations off in Windows (accessibility)."""
    if not is_windows():
        return True
    try:
        import ctypes

        enabled = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    except Exception:  # noqa: BLE001
        pass
    return True


def _colorref(color: str) -> int:
    """"#RRGGBB" -> 0x00BBGGRR, the way Windows wants it."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return r | g << 8 | b << 16


def style_title_bar(window, dark: bool, background: str, text: str) -> bool:
    """Title bar dark or light; on Windows 11 in exactly the window's colours. The window must be visible
    (Tk creates its frame when it is first shown) — client/gui/theme.py calls this on <Map>."""
    if not is_windows():
        return False
    handle = window_handle(window)
    if handle is None:
        return False
    try:
        import ctypes

        hwnd = ctypes.c_void_p(handle)

        def set_attribute(attribute: int, value: int) -> bool:
            data = ctypes.c_int(value)
            return ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data)) == 0

        done = (set_attribute(_DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark))
                or set_attribute(_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, int(dark)))
        set_attribute(_DWMWA_CAPTION_COLOR, _colorref(background))       # refused before Windows 11
        set_attribute(_DWMWA_TEXT_COLOR, _colorref(text))
        # Windows 10 repaints the title bar only when the window gains or loses the focus
        user32 = ctypes.windll.user32
        active = user32.GetForegroundWindow() == handle
        user32.SendMessageW(hwnd, _WM_NCACTIVATE, int(not active), 0)
        user32.SendMessageW(hwnd, _WM_NCACTIVATE, int(active), 0)
        return done
    except Exception:  # noqa: BLE001
        logger.debug("Title bar not styled", exc_info=True)
        return False


_loaded_fonts: set = set()


def load_private_fonts(paths: Iterable[Path]) -> int:
    """Makes .ttf files usable in THIS process only (nothing is installed, no admin rights). Must run
    before Tk looks up the families. Returns how many files are loaded."""
    if not is_windows():
        return 0
    import ctypes

    for path in paths:
        if path in _loaded_fonts:
            continue
        try:
            if ctypes.windll.gdi32.AddFontResourceExW(ctypes.c_wchar_p(str(path)), _FR_PRIVATE, None):
                _loaded_fonts.add(path)
            else:
                logger.info("Font %s was not accepted by Windows", path.name)
        except Exception:  # noqa: BLE001
            logger.debug("Font %s not loaded", path, exc_info=True)
    return len(_loaded_fonts)


def monitors() -> List[Tuple[int, int, int, int]]:
    """The work area (without the task bar) of every connected screen as (left, top, right, bottom) in pixels of the
    shared desktop; the main screen first. Empty when it cannot be told (not Windows, or a failed call): the caller
    then falls back on what Tk says about the one screen."""
    if not is_windows():
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        found: List[Tuple[int, Tuple[int, int, int, int]]] = []

        def callback(handle, _dc, _rect, _data) -> int:
            info = MonitorInfo()
            info.size = ctypes.sizeof(MonitorInfo)
            if ctypes.windll.user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                work = info.work
                found.append((info.flags & 1, (work.left, work.top, work.right, work.bottom)))      # 1 = the main screen
            return 1

        procedure = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
        ctypes.windll.user32.EnumDisplayMonitors(None, None, procedure(callback), 0)
        return [rect for _, rect in sorted(found, key=lambda item: -item[0])]
    except Exception:  # noqa: BLE001
        logger.debug("Screens not listed", exc_info=True)
        return []
