"""compact.py — the compact view: a small window that stays in front of everything (the second screen, next to the
game) with the two LEDs and the last lap time, nothing else.

  * It replaces the main window while it is open (the main window is hidden, not closed — the recording goes on).
  * Move it by its title bar; where it ends up is remembered (setting "compact_window") and never restored outside
    the screens that exist (client/gui/placement.py).
  * The way back is always there: the button with the window symbol, a double click on the time, Esc, or the close
    button of the title bar — all of them bring the main window back. Closing the program is the main window's job.

Created and driven by client/gui/app.py (UI thread only).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Optional

from client.gui import placement, windows
from client.gui.status import LMU_STATES, SERVER_STATES, format_time, invalid_reason
from client.gui.theme import theme_of
from client.gui.widgets import IconButton, IconLabel, Lamp, Tooltip
from client.i18n import t

if TYPE_CHECKING:  # pragma: no cover
    from client.gui.app import GarageApp

SETTING_KEY = "compact_window"


class CompactWindow:
    def __init__(self, app: "GarageApp"):
        self.app = app
        self.window: Optional[tk.Toplevel] = None
        self._save_timer = None
        self._dpi_timer = None

    @property
    def visible(self) -> bool:
        return self.window is not None and bool(self.window.winfo_exists()) and self.window.state() != "withdrawn"

    @property
    def minimized(self) -> bool:
        return self.visible and self.window.state() == "iconic"

    # ------------------------------------------------------------------ opening and closing

    def show(self) -> None:
        if self.window is None or not self.window.winfo_exists():
            self._build()
        self.window.deiconify()
        self.window.lift()
        self.window.attributes("-topmost", True)
        self.refresh()
        self._place()

    def hide(self) -> None:
        if self.window is not None and self.window.winfo_exists():
            self._save_now()
            self.window.withdraw()

    def destroy(self) -> None:
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None

    def rebuild(self) -> None:
        """The language or the scaling changed: the texts and sizes are made again."""
        if self.window is None or not self.window.winfo_exists():
            return
        was_visible = self.visible
        x, y = self.window.winfo_x(), self.window.winfo_y()
        self.window.destroy()
        self.window = None
        if was_visible:
            self.show()
            self.window.geometry(f"+{x}+{y}")

    # ------------------------------------------------------------------ building

    def _build(self) -> None:
        app = self.app
        theme = theme_of(app.root)
        px = theme.px
        window = self.window = tk.Toplevel(app.root)
        theme.dress_window(window)
        window.title("Garage16")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.leave)
        window.bind("<Escape>", lambda _e: self.leave())
        from client.icon import apply_to_tk

        apply_to_tk(window)
        window.bind("<Configure>", lambda e: self._moved() if e.widget is window else None, add="+")
        window.bind("<Unmap>", lambda e: app._minimized_soon() if e.widget is window else None, add="+")

        bar = ttk.Frame(window, padding=(px(12), px(8)))
        bar.pack(fill="both", expand=True)
        self.lmu_lamp = self._lamp(bar, "LMU", 0)
        self.server_lamp = self._lamp(bar, "Server", 2)
        # A lap that does not count shows a red ✗ before its time: grey digits alone would be a difference in colour only
        self.verdict = IconLabel(bar, size=18)
        self.verdict.grid(row=0, column=4, padx=(px(8), 0))
        bar.columnconfigure(4, minsize=px(26))
        Tooltip(self.verdict, self._time_hint)
        self.time_label = ttk.Label(bar, style="Number.TLabel", text="–:––.–––")
        self.time_label.grid(row=0, column=5, padx=(px(4), px(12)))
        self.time_tip = Tooltip(self.time_label, self._time_hint)
        self.time_label.bind("<Double-Button-1>", lambda _e: self.leave())
        self.back = IconButton(bar, "", self.leave, "window", kind="link")
        self.back.grid(row=0, column=6)
        Tooltip(self.back, lambda: t("Back to the full window"))
        for column in (1, 3):
            bar.columnconfigure(column, minsize=px(4))

    def _lamp(self, parent, name: str, column: int):
        px = theme_of(parent).px
        frame = ttk.Frame(parent, takefocus=0)            # nothing to operate: not a stop of the Tab key
        frame.grid(row=0, column=column, padx=(0 if column == 0 else px(8), 0))
        lamp = Lamp(frame, size=18)
        lamp.pack(side="left")
        ttk.Label(frame, text=name, style="Small.TLabel").pack(side="left", padx=(px(6), 0))
        tooltip = Tooltip(frame)
        for part in frame.winfo_children():
            part.bind("<Enter>", lambda _e, tip=tooltip: tip._schedule(), add="+")
        frame.lamp, frame.tooltip = lamp, tooltip
        return frame

    # ------------------------------------------------------------------ content

    def refresh(self) -> None:
        """Draws what the main window knows. Cheap; called whenever that changes."""
        if self.window is None or not self.window.winfo_exists():
            return
        state = self.app._state
        lamp, text, tooltip = LMU_STATES[state.live.lmu]
        self.lmu_lamp.lamp.set(lamp)
        self.lmu_lamp.tooltip.text = f"LMU · {t(text)}\n{t(tooltip)}"
        lamp, text, _ = SERVER_STATES[state.server.state]
        self.server_lamp.lamp.set(lamp)
        self.server_lamp.tooltip.text = f"Server · {t(text)}\n{state.server.tooltip()}"
        lap = state.lap
        if lap is None:
            self.time_label.configure(text="–:––.–––")
            self.time_label.state(["!selected", "invalid"])
            self.verdict.set("")
        else:
            self.verdict.set("", None if lap.is_valid else "cross", "signal_text")
            self.time_label.configure(text=format_time(lap.lap_time))
            self.time_label.state(["selected" if lap.is_new_best else "!selected", "!invalid" if lap.is_valid else "invalid"])

    def _time_hint(self) -> str:
        lap = self.app._state.lap
        if lap is None:
            return t("Your first finished lap appears here.")
        parts = [t("Lap {0}", lap.lap_number)] if lap.lap_number is not None else []
        if not lap.is_valid:
            reason = invalid_reason(lap.reasons)
            parts.append(t("Invalid") + (f" – {reason}" if reason else ""))
        if lap.measured:
            parts.append(t("measured, not from LMU"))
        return " · ".join(parts)

    # ------------------------------------------------------------------ the way back, the place

    def leave(self) -> None:
        self.app.leave_compact()

    def _place(self) -> None:
        window, theme = self.window, theme_of(self.app.root)
        window.update_idletasks()
        from client.config import read_setting

        screens = placement.screens_of(self.app.root)
        saved = placement.parse(read_setting(SETTING_KEY))
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        _, _, spot = placement.place({"x": saved["x"], "y": saved["y"]} if saved and "x" in saved else None, theme.scale, screens,
                                     (width, height), (width, height))
        if spot is None:                       # first time, or the place is gone: the top right of the main screen
            left, top, right, _ = screens[0]
            spot = (right - width - theme.px(24), top + theme.px(24))
        window.geometry(f"+{spot[0]}+{spot[1]}")

    def _moved(self) -> None:
        self._save_soon()
        if self._dpi_timer is None and windows.is_windows():       # it may be on a screen with another scaling now
            self._dpi_timer = self.app.root.after(250, self._check_scaling)

    def _check_scaling(self) -> None:
        """V1.0.7: until 1.0.6 the compact view kept the scaling of the main screen — too small or too large on the other one."""
        self._dpi_timer = None
        if not self.visible:
            return
        if windows.mouse_button_is_down():          # not while it is dragged across the edge of two screens
            self._dpi_timer = self.app.root.after(250, self._check_scaling)
            return
        dpi = windows.dpi_of(self.window)
        if dpi is None:
            return
        x, y, width = self.window.winfo_x(), self.window.winfo_y(), self.window.winfo_width()
        if self.app.rescale_for_compact(dpi / windows.BASE_DPI):      # builds this window again, too
            self.window.update_idletasks()
            self.window.geometry(f"+{x + (width - self.window.winfo_reqwidth()) // 2}+{y}")     # around its middle: it stays on this screen

    def _save_soon(self) -> None:
        if self._save_timer is None and self.window is not None:
            self._save_timer = self.window.after(600, self._save_now)

    def _save_now(self) -> None:
        self._save_timer = None
        window = self.window
        if window is None or not window.winfo_exists() or window.state() != "normal":
            return
        from client.config import write_setting

        write_setting(SETTING_KEY, {"x": int(window.winfo_x()), "y": int(window.winfo_y())})
