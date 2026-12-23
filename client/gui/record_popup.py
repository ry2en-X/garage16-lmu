"""record_popup.py — the small window in the corner of the screen when a new record was driven (V1.0.9).

Garage16's own window instead of a Windows notification: it looks like Garage16 and is gone after a few seconds. The one rule
above all others: it never becomes the active window, or LMU would lose the wheel and the keyboard in the middle of a lap
(client/gui/windows.py show_without_focus(): WS_EX_NOACTIVATE, no title bar, no button in the taskbar).

    popup = RecordPopup(root, open_lap)
    popup.show_own(record)               # at once; takes the place of what is on screen
    popup.show_others(records, total)    # waits until the window is free; several records become one window

A click opens the lap (in a list of several: the lap clicked on), the × only closes. While the mouse is over it, it stays.
It opens in the bottom right corner of the MAIN screen's work area (above the taskbar) and is drawn at that screen's
scaling, whatever the scaling of the main window is — hence the fonts of its own. Which records are told at all is decided by
the setting (client/config.py record_level) in client/gui/app.py and client/main.py. UI thread only.
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from client.gui import placement, windows
from client.gui.status import RECORD_TITLES, Record, format_time
from client.gui.theme import theme_of
from client.gui.widgets import elide
from client.i18n import t
from client.tracks import short_track_name

logger = logging.getLogger("garage16.record_popup")

SHOWN_MS = 8000
MOUSE_OVER_MS = 1000
WIDTH, MARGIN = 332, 16           # design pixels
MAX_ROWS = 3                      # of several records the first ones are named, then "+2 more"


def _place_and_car(record: Record) -> str:
    return " · ".join(part for part in (short_track_name(record.track), record.car) if part)


class RecordPopup:
    def __init__(self, root: tk.Tk, open_lap: Optional[Callable[[int], None]] = None):
        self._root, self._open_lap = root, open_lap
        self.window: Optional[tk.Toplevel] = None
        self._waiting: Optional[Tuple[Tuple[Record, ...], int]] = None
        self._timer = None
        self._fonts: Dict[str, tkfont.Font] = {}
        self._scale = 1.0

    # ------------------------------------------------------------------ what is shown

    @property
    def visible(self) -> bool:
        return self.window is not None and bool(self.window.winfo_exists())

    def show_own(self, record: Record) -> None:
        self._open((record,), 1)

    def show_others(self, records: Sequence[Record], total: int = 0) -> None:
        records = tuple(records)
        if not records:
            return
        total = max(total, len(records))
        if self.visible:                                          # the driver's own record is on screen: this one waits
            earlier, count = self._waiting or ((), 0)
            self._waiting = records + earlier, total + count
        else:
            self._open(records, total)

    def close(self) -> None:
        """Closes it; what was waiting comes next."""
        self.destroy()
        waiting, self._waiting = self._waiting, None
        if waiting is not None:
            self._open(*waiting)

    def destroy(self) -> None:
        if self._timer is not None:
            self._root.after_cancel(self._timer)
            self._timer = None
        if self.visible:
            self.window.destroy()
        self.window = None

    # ------------------------------------------------------------------ building

    def _px(self, design_pixels: float) -> int:
        return max(round(design_pixels * self._scale), 1)

    def _open(self, records: Tuple[Record, ...], total: int) -> None:
        self.destroy()
        try:
            self._build(records, total)
        except Exception:  # noqa: BLE001 — the hint in the main window says the same: never let this disturb it
            logger.exception("The record window could not be shown")
            self.destroy()

    def _build(self, records: Tuple[Record, ...], total: int) -> None:
        theme = theme_of(self._root)
        self._scale = windows.scale_of_main_screen() or theme.scale
        px, self._fonts = self._px, {}
        for name, like, size, weight in (("title", "G16Heading", 15, "bold"), ("time", "G16Number", 24, "bold"), ("row", "G16Mono", 14, "bold"),
                                         ("body", "G16Body", 14, "normal"), ("small", "G16Small", 12, "normal"), ("close", "G16Body", 18, "normal")):
            self._fonts[name] = tkfont.Font(root=self._root, family=theme.font(like).actual("family"), size=-px(size), weight=weight)

        window = self.window = tk.Toplevel(self._root, takefocus=0)
        window.withdraw()
        window.overrideredirect(True)                             # no title bar, no button in the taskbar
        window.attributes("-topmost", True)
        window.title("Garage16")
        outline = ttk.Frame(window, style="Outline.TFrame", padding=1)
        outline.pack(fill="both", expand=True)
        ttk.Frame(outline, style=f"{'Plain' if records[0].driver else 'Best'}.Bar.TFrame", width=px(4)).pack(side="left", fill="y")
        card = ttk.Frame(outline, style="Card.TFrame", padding=(px(12), px(8), px(12), px(12)))
        card.pack(side="left", fill="both", expand=True)

        head = ttk.Frame(card, style="Card.TFrame")
        head.pack(fill="x", pady=(0, px(6)))
        logo = theme.logo(20 * self._scale / theme.scale)
        if logo is not None:
            ttk.Label(head, image=logo, style="Card.TLabel").pack(side="left", padx=(0, px(8)))
        title = t("{0} new Garage16 Bests", total) if total > 1 else t(RECORD_TITLES[records[0].kind])
        self._text(head, title, "title").pack(side="left")
        close = self._text(head, "×", "close", "Muted")
        close.configure(cursor="hand2")
        close.pack(side="right")

        room = px(WIDTH) - px(4) - 2 * px(12) - 2                 # the width of a line of text
        rows: List[Tuple[ttk.Frame, Record]] = []
        for index, record in enumerate(records[:MAX_ROWS] if total > 1 else records[:1]):
            row = ttk.Frame(card, style="Card.TFrame")
            row.pack(fill="x", pady=(px(6) if index else 0, 0))
            (self._several if total > 1 else self._single)(row, record, room)
            rows.append((row, record))
        if total > len(rows):
            self._text(card, t("+{0} more", total - len(rows)), "small", "Muted").pack(anchor="w", pady=(px(6), 0))

        self._clicks(outline, rows[0][1])
        for row, record in rows:
            self._clicks(row, record)
        close.bind("<ButtonRelease-1>", lambda _e: self.close())

        window.update_idletasks()
        width, height = px(WIDTH), outline.winfo_reqheight()
        left, top, right, bottom = placement.screens_of(self._root)[0]
        window.geometry(f"{width}x{height}+{max(right - width - px(MARGIN), left)}+{max(bottom - height - px(MARGIN), top)}")
        windows.show_without_focus(window)
        self._timer = self._root.after(SHOWN_MS, self._time_is_up)

    def _text(self, parent, text: str, font: str, role: str = "") -> ttk.Label:
        return ttk.Label(parent, text=text, style=f"{role + '.' if role else ''}Card.TLabel", font=self._fonts[font], takefocus=0)

    def _line(self, parent, text: str, font: str, room: int, role: str = "") -> ttk.Label:
        return self._text(parent, elide(self._fonts[font], text, room), font, role)

    def _single(self, row, record: Record, room: int) -> None:
        line = ttk.Frame(row, style="Card.TFrame")
        line.pack(fill="x")
        self._text(line, format_time(record.lap_time), "time").pack(side="left")
        if record.gain:
            self._text(line, t("{0} faster than before", f"{record.gain:.3f} s"), "small", "Muted").pack(side="left", anchor="s", padx=(self._px(12), 0), pady=(0, self._px(4)))
        for text, font, role in ((record.driver, "body", ""), (_place_and_car(record), "body", "Muted")):
            if text:
                self._line(row, text, font, room, role).pack(anchor="w")

    def _several(self, row, record: Record, room: int) -> None:
        time = self._text(row, format_time(record.lap_time), "row")
        time.pack(side="left", anchor="n", padx=(0, self._px(12)))
        texts = ttk.Frame(row, style="Card.TFrame")
        texts.pack(side="left", fill="x")
        room -= time.winfo_reqwidth() + self._px(12)
        self._line(texts, record.driver, "body", room).pack(anchor="w")
        self._line(texts, _place_and_car(record), "small", room, "Muted").pack(anchor="w")

    # ------------------------------------------------------------------ the mouse and the clock

    def _clicks(self, top, record: Record) -> None:
        """A click anywhere on `top` opens this record's lap (a later call for a part of it wins there)."""
        opens = self._open_lap is not None and record.lap_id is not None

        def click(_event) -> None:
            self.close()
            if opens:
                self._open_lap(record.lap_id)

        def every(widget):
            yield widget
            for child in widget.winfo_children():
                yield from every(child)

        for widget in every(top):
            widget.bind("<ButtonRelease-1>", click)
            if opens:
                widget.configure(cursor="hand2")

    def _time_is_up(self) -> None:
        self._timer = None
        if not self.visible:
            return
        window = self.window
        x, y = window.winfo_pointerxy()
        if window.winfo_rootx() <= x < window.winfo_rootx() + window.winfo_width() and window.winfo_rooty() <= y < window.winfo_rooty() + window.winfo_height():
            self._timer = self._root.after(MOUSE_OVER_MS, self._time_is_up)
            return
        self.close()
