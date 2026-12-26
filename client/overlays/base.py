"""base.py — what every overlay is made of. See client/overlays/__init__.py for how to add one."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from typing import Dict, Tuple

from client.gui.theme import BODY_FAMILIES, DARK, DISPLAY_FAMILIES, MONO_FAMILIES, theme_of

FAMILIES = {"display": DISPLAY_FAMILIES, "mono": MONO_FAMILIES, "body": BODY_FAMILIES}


def mix(color: str, ground: str, share: float) -> str:
    """`share` of `color` over `ground` (tkinter has no transparent lines)."""
    parts = [(int(color[i:i + 2], 16), int(ground[i:i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02X}" for a, b in parts)


class Look:
    """Colours and fonts. Always the dark palette: over the game a light window blinds."""
    palette = DARK

    def __init__(self, widget: tk.Misc):
        self._root, self._theme = widget._root(), theme_of(widget)
        self._fonts: Dict[tuple, tkfont.Font] = {}

    def font(self, kind: str, pixels: float, bold: bool = False) -> tkfont.Font:
        key = (kind, max(round(pixels), 7), bold)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(root=self._root, family=self._theme.family(FAMILIES[kind]), size=-key[1], weight="bold" if bold else "normal")
        return self._fonts[key]

    def pale(self, color: str, share: float = 0.4) -> str:
        return mix(color, self.palette.panel, share)


class Overlay:
    """One overlay on one canvas. The same object draws the window over the game, the edit mode and the preview in the tab."""

    key = ""
    title = ""                               # N_("…")
    about = ""                               # N_("…"), one line for the settings
    size: Tuple[int, int] = (220, 90)        # design pixels at first
    least: Tuple[int, int] = (120, 50)
    in_pits = False                          # True: has something real to say in the pit lane, too (else an example is shown there)
    spot: Tuple[float, float] = (0.5, 0.1)   # its middle on the main screen at first, as shares of width and height

    def __init__(self, canvas: tk.Canvas, look: Look):
        self.canvas, self.look = canvas, look
        self.width = self.height = 0
        self._shown: Dict[tuple, object] = {}

    def resize(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self.canvas.delete("overlay")
        self._shown.clear()
        self.layout(width, height)
        self.canvas.addtag_all("overlay")

    def set(self, item: int, **options) -> None:
        """itemconfigure, but only when something changes: Tk draws again whatever is configured."""
        for name, value in options.items():
            if self._shown.get((item, name)) != value:
                self._shown[(item, name)] = value
                self.canvas.itemconfigure(item, **{name: value})

    def move(self, item: int, *coords: float) -> None:
        if self._shown.get((item, "coords")) != coords:
            self._shown[(item, "coords")] = coords
            self.canvas.coords(item, *coords)

    # ------------------------------------------------------------------ for the overlay itself

    def layout(self, width: int, height: int) -> None:
        """Creates the canvas items for this size (real pixels). The canvas is empty."""
        raise NotImplementedError

    def draw(self, view) -> bool:
        """Moves them. False: nothing to say now, the window is not visible."""
        raise NotImplementedError
