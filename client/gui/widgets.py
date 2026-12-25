"""widgets.py — the building blocks of every Garage16 window. Use these instead of styling a window by hand.

    Card(parent, title)            bordered panel; put content into card.body (style names "…Card.…")
    Lamp / StatusLed               round LED, alone / with name, text and tooltip (never colour alone)
    IconLabel                      small icon + text ("✓ Valid", "Waiting to upload")
    button(parent, text, command)  kind="primary" (red, one per window), "normal", "small", "link"
    icon_button(parent, text, command, icon)   the same with a picture from raster.ICONS
    make_clickable(widgets, command, enabled)  a click on a card runs command
    Banner(parent)                 message across the window with an optional button; show() / hide()
    ElidedLabel                    one line that ends in "…" when the window is too narrow; elide(font, text, room) is the cut alone
    LogList                        read-only list of lines with the time, newest at the bottom
    SectorStrip                    the three sectors of a lap
    Dialog(parent, title)          modal window: dialog.body, dialog.add_button(), dialog.run()
    Tooltip(widget, text)          text or a function returning it; also shown on keyboard focus
    wrap_to_width(label)           lets a long text wrap at the label's current width

All of them follow a theme switch on their own. Texts come in translated (client/i18n.py t()). UI thread only.
"""

from __future__ import annotations

import time
import tkinter as tk
from collections import deque
from tkinter import ttk
from typing import Callable, Iterable, List, Optional, Sequence, Tuple, Union

from client.gui import placement, raster
from client.gui.theme import theme_of

PULSE_STEPS = 8
PULSE_MS = 120
HIDDEN_PULSE_MS = 600        # the window is minimised: hardly any work


def surface_of(widget) -> str:
    """The surface part of the style names for children of `widget`: "", "Card." or "Banner."."""
    style = str(widget.cget("style")) if isinstance(widget, ttk.Widget) else ""
    parts = style.split(".")
    return "Card." if "Card" in parts else "Banner." if "Banner" in parts else ""


def wrap_to_width(label: ttk.Label, minimum: int = 80) -> ttk.Label:
    """Place the label so that it is stretched (fill="x" / sticky="ew"): it asks for no width of its own,
    otherwise a long text would dictate how narrow the window may become."""
    label.configure(width=1)

    def fit(event) -> None:
        width = max(event.width, minimum)
        if int(str(label.cget("wraplength")) or 0) != width:
            label.configure(wraplength=width)

    label.bind("<Configure>", fit, add="+")
    return label


# ------------------------------------------------------------------ tooltip

