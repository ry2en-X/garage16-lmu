"""placement.py — where a window goes when it opens again: size and position that were remembered, but never
somewhere the driver cannot see it (the second screen was unplugged, the resolution or the scaling changed).

Pure arithmetic on rectangles, no tkinter, so it is easy to test. A rectangle is (left, top, right, bottom) in
the pixels of the shared desktop (a screen to the left of the main one has negative coordinates).

What is saved (client_config.json, key "window" / "compact_window"):
    {"w": 640, "h": 712, "x": 120, "y": 80}
w and h are DESIGN pixels (what it is at 100 % scaling; client/gui/theme.py px()): the same window is as large on
a 150 % screen as on a 100 % one. x and y are real desktop pixels. Compact: only x and y.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

Rect = Tuple[int, int, int, int]
TITLE_BAR = 32            # design pixels of the window's top edge that must be on a screen to grab it
MIN_VISIBLE_WIDTH = 120


def _number(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) < 1e6 else None


def parse(saved) -> Optional[dict]:
    """The saved dictionary with only usable numbers in it, or None."""
    if not isinstance(saved, dict):
        return None
    out = {key: _number(saved.get(key)) for key in ("w", "h", "x", "y")}
    out = {key: value for key, value in out.items() if value is not None}
    if ("w" in out) != ("h" in out) or ("x" in out) != ("y" in out) or not out:
        return None
    if "w" in out and (out["w"] <= 0 or out["h"] <= 0):
        return None
    return out


def _overlap(a: Rect, b: Rect) -> int:
    width, height = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(width, 0) * max(height, 0)


def _screen_for(rect: Rect, screens: Sequence[Rect]) -> Rect:
    return max(screens, key=lambda screen: (_overlap(rect, screen), screen is screens[0]))


def screen_for(rect: Rect, screens: Sequence[Rect]) -> Rect:
    """The screen on which most of `rect` lies (the main one when it is on none)."""
    return _screen_for(rect, screens)


def place(saved, scale: float, screens: Sequence[Rect], default: Tuple[int, int], least: Tuple[int, int]) -> Tuple[int, int, Optional[Tuple[int, int]]]:
    """(width, height, (x, y) or None) for a window that opens.

    saved    what parse() returned (or None); sizes in design pixels
    scale    the scaling of the screen it opens on (1.0 = 100 %)
    screens  work areas of all screens, the main one first (never empty: pass the one screen Tk knows)
    default  width and height in real pixels without anything saved
    least    smallest width and height in real pixels

    The size is kept between `least` and the biggest screen. The position is only kept when the window's title
    bar can be reached on some screen; then the window is pushed completely onto the screen it is mostly on. Otherwise
    None: the window manager places it (or the caller centres it on the main screen)."""
    saved = parse(saved) or {}
    width = round(saved["w"] * scale) if "w" in saved else default[0]
    height = round(saved["h"] * scale) if "h" in saved else default[1]
    biggest = max(screens, key=lambda s: (s[2] - s[0]) * (s[3] - s[1]))
    width = max(least[0], min(width, biggest[2] - biggest[0]))
    height = max(least[1], min(height, biggest[3] - biggest[1]))
    if "x" not in saved:
        return width, height, None
    x, y = round(saved["x"]), round(saved["y"])
    strip = (x, y, x + width, y + max(round(TITLE_BAR * scale), 1))
    reachable = any(_overlap(strip, s) >= min(width, round(MIN_VISIBLE_WIDTH * scale)) * (strip[3] - strip[1]) for s in screens)
    if not reachable:
        return width, height, None
    screen = _screen_for((x, y, x + width, y + height), screens)
    width, height = min(width, screen[2] - screen[0]), min(height, screen[3] - screen[1])
    x = max(screen[0], min(x, screen[2] - width))
    y = max(screen[1], min(y, screen[3] - height))
    return width, height, (x, y)


def centered(width: int, height: int, screens: Sequence[Rect]) -> Tuple[int, int]:
    """Top left corner for a window in the middle of the main screen."""
    left, top, right, bottom = screens[0]
    return left + max((right - left - width) // 2, 0), top + max((bottom - top - height) // 3, 0)


def fit(width: int, height: int, x: int, y: int, screens: Sequence[Rect]) -> Tuple[int, int]:
    """The top left corner closest to (x, y) at which a window of this size lies completely on the screen it is mostly
    on (a window larger than that screen starts at the screen's corner). For a dialog that opens next to the main window."""
    screen = _screen_for((x, y, x + width, y + height), screens)
    return (max(screen[0], min(x, screen[2] - width)), max(screen[1], min(y, screen[3] - height)))


def to_saved(width: int, height: int, x: int, y: int, scale: float) -> dict:
    """What to write down for a window of this real size at this place."""
    return {"w": round(width / scale), "h": round(height / scale), "x": int(x), "y": int(y)}


def screens_of(root) -> List[Rect]:
    """The work areas of all screens: from Windows when it can tell, else the one screen Tk knows."""
    from client.gui import windows

    found = windows.monitors()
    if found:
        return found
    left, top = root.winfo_vrootx(), root.winfo_vrooty()
    return [(left, top, left + root.winfo_vrootwidth(), top + root.winfo_vrootheight())]
