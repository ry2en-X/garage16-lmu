"""feed.py — the activity list of the main window.

One line per event with the time, a small picture and a colour for what kind of event it was; at most 200
lines (the oldest go). A line that is about a lap carries the lap's key: a click (or Return / space on the selected
line) opens the lap's analysis, but only once the server has the lap. Built on ttk.Treeview (styled in theme.py),
so the arrow keys, the focus ring and the scroll bar come for free. A line that is too long for the window is cut
with "…"; its full text is the tooltip.

Used by client/gui/app.py. UI thread only.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from tkinter import ttk
from typing import Callable, Deque, Iterable, List, Optional

from client.gui.status import UPLOAD_DONE, UPLOAD_STATES
from client.gui.theme import theme_of
from client.gui.widgets import Tooltip, surface_of
from client.i18n import t

MAX_ENTRIES = 200
ICON, ICON_SPACE = 14, 8       # the picture of a line and the gap between it and the time (design pixels)

# kind -> (picture, colour token of the palette for the picture, colour token for the text)
KINDS = {
    "info": ("dot", "muted", "text"),
    "good": ("check", "valid", "text"),
    "warn": ("alert", "gold", "text"),
    "error": ("cross", "signal_text", "text"),
    "best": ("up", "best", "best"),
    "lap": ("flag", "text", "text"),
    "lap_best": ("flag", "best", "best"),
    "lap_invalid": ("flag", "signal_text", "signal_text"),
}


@dataclass
class FeedEntry:
    stamp: str
    text: str                      # already in the language of the moment, for a lap without the upload part
    kind: str = "info"
    key: Optional[str] = None      # the lap this line is about (LapResult.key)
    state: Optional[str] = None    # the lap's upload state (status.UPLOAD_STATES), shown at the end of the line

    def shown(self) -> str:
        known = UPLOAD_STATES.get(self.state or "")
        if known is None or (self.state == UPLOAD_DONE and self.kind != "lap_invalid"):
            return self.text                  # a valid lap that is uploaded: the green tick says so, the words are not needed
        return f"{self.text} · {t(known[2])}"

    def look(self):
        """(picture, picture colour token, text colour token). A lap that does not count keeps its red ✗ — a green tick
        would read as "valid"; how far its upload is stays in the words."""
        icon, color, text_color = KINDS.get(self.kind, KINDS["info"])
        known = UPLOAD_STATES.get(self.state or "")
        if known and self.kind.startswith("lap") and self.kind != "lap_invalid":
            icon, color = known[0], known[1]
        elif self.kind == "lap_invalid":
            icon, color = "cross", "signal_text"
        return icon, color, text_color


def fit_text(font, text: str, room: int) -> str:
    """`text` cut with "…" so that it is at most `room` pixels wide in `font`."""
    if room <= 1 or font.measure(text) <= room:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if font.measure(text[:middle].rstrip() + "…") <= room else (low, middle - 1)
    return text[:low].rstrip() + "…"


class ActivityFeed(ttk.Frame):
    MAX_ENTRIES = MAX_ENTRIES

    def __init__(self, parent, height: int = 4, on_open: Optional[Callable[[str], None]] = None):
        super().__init__(parent, style=f"{surface_of(parent)}TFrame")
        self.on_open = on_open                           # called with the lap's key when a lap line is chosen
        self.entries: Deque[FeedEntry] = deque(maxlen=MAX_ENTRIES)
        self._ids: List[str] = []                        # tree item ids, oldest first, parallel to entries
        self._fit_timer = None
        self._hover: Optional[str] = None
        self.surface = surface_of(parent)
        # the ring that shows where the keyboard is (the list has none of its own): 2 px in the colour of the card, in the text colour with focus
        self.ring = ttk.Frame(self, style=f"{self.surface}TFrame", padding=theme_of(self).px(2))
        self.tree = ttk.Treeview(self.ring, columns=("text",), show="tree", selectmode="browse", height=height)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=self._scrolled)
        self.ring.pack(side="left", fill="both", expand=True)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<FocusIn>", self._focused, add="+")
        self.tree.bind("<FocusOut>", lambda _e: self.ring.configure(style=f"{self.surface}TFrame"), add="+")
        self.tree.column("text", anchor="w", stretch=True)
        self._size_columns()
        self.tooltip = Tooltip(self.tree, self._hover_text, at_pointer=True)
        self.tree.bind("<Motion>", self._motion, add="+")
        self.tree.bind("<Leave>", lambda _e: self._left(), add="+")
        self.tree.bind("<ButtonRelease-1>", self._clicked, add="+")
        for key in ("<Return>", "<space>"):
            self.tree.bind(key, self._activated, add="+")
        self.tree.bind("<Configure>", lambda _e: self._fit_soon(), add="+")
        self.bind("<<ThemeChanged>>", lambda _e: self._recolor(), add="+")
        self._recolor()

    # ------------------------------------------------------------------ content

    def add(self, text: str, kind: str = "info", key: Optional[str] = None, stamp: Optional[str] = None,
            state: Optional[str] = None) -> FeedEntry:
        entry = FeedEntry(stamp if stamp is not None else time.strftime("%H:%M"), " ".join(text.split()), kind, key, state)
        at_end = not self.tree.winfo_viewable() or self.tree.yview()[1] >= 0.999
        if len(self.entries) == self.MAX_ENTRIES:
            self.tree.delete(self._ids.pop(0))
        self.entries.append(entry)
        self._ids.append(self.tree.insert("", "end", text=entry.stamp))
        self._draw_row(len(self._ids) - 1)
        if at_end:
            self.after_idle(self._to_end)           # after the layout: the list may not have its size yet
        return entry

    def _to_end(self) -> None:
        if self._ids and self.winfo_exists():
            self.tree.see(self._ids[-1])

    def set_state(self, key: str, state: str) -> Optional[FeedEntry]:
        """The upload of the lap `key` is at `state`. The newest line of that lap changes."""
        for index in range(len(self.entries) - 1, -1, -1):
            if self.entries[index].key == key and self.entries[index].kind.startswith("lap"):
                self.entries[index].state = state
                self._draw_row(index)
                return self.entries[index]
        return None

    def restore(self, entries: Iterable[FeedEntry]) -> None:
        for entry in entries:
            self.add(entry.text, entry.kind, entry.key, entry.stamp, entry.state)

    def texts(self) -> List[str]:
        return [e.shown() for e in self.entries]

    def has_lap(self, key: str) -> bool:
        return any(e.key == key for e in self.entries)

    # ------------------------------------------------------------------ drawing

    def _size_columns(self) -> None:
        theme = theme_of(self)
        stamp = theme.font("G16Body").measure("00:00") + theme.px(ICON + ICON_SPACE + 12)      # picture with its gap, the time, some air
        self.tree.column("#0", width=stamp, minwidth=stamp, stretch=False)

    def _draw_row(self, index: int) -> None:
        theme, entry = theme_of(self), self.entries[index]
        icon, color, text_color = entry.look()
        item = self._ids[index]
        self.tree.item(item, image=theme.spaced_icon(icon, getattr(theme.palette, color), ICON, ICON_SPACE),
                       values=(self._cut(entry.shown()),), tags=(text_color,))

    def _cut(self, text: str) -> str:
        theme = theme_of(self)
        room = self.tree.column("text", "width") - theme.px(12)
        return fit_text(theme.font("G16Body"), text, room)

    def _fit_soon(self) -> None:
        if self._fit_timer is None:
            self._fit_timer = self.after(60, self._refit)

    def _refit(self) -> None:
        self._fit_timer = None
        for index in range(len(self._ids)):
            entry = self.entries[index]
            self.tree.set(self._ids[index], "text", self._cut(entry.shown()))

    def _recolor(self) -> None:
        theme = theme_of(self)
        p = theme.palette
        for token in {look[2] for look in KINDS.values()}:
            self.tree.tag_configure(token, foreground=getattr(p, token))
        self._size_columns()
        for index in range(len(self._ids)):
            self._draw_row(index)

    def _scrolled(self, first: str, last: str) -> None:
        needed = float(first) > 0 or float(last) < 1
        if needed and not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", padx=(theme_of(self).px(4), 0), before=self.ring)
        elif not needed and self.bar.winfo_manager():
            self.bar.pack_forget()
        self.bar.set(first, last)

    # ------------------------------------------------------------------ mouse and keyboard

    def _entry_at(self, item: str) -> Optional[FeedEntry]:
        try:
            return self.entries[self._ids.index(item)] if item else None
        except ValueError:
            return None

    def _hover_text(self) -> str:
        entry = self._entry_at(self._hover or "")
        if entry is None:
            return ""
        full = entry.shown()
        return full if full != self.tree.set(self._hover, "text") else ""

    def _motion(self, event) -> None:
        item = self.tree.identify_row(event.y)
        entry = self._entry_at(item)
        self.tree.configure(cursor="hand2" if entry is not None and entry.key else "")
        if item != self._hover:
            self._hover = item
            self.tooltip.hide()
            if item:
                self.tooltip._schedule()

    def _left(self) -> None:
        self._hover = None
        self.tooltip.hide()

    def _clicked(self, event) -> None:
        self._open(self._entry_at(self.tree.identify_row(event.y)))

    def _focused(self, _event) -> None:
        """The keyboard arrived (Tab): the ring shows it, and the newest line is chosen so that arrow keys and Return work at once."""
        self.ring.configure(style="Focus.TFrame")
        if self._ids and not self.tree.selection():
            self.tree.selection_set(self._ids[-1])
            self.tree.focus(self._ids[-1])
            self.tree.see(self._ids[-1])

    def _activated(self, _event) -> None:
        selected = self.tree.selection()
        self._open(self._entry_at(selected[0]) if selected else None)

    def _open(self, entry: Optional[FeedEntry]) -> None:
        if entry is not None and entry.key and self.on_open is not None:
            self.on_open(entry.key)