class Tooltip:
    DELAY_MS = 450

    def __init__(self, widget, text: Union[str, Callable[[], str]] = "", at_pointer: bool = False):
        self.widget = widget
        self.text = text
        self.at_pointer = at_pointer          # a list: next to the mouse pointer instead of below the widget
        self._window: Optional[tk.Toplevel] = None
        self._timer = None
        if widget.winfo_class() in ("TLabel", "Label"):
            widget.configure(takefocus=0)         # the <Escape> binding below would make a plain text a stop of the Tab key
        widget.bind("<Enter>", lambda _e: self._schedule(), add="+")
        widget.bind("<FocusIn>", lambda _e: self._schedule(), add="+")
        for leave in ("<Leave>", "<FocusOut>", "<ButtonPress>", "<Escape>", "<Destroy>"):
            widget.bind(leave, lambda _e: self.hide(), add="+")

    def current_text(self) -> str:
        return self.text() if callable(self.text) else self.text

    def _schedule(self) -> None:
        self.hide()
        self._timer = self.widget.after(self.DELAY_MS, self.show)

    def show(self) -> None:
        self._timer = None
        text = self.current_text()
        if not text or self._window is not None or not self.widget.winfo_viewable():
            return
        theme = theme_of(self.widget)
        window = self._window = tk.Toplevel(self.widget)
        window.wm_overrideredirect(True)
        if self._in_front_of_others():
            window.attributes("-topmost", True)      # the compact view floats above the game: its tooltip must too
        outline = ttk.Frame(window, style="Outline.TFrame", padding=1)
        outline.pack()
        ttk.Label(outline, text=text, style="Tooltip.TLabel", wraplength=theme.px(320), justify="left").pack()
        window.update_idletasks()
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + theme.px(4)
        if self.at_pointer:
            x, y = self.widget.winfo_pointerx() + theme.px(12), self.widget.winfo_pointery() + theme.px(18)
        x = max(min(x, self.widget.winfo_vrootx() + self.widget.winfo_screenwidth() - window.winfo_reqwidth() - theme.px(8)), 0) \
            if x >= 0 else x                                  # a screen to the left has negative coordinates
        bottom = self.widget.winfo_vrooty() + self.widget.winfo_screenheight()
        if y + window.winfo_reqheight() > bottom - theme.px(8):          # no room below: above the widget (or the pointer)
            above = (self.widget.winfo_pointery() - theme.px(18) if self.at_pointer else self.widget.winfo_rooty()) \
                - window.winfo_reqheight() - theme.px(4)
            y = max(above, 0)
        window.wm_geometry(f"+{x}+{y}")

    def _in_front_of_others(self) -> bool:
        try:
            return bool(self.widget.winfo_toplevel().attributes("-topmost"))
        except tk.TclError:
            return False

    def hide(self) -> None:
        if self._timer is not None:
            try:
                self.widget.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None
        if self._window is not None:
            window, self._window = self._window, None
            try:
                window.destroy()
            except tk.TclError:
                pass


# ------------------------------------------------------------------ labels

class IconLabel(ttk.Label):
    """An icon from raster.ICONS (or none) in a palette colour, then a text."""

    def __init__(self, parent, role: str = "", size: int = 16, **options):
        self._surface = surface_of(parent)
        super().__init__(parent, compound="left", style=f"{role + '.' if role else ''}{self._surface}TLabel", **options)
        self._icon: Optional[str] = None
        self._token = "text"
        self._size = size
        self.bind("<<ThemeChanged>>", lambda _e: self._draw(), add="+")

    def set(self, text: str, icon: Optional[str] = None, color: str = "text", role: Optional[str] = None) -> None:
        self._icon, self._token = icon, color
        if role is not None:
            self.configure(style=f"{role + '.' if role else ''}{self._surface}TLabel")
        self.configure(text=text)
        self._draw()

    def _draw(self) -> None:
        theme = theme_of(self)
        self.configure(image=theme.icon(self._icon, getattr(theme.palette, self._token), self._size) if self._icon else "")


def elide(font, text: str, room: int) -> str:
    """The text, or its longest start that fits into `room` pixels together with "…"."""
    if font.measure(text) <= room:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if font.measure(text[:middle].rstrip() + "…") <= room else (low, middle - 1)
    return text[:low].rstrip() + "…"


class ElidedLabel(ttk.Label):
    """One line, cut with "…" to the width it gets. Give its grid column a weight and sticky="ew".
    The full text is its tooltip while it is cut (or `hint`, if one was given)."""

    def __init__(self, parent, role: str = "", text: str = "", **options):
        super().__init__(parent, style=f"{role + '.' if role else ''}{surface_of(parent)}TLabel", width=1, **options)
        self._full, self._hint = text, ""
        self.tooltip = Tooltip(self, lambda: self._hint or (self._full if str(self.cget("text")) != self._full else ""))
        self.bind("<Configure>", lambda _e: self._fit(), add="+")
        self._fit()

    def set(self, text: str, hint: str = "") -> None:
        self._full, self._hint = text, hint
        self._fit()

    @property
    def full_text(self) -> str:
        return self._full

    def _fit(self) -> None:
        theme = theme_of(self)
        font = theme.font(str(ttk.Style(self).lookup(str(self.cget("style")), "font")))
        room, shown = self.winfo_width() - 2, self._full
        if room > 1:
            shown = elide(font, shown, room)
        if str(self.cget("text")) != shown:
            self.configure(text=shown)


