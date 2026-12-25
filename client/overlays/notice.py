"""notice.py — "Overlays on" / "Overlays off" for a moment after Shift + F8, over the game and over its menu.

Like the overlays' own windows (window.py): open from the start and transparent, never active, the mouse goes through."""

from __future__ import annotations

import tkinter as tk
from typing import Optional, Tuple

from client.gui import placement, windows
from client.i18n import t
from client.overlays.base import Look

SHOW_S = 2.5
SIZE, SPOT = (360, 64), (0.5, 0.25)              # design pixels; its middle on the main screen


class Notice:
    def __init__(self, root: tk.Tk, look: Look):
        self._root, self._look = root, look
        self.text: Tuple[str, str] = ("", "")
        self._until: Optional[float] = None
        self.window = tk.Toplevel(root, takefocus=0)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.title("Garage16")
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.0)
        self.canvas = tk.Canvas(self.window, background=look.palette.panel, highlightthickness=0, borderwidth=0, takefocus=0)
        self.canvas.pack(fill="both", expand=True)
        self._place()
        windows.show_without_focus(self.window)
        self.window.attributes("-alpha", 0.0)             # again: showing it may have reset that
        windows.set_click_through(self.window, True)

    def _place(self) -> float:
        scale = windows.scale_of_main_screen() or self._look._theme.scale
        left, top, right, bottom = placement.screens_of(self._root)[0]
        width, height = (round(v * scale) for v in SIZE)
        x, y = left + round((right - left) * SPOT[0] - width / 2), top + round((bottom - top) * SPOT[1] - height / 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        return scale

    def say(self, now: float, on: bool, later: bool) -> None:
        """`later`: they are on, but the driver is in the menu, where they are not shown."""
        self.text = (t("Overlays on") if on else t("Overlays off"), t("You see them as soon as you are in the car") if on and later else "")
        scale, p = self._place(), self._look.palette
        middle, (width, height) = SIZE[0] * scale / 2, (round(v * scale) for v in SIZE)
        self.canvas.delete("all")
        self.canvas.create_rectangle(0, 0, round(5 * scale), height, fill=p.valid_fill if on else p.muted, width=0)
        self.canvas.create_text(middle, height * (0.34 if self.text[1] else 0.5), text=self.text[0], fill=p.text, font=self._look.font("body", 20 * scale, bold=True))
        self.canvas.create_text(middle, height * 0.72, text=self.text[1], fill=p.muted, font=self._look.font("body", 13 * scale), width=width - 20 * scale)
        self._until = now + SHOW_S
        self.window.attributes("-alpha", 0.95)
        self.keep_in_front()

    def look(self, now: float) -> None:
        if self._until is not None and now >= self._until:
            self._until = None
            self.window.attributes("-alpha", 0.0)
            windows.set_click_through(self.window, True)

    def keep_in_front(self) -> None:
        windows.set_click_through(self.window, True)      # Tk may have written the window's style anew
        windows.keep_topmost(self.window)

    def destroy(self) -> None:
        self.window.destroy()
