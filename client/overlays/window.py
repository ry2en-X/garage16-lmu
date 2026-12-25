"""window.py — one overlay's window over the game.

No title bar, always in front, never the active window, and the mouse goes through it to the game (Windows: WS_EX_TRANSPARENT,
WS_EX_NOACTIVATE). Only in edit mode it takes the mouse: drag it to move it, drag the corner to change its size. As in
client/gui/record_popup.py everything Windows-specific is in client/gui/windows.py. While an overlay has nothing to say its
window is made fully transparent instead of being closed: opening a window is the moment at which a game could lose the focus."""

from __future__ import annotations

import logging
import tkinter as tk
from typing import Callable, Optional, Type

from client.gui import placement, windows
from client.i18n import t
from client.overlays.base import Look, Overlay

logger = logging.getLogger("garage16.overlays")

GRIP = 16                      # design pixels of the corner that changes the size


class OverlayWindow:
    def __init__(self, root: tk.Tk, overlay: Type[Overlay], look: Look, saved: Optional[dict], opacity: int,
                 on_placed: Callable[[str, dict], None], on_done: Callable[[], None]):
        self.key, self.kind = overlay.key, overlay
        self._root, self._look, self._saved, self._opacity = root, look, saved, opacity
        self._on_placed, self._on_done = on_placed, on_done
        self.editing = self._example = False
        self._visible: Optional[bool] = None
        self._drag: Optional[tuple] = None
        self.window = tk.Toplevel(root, takefocus=0)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.title("Garage16")
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.0)
        p = look.palette
        self.canvas = tk.Canvas(self.window, background=p.panel, highlightthickness=0, borderwidth=0, takefocus=0)
        self.canvas.pack(fill="both", expand=True)
        self.overlay = overlay(self.canvas, look)
        self.scale = 1.0
        self.place()
        windows.show_without_focus(self.window)
        windows.set_click_through(self.window, True)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)

    # ------------------------------------------------------------------ size and place

    def place(self) -> None:
        """Where it was the last time, if that is on a screen that exists now; otherwise its standard place on the main screen."""
        screens = placement.screens_of(self._root)
        saved = placement.parse(self._saved) or {}
        spot = (round(saved["x"]), round(saved["y"])) if "x" in saved else None
        self.scale = windows.scale_at(*spot) or self._look_scale() if spot else self._look_scale()
        size = tuple(round(v * self.scale) for v in self.kind.size)
        least = tuple(round(v * self.scale) for v in self.kind.least)
        width, height, at = placement.place(self._saved, self.scale, screens, size, least)
        if at is None:
            left, top, right, bottom = screens[0]
            x = left + round((right - left) * self.kind.spot[0] - width / 2)
            y = top + round((bottom - top) * self.kind.spot[1] - height / 2)
            at = placement.fit(width, height, x, y, screens)
        self._geometry(width, height, *at)

    def _look_scale(self) -> float:
        return windows.scale_of_main_screen() or self._look._theme.scale

    def _geometry(self, width: int, height: int, x: int, y: int) -> None:
        self.x, self.y = x, y
        self.window.geometry(f"{width}x{height}+{x}+{y}")            # "+-40" is how Tk writes a screen to the left
        if (width, height) != (self.overlay.width, self.overlay.height):
            self.overlay.resize(width, height)
            if self.editing:
                self._frame()
            elif self._example:
                self._label_example()

    def move_back(self, saved: Optional[dict]) -> None:
        """After a reset, or when the screens changed."""
        self._saved = saved
        self.place()

    # ------------------------------------------------------------------ visible or not

    def set_opacity(self, percent: int) -> None:
        self._opacity, shown = percent, self._visible
        self._visible = None
        self.show(bool(shown))

    def show(self, visible: bool) -> None:
        if visible != self._visible:
            self._visible = visible
            self.window.attributes("-alpha", (1.0 if self.editing else self._opacity / 100.0) if visible else 0.0)
            windows.set_click_through(self.window, not self.editing)  # Tk may have written the window's style anew

    def draw(self, view, example: bool = False) -> None:
        """`example`: the view is a made-up one, and the window says so."""
        if example != self._example:
            self._example = example
            self._label_example()
        try:
            visible = bool(self.overlay.draw(view))
        except Exception:  # noqa: BLE001 — one broken overlay does not take the others with it
            if self._visible is not False:
                logger.exception("Overlay %s could not be drawn", self.key)
            visible = False
        self.show(visible)

    def keep_in_front(self) -> None:
        if self._drag is None:
            windows.set_click_through(self.window, not self.editing)
            windows.keep_topmost(self.window)

    # ------------------------------------------------------------------ edit mode

    def set_editing(self, on: bool) -> None:
        self.editing, self._drag, self._example = on, None, False
        self._label_example()
        self.canvas.delete("frame")
        self.canvas.configure(cursor="fleur" if on else "")
        if on:
            self._frame()
        shown, self._visible = self._visible, None
        self.show(True if on else bool(shown))

    def _frame(self) -> None:
        self.canvas.delete("frame")
        p, width, height, grip = self._look.palette, self.overlay.width, self.overlay.height, round(GRIP * self.scale)
        small = self._look.font("body", 12 * self.scale)
        self.canvas.create_rectangle(0, 0, width - 1, height - 1, outline=p.text, width=max(round(2 * self.scale), 1), tags="frame")
        self.canvas.create_polygon(width, height - grip, width, height, width - grip, height, fill=p.text, tags="frame")
        for x, anchor, text, tags in ((4, "nw", t(self.kind.title), ("frame",)), (width - 4, "ne", t("Done"), ("frame", "done"))):
            item = self.canvas.create_text(x * 1.0, 4, text=text, anchor=anchor, fill=p.bg, font=small, tags=tags)
            box = self.canvas.bbox(item)
            self.canvas.tag_lower(self.canvas.create_rectangle(box[0] - 3, box[1] - 1, box[2] + 3, box[3] + 1, fill=p.text, width=0, tags=tags), item)
        self.canvas.tag_bind("done", "<ButtonRelease-1>", lambda _e: self._on_done())

    def _label_example(self) -> None:
        self.canvas.delete("example")
        if self._example:
            p, font = self._look.palette, self._look.font("body", 12 * self.scale)
            item = self.canvas.create_text(4, 4, text=t("Example"), anchor="nw", fill=p.bg, font=font, tags="example")
            box = self.canvas.bbox(item)
            self.canvas.tag_lower(self.canvas.create_rectangle(box[0] - 3, box[1] - 1, box[2] + 3, box[3] + 1, fill=p.text, width=0, tags="example"), item)

    def _press(self, event) -> None:
        if not self.editing:
            return
        grip = GRIP * self.scale * 1.5
        sizing = event.x > self.overlay.width - grip and event.y > self.overlay.height - grip
        self._drag = (sizing, event.x_root, event.y_root, self.x, self.y, self.overlay.width, self.overlay.height)

    def _motion(self, event) -> None:
        if self._drag is None:
            return
        sizing, x0, y0, x, y, width, height = self._drag
        dx, dy = event.x_root - x0, event.y_root - y0
        if sizing:
            least = [round(v * self.scale) for v in self.kind.least]
            self._geometry(max(width + dx, least[0]), max(height + dy, least[1]), x, y)
        else:
            self._geometry(width, height, x + dx, y + dy)

    def _release(self, _event) -> None:
        if self._drag is None:
            return
        self._drag = None
        self._saved = placement.to_saved(self.overlay.width, self.overlay.height, self.x, self.y, self.scale)
        self._on_placed(self.key, self._saved)
        self.place()                                                 # on a screen with another scaling it gets that one's size

    def destroy(self) -> None:
        self.window.destroy()