# ------------------------------------------------------------------ card, buttons

class Card(ttk.Frame):
    """A panel with a 1 px border. Content goes into .body; .corner is the free place right of the title."""

    def __init__(self, parent, title: str = "", padding: int = 16):
        super().__init__(parent, style="Outline.TFrame", padding=1)
        theme = theme_of(self)
        if theme.tight:                                 # a low screen: less air
            padding, top = 10, 8
        else:
            top = 12
        inner = ttk.Frame(self, style="Card.TFrame", padding=(theme.px(padding), theme.px(top), theme.px(padding), theme.px(padding)))
        inner.pack(fill="both", expand=True)
        self.corner = None
        if title:
            head = ttk.Frame(inner, style="Card.TFrame")
            head.pack(fill="x", pady=(0, theme.px(4)))
            self.title_label = ttk.Label(head, text=title, style="Heading.Card.TLabel")
            self.title_label.pack(side="left")
            self.corner = ttk.Frame(head, style="Card.TFrame")
            self.corner.pack(side="right")
        self.body = ttk.Frame(inner, style="Card.TFrame")
        self.body.pack(fill="both", expand=True)


_BUTTON_STYLES = {"primary": "Primary.TButton", "normal": "TButton", "small": "Small.TButton"}
_BUTTON_ICON = {"primary": "on_signal", "normal": "text", "small": "text", "link": "text"}


def button(parent, text: str, command: Callable[[], None], kind: str = "normal", **options) -> ttk.Button:
    style = f"Link.{surface_of(parent)}TButton" if kind == "link" else _BUTTON_STYLES[kind]
    widget = ttk.Button(parent, text=text, command=command, style=style, cursor="hand2" if kind == "link" else "", **options)
    widget.bind("<Return>", lambda _e: widget.invoke(), add="+")       # ttk only knows the space bar
    return widget


class IconButton(ttk.Button):
    """A button with a small picture left of its text (or alone). The picture has the colour of the text, follows a
    theme switch and turns grey while the button is disabled."""

    def __init__(self, parent, text: str, command: Callable[[], None], icon: str, kind: str = "normal", size: int = 16, **options):
        style = f"Link.{surface_of(parent)}TButton" if kind == "link" else _BUTTON_STYLES[kind]
        super().__init__(parent, text=text, command=command, style=style, compound="left" if text else "image",
                         cursor="hand2" if kind == "link" else "", **options)
        self._icon, self._kind, self._size = icon, kind, size
        self.bind("<Return>", lambda _e: self.invoke(), add="+")
        self.bind("<<ThemeChanged>>", lambda _e: self._draw(), add="+")
        self._draw()

    def set_icon(self, icon: str) -> None:
        self._icon = icon
        self._draw()

    def configure(self, cnf=None, **options):
        result = super().configure(cnf, **options)
        if "state" in options or (isinstance(cnf, dict) and "state" in cnf):
            self._draw()
        return result

    config = configure

    def state(self, statespec=None):
        result = super().state(statespec)
        if statespec is not None:
            self._draw()
        return result

    def _draw(self) -> None:
        theme = theme_of(self)
        token = "muted" if self.instate(["disabled"]) else _BUTTON_ICON[self._kind]
        super().configure(image=theme.icon(self._icon, getattr(theme.palette, token), self._size))


def icon_button(parent, text: str, command: Callable[[], None], icon: str, kind: str = "normal", **options) -> IconButton:
    return IconButton(parent, text, command, icon, kind, **options)


def make_clickable(widgets, command: Callable[[], None], enabled: Callable[[], bool]) -> None:
    """Lets a click on any of `widgets` (and their children) run `command` while `enabled()` says yes; the
    pointer is a hand then. The keyboard has its own way to the same thing (a real button), so this is for the mouse."""
    def click(_event) -> None:
        if enabled():
            command()

    def enter(event) -> None:
        event.widget.configure(cursor="hand2" if enabled() else "")

    def walk(widget):
        yield widget
        for child in widget.winfo_children():
            yield from walk(child)

    for top in widgets:
        for widget in walk(top):
            if isinstance(widget, ttk.Button):
                continue
            widget.bind("<Button-1>", click, add="+")
            widget.bind("<Enter>", enter, add="+")


# ------------------------------------------------------------------ LED

class Lamp(ttk.Label):
    """The LED. States: "on" green, "busy" yellow and pulsing, "error" red, "off" grey."""

    COLORS = {"on": "valid_fill", "busy": "gold_fill", "error": "signal", "off": "off"}

    def __init__(self, parent, size: int = 20):
        super().__init__(parent, style=f"{surface_of(parent)}TLabel")
        self.state_name = "off"
        self._size, self._step, self._timer = size, 0, None
        self.bind("<<ThemeChanged>>", lambda _e: self._draw(), add="+")
        self.bind("<Destroy>", lambda _e: self._stop(), add="+")
        self._draw()

    def set(self, state: str) -> None:
        if state not in self.COLORS:
            raise ValueError(f"unknown LED state {state!r}")
        if state == self.state_name:
            return
        self.state_name, self._step = state, 0
        self._stop()
        self._draw()
        if state == "busy" and theme_of(self).animations:
            self._timer = self.after(PULSE_MS, self._pulse)

    def _stop(self) -> None:
        if self._timer is not None:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None

    def _pulse(self) -> None:
        visible = self.winfo_viewable()
        if visible:
            self._step = (self._step + 1) % PULSE_STEPS
            self._draw()
        self._timer = self.after(PULSE_MS if visible else HIDDEN_PULSE_MS, self._pulse)

    def _draw(self) -> None:
        theme = theme_of(self)
        color = getattr(theme.palette, self.COLORS[self.state_name])
        glow = {"on": 1.0, "error": 1.0, "off": 0.0}.get(self.state_name)
        if glow is None:                       # 1 … 0 … 1 over one cycle
            glow = abs(2 * self._step / PULSE_STEPS - 1) * 1.6
        self.configure(image=theme.image(("led", color, round(glow, 2)), self._size, lambda: raster.led(color, min(glow, 1.9))))


class StatusLed(ttk.Frame):
    """LED + name + what it means, e.g.  ● Server / Connected. Its tooltip shows with the mouse."""

    def __init__(self, parent, name: str, min_text_width: int = 0):
        surface = surface_of(parent)
        super().__init__(parent, style=f"{surface}TFrame", takefocus=0)       # nothing to operate: not a stop of the Tab key
        theme = theme_of(self)
        self.lamp = Lamp(self)
        self.lamp.grid(row=0, column=0, rowspan=2, padx=(0, theme.px(8)))
        ttk.Label(self, text=name, style=f"Bold.{surface}TLabel").grid(row=0, column=1, sticky="w")
        self.text = ttk.Label(self, style=f"Small.{surface}TLabel")
        self.text.grid(row=1, column=1, sticky="w")
        self.columnconfigure(1, minsize=theme.px(min_text_width))
        self.tooltip = Tooltip(self)
        for part in (self.lamp, self.text):
            part.bind("<Enter>", lambda _e: self.tooltip._schedule(), add="+")

    def set(self, state: str, text: str, tooltip: str = "") -> None:
        self.lamp.set(state)
        self.text.configure(text=text)
        self.tooltip.text = tooltip


# ------------------------------------------------------------------ banner

class Banner(ttk.Frame):
    """A message across the window: coloured edge, icon, text, up to one action, optionally a close button.
    Not visible until show(). `place` puts it into the window: called with no arguments, e.g.
    Banner(parent, place=lambda b: b.grid(row=1, sticky="ew"))."""

    KINDS = {"info": ("Info", "alert", "muted"), "warning": ("Warning", "alert", "gold"),
             "error": ("Error", "alert", "signal_text"), "good": ("Good", "check", "valid"), "best": ("Best", "up", "best")}

    def __init__(self, parent, place: Callable[["Banner"], None]):
        super().__init__(parent, style="Outline.TFrame", padding=1)
        theme = theme_of(self)
        self._place = place
        self._on_action: Optional[Callable[[], None]] = None
        self.edge = ttk.Frame(self, width=theme.px(4))
        self.edge.grid(row=0, column=0, sticky="ns")
        inner = ttk.Frame(self, style="Banner.TFrame", padding=(theme.px(12), theme.px(8), theme.px(8), theme.px(8)))
        inner.grid(row=0, column=1, sticky="nsew")
        self.columnconfigure(1, weight=1)
        inner.columnconfigure(1, weight=1)
        self._inline = theme.tight                  # a low screen: the button stands beside the text, not below it
        self.icon = IconLabel(inner, size=18)
        self.icon.grid(row=0, column=0, sticky="n", padx=(0, theme.px(8)), pady=(theme.px(2), 0))
        self.label = wrap_to_width(ttk.Label(inner, style="Banner.TLabel", justify="left"))
        self.label.grid(row=0, column=1, sticky="ew")
        self._on_close: Optional[Callable[[], None]] = None
        self.close = button(inner, "×", self._closed, kind="link", width=2)
        self.action = button(inner, "", self._act, kind="small")
        self._on_more: Optional[Callable[[], None]] = None
        self.more = button(inner, "", self._more, kind="link")      # V1.1: a second link ("What's new")

    @property
    def visible(self) -> bool:
        return bool(self.winfo_manager())

    def show(self, text: str, kind: str = "warning", action: str = "", on_action: Optional[Callable[[], None]] = None,
             closable: bool = False, on_close: Optional[Callable[[], None]] = None, more: str = "",
             on_more: Optional[Callable[[], None]] = None) -> None:
        edge, icon, color = self.KINDS[kind]
        px = theme_of(self).px
        self.edge.configure(style=f"{edge}.Bar.TFrame")
        self.icon.set("", icon, color)
        self.label.configure(text=text)
        self._on_action = on_action
        if action and on_action is not None:
            self.action.configure(text=action)
            if self._inline:
                self.action.grid(row=0, column=2, sticky="n", padx=(px(12), 0))
            else:
                self.action.grid(row=1, column=1, sticky="w", pady=(px(8), px(4)))
        else:
            self.action.grid_remove()
        self._on_more = on_more
        if more and on_more is not None:
            self.more.configure(text=more)
            self.more.grid(row=1 if self._inline else 2, column=1, sticky="w")
        else:
            self.more.grid_remove()
        self._on_close = on_close
        if closable:
            self.close.grid(row=0, column=3, sticky="ne", padx=(px(8), 0))
        else:
            self.close.grid_remove()
        self._place(self)

    def hide(self) -> None:
        manager = self.winfo_manager()
        if manager:
            (self.grid_remove if manager == "grid" else self.pack_forget)()

    def _closed(self) -> None:
        self.hide()
        if self._on_close is not None:
            self._on_close()

    def _act(self) -> None:
        if self._on_action is not None:
            self._on_action()

    def _more(self) -> None:
        if self._on_more is not None:
            self._on_more()


# ------------------------------------------------------------------ list of lines

class LogList(ttk.Frame):
    MAX_LINES = 200

    def __init__(self, parent, height: int = 4):
        super().__init__(parent, style=f"{surface_of(parent)}TFrame")
        px = theme_of(self).px
        self.lines: "deque[Tuple[str, str]]" = deque(maxlen=self.MAX_LINES)
        self.text = tk.Text(self, height=height, width=20, wrap="word", state="disabled", relief="flat", borderwidth=0,
                            highlightthickness=0, font="G16Body", cursor="arrow", spacing3=px(4), takefocus=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=self._scrolled)
        self.text.pack(side="left", fill="both", expand=True)
        self.bind("<<ThemeChanged>>", lambda _e: self._colors(), add="+")
        self._colors()

    def _scrolled(self, first: str, last: str) -> None:
        needed = float(first) > 0 or float(last) < 1
        if needed and not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", before=self.text)
        elif not needed and self.bar.winfo_manager():
            self.bar.pack_forget()
        self.bar.set(first, last)

    def _colors(self) -> None:
        theme = theme_of(self)
        p = theme.palette
        self.text.configure(background=p.panel, foreground=p.text, selectbackground=p.signal, selectforeground=p.on_signal)
        stamp = theme.font("G16MonoSmall").measure("00:00") + theme.px(12)
        self.text.tag_configure("time", foreground=p.muted, font="G16MonoSmall")
        self.text.tag_configure("line", lmargin2=stamp, tabs=(stamp,))

    def add(self, line: str, stamp: Optional[str] = None) -> None:
        stamp = stamp if stamp is not None else time.strftime("%H:%M")
        full = len(self.lines) == self.MAX_LINES
        self.lines.append((stamp, line))
        at_end = self.text.yview()[1] >= 0.999
        self.text.configure(state="normal")
        if full:
            self.text.delete("1.0", "2.0")
        if self.text.index("end-1c") != "1.0":
            self.text.insert("end", "\n", "line")
        self.text.insert("end", stamp, ("time", "line"), "\t" + " ".join(line.split()), "line")
        self.text.configure(state="disabled")
        if at_end:
            self.text.see("end")

    def restore(self, lines: Iterable[Tuple[str, str]]) -> None:
        for stamp, line in lines:
            self.add(line, stamp)


# ------------------------------------------------------------------ sectors

def format_gap(seconds: Optional[float]) -> str:
    """+0.284 / −0.284 (a real minus sign), "" without a value."""
    if seconds is None:
        return ""
    return f"{'−' if round(seconds, 3) < 0 else '+'}{abs(seconds):.3f}"


class SectorStrip(ttk.Frame):
    """The lap as a bar of three parts, each as wide as its share of the lap, with time and gap below.
    Purple = faster than the driver's best so far (the website's colour for the fastest sector)."""

    MIN_WIDTH = 112

    def __init__(self, parent):
        surface = surface_of(parent)
        super().__init__(parent, style=f"{surface}TFrame")
        px = theme_of(self).px
        self.cells: List[Tuple[ttk.Frame, ttk.Label, ttk.Label]] = []
        for i in range(3):
            bar = ttk.Frame(self, style="Plain.Bar.TFrame", height=px(6))
            bar.grid(row=0, column=i, sticky="ew", padx=(0, 0 if i == 2 else px(4)), pady=(0, px(4)))
            line = ttk.Frame(self, style=f"{surface}TFrame")
            line.grid(row=1, column=i, sticky="w")
            ttk.Label(line, text=f"S{i + 1}", style=f"Small.{surface}TLabel").pack(side="left", padx=(0, px(8)))
            value = ttk.Label(line, style=f"Mono.{surface}TLabel")
            value.pack(side="left")
            gap = ttk.Label(self, style=f"MonoSmall.{surface}TLabel")
            gap.grid(row=2, column=i, sticky="w")
            self.cells.append((bar, value, gap))
        self.set((None, None, None))

    def set(self, sectors: Sequence[Optional[float]], gaps: Sequence[Optional[float]] = (None, None, None), counts: bool = True) -> None:
        """`counts` False: the lap is invalid — its sectors are shown, but none is a best."""
        px = theme_of(self).px
        known = [s for s in sectors if s]
        for i, (bar, value, gap) in enumerate(self.cells):
            sector = sectors[i] if i < len(sectors) else None
            difference = gaps[i] if i < len(gaps) else None
            best = counts and difference is not None and round(difference, 3) < 0
            bar.configure(style="Best.Bar.TFrame" if best else "Plain.Bar.TFrame")
            value.configure(text=f"{sector:.3f}" if sector else "—")
            gap.configure(text=format_gap(difference))
            for label in (value, gap):
                label.state(["selected" if best else "!selected", "!invalid" if counts else "invalid"])
            share = sector / sum(known) if sector and len(known) == 3 else 1 / 3
            self.columnconfigure(i, weight=max(round(share * 1000), 1), minsize=px(self.MIN_WIDTH))


# ------------------------------------------------------------------ dialog

class Dialog:
    """A window of its own: modal on `parent`, or the first window of the program (parent=None, before the
    main window exists — then it has its own Tk root).

        dialog = Dialog(app.root, t("Settings"))
        ttk.Label(dialog.body, text=…).pack(anchor="w")
        dialog.add_button(t("Save"), save, primary=True)
        dialog.run()                    # returns when the window is closed

    The window never grows beyond the work area of its screen: what does not fit scrolls (scroll bar, mouse wheel, and
    the Tab key brings a field into view), while the buttons at the bottom stay where they are. It opens completely
    on a screen, also at 1366 × 768 or with a large Windows scaling."""

    MARGIN = 64              # design pixels the window may not use of the work area: title bar, frame, a little air
    MIN_VIEW = 160

    def __init__(self, parent, title: str, resizable: bool = False):
        from client.gui.theme import install

        self.parent = parent
        self.window = tk.Tk() if parent is None else tk.Toplevel(parent)
        if parent is None:
            from client.icon import apply_to_tk

            apply_to_tk(self.window)
        self.theme = install(self.window) if parent is None else theme_of(parent)
        if parent is not None:
            self.theme.dress_window(self.window)
        self.window.title(title)
        self.window.resizable(resizable, resizable)
        px = self.theme.px
        self.outer = ttk.Frame(self.window, padding=px(24))
        self.outer.pack(fill="both", expand=True)
        self.stage = ttk.Frame(self.outer)
        self.stage.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.stage, highlightthickness=0, borderwidth=0, width=1, height=1, takefocus=0,
                                yscrollincrement=px(24), background=self.theme.palette.bg)
        self.bar = ttk.Scrollbar(self.stage, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas)
        self._item = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.footer = ttk.Frame(self.outer)
        self._has_footer = False
        self._settle_timer = None
        self.body.bind("<Configure>", lambda _e: self._content_changed(), add="+")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._item, width=e.width), add="+")
        self.canvas.bind("<<ThemeChanged>>", lambda _e: self.canvas.configure(background=theme_of(self.canvas).palette.bg), add="+")
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _e: self.close())
        self.window.bind("<FocusIn>", self._bring_into_view, add="+")
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.window.bind(sequence, self.wheel, add="+")
        self.window._g16_scroll = self.wheel                # the drop-down lists hand the wheel to the window (theme.py)

    def add_button(self, text: str, command: Callable[[], None], primary: bool = False, **options) -> ttk.Button:
        """Buttons sit at the bottom right, the first one added furthest right (= the main one)."""
        px = self.theme.px
        if not self._has_footer:
            self._has_footer = True
            self.footer.pack(side="bottom", fill="x", pady=(px(16), 0), before=self.stage)
        widget = button(self.footer, text, command, kind="primary" if primary else "normal", **options)
        widget.pack(side="right", padx=(px(8), 0))
        return widget

    def close(self) -> None:
        self.window.destroy()

    # ------------------------------------------------------------------ size, scrolling, place

    def _screen(self) -> placement.Rect:
        screens = placement.screens_of(self.window)
        if self.parent is None:
            return screens[0]
        top = self.parent.winfo_toplevel()
        return placement.screen_for((top.winfo_rootx(), top.winfo_rooty(), top.winfo_rootx() + top.winfo_width(),
                                     top.winfo_rooty() + top.winfo_height()), screens)

    def _room(self) -> int:
        """The height the scrolling part may have: the work area minus the window's own frame, margins and button row."""
        screen = self._screen()
        chrome = self.outer.winfo_reqheight() - self.canvas.winfo_reqheight()
        return max(screen[3] - screen[1] - self.theme.px(self.MARGIN) - chrome, self.theme.px(self.MIN_VIEW))

    def _content_changed(self) -> None:
        """The content got another size: the scrolling part follows (as high as it needs, but not higher than the screen allows)."""
        if not self.window.winfo_exists():
            return
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        view = min(height, self._room())
        if int(self.canvas.cget("width")) != width or int(self.canvas.cget("height")) != view:
            self.canvas.configure(width=width, height=view)
        self.canvas.configure(scrollregion=(0, 0, width, height))
        scrolls = height > view
        if scrolls and not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", padx=(self.theme.px(8), 0))
        elif not scrolls and self.bar.winfo_manager():
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)
        if self._settle_timer is None:
            self._settle_timer = self.window.after_idle(self._settle)

    def _settle(self) -> None:
        """After a change of size: the window must still lie on its screen (it may have grown at the bottom)."""
        self._settle_timer = None
        if self.window.winfo_exists() and self.window.winfo_viewable():
            self._place_on_screen()

    def _place_on_screen(self, x=None, y=None) -> None:
        window, px = self.window, self.theme.px
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight() + px(36)      # + the title bar, which Tk does not count
        x = window.winfo_x() if x is None else x
        y = window.winfo_y() if y is None else y
        x, y = placement.fit(width, height, x, y, placement.screens_of(window))
        if (x, y) != (window.winfo_x(), window.winfo_y()):
            window.geometry(f"+{x}+{y}")                # "+-40" is how Tk writes a screen to the left

    def wheel(self, event) -> None:
        if not self.bar.winfo_manager():
            return
        step = -1 if getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0 else 1
        self.canvas.yview_scroll(step * 2, "units")

    def _bring_into_view(self, event) -> None:
        """A field got the focus with the Tab key while the content scrolls: show it."""
        widget = event.widget
        if not self.bar.winfo_manager() or not str(widget).startswith(str(self.body)):
            return
        try:
            if not self.window.winfo_viewable() or self.canvas.winfo_height() < self.theme.px(self.MIN_VIEW) / 2:
                return                                      # not on screen yet: nothing to compare with
            top = widget.winfo_rooty() - self.body.winfo_rooty()
            bottom, shown = top + widget.winfo_height(), self.canvas.winfo_height()
            total, first = max(self.body.winfo_reqheight(), 1), self.canvas.canvasy(0)
        except tk.TclError:
            return
        if top < first:
            self.canvas.yview_moveto(max(top - self.theme.px(8), 0) / total)
        elif bottom > first + shown:
            self.canvas.yview_moveto((bottom - shown + self.theme.px(8)) / total)

    def present(self) -> None:
        """Works out size and place (in the middle above the parent, completely on a screen)."""
        window = self.window
        window.update_idletasks()
        self._content_changed()
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight() + self.theme.px(36)
        screens = placement.screens_of(window)
        if self.parent is None:
            x, y = placement.centered(width, height, screens)
        else:
            top = self.parent.winfo_toplevel()
            x, y = top.winfo_rootx() + (top.winfo_width() - width) // 2, top.winfo_rooty() + self.theme.px(48)
        x, y = placement.fit(width, height, x, y, screens)
        window.geometry(f"+{x}+{y}")

    def run(self) -> None:
        self.present()
        if self.parent is None:
            self.window.mainloop()
            return
        self.window.transient(self.parent)
        self.window.grab_set()
        self.parent.wait_window(self.window)
