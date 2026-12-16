"""theme.py — how every window of the client looks: colours, fonts, spacing and ONE ttk stylesheet.

    root = tk.Tk()
    theme = install(root)            # once per root window, before any widget
    ttk.Label(card, style="Muted.Card.TLabel")
    theme.use("light")               # at any time; every open window follows

  * Palettes. DARK is the website (web/css/styles.css :root). LIGHT is made for the client; every text
    colour reaches WCAG AA (4.5:1) on every surface it is used on — tests/client/test_v106_theme.py.
  * Modes: "auto" (as Windows), "dark", "light"; setting "theme" in client_config.json.
  * Style names are <role>.<surface>.<ttk class>: "Muted.Card.TLabel" = muted text on a card. See
    _stylesheet() for the list. Never set colours or fonts on a widget directly.
  * Sizes are design pixels at 100 %: theme.px(8) is 8 at 100 % and 12 at 150 %. Spacing is a multiple
    of 8 (4 for things that belong together).
  * ttk follows a switch by itself. Anything that draws its own picture binds <<ThemeChanged>> (Tk sends
    it to every widget) and asks theme.image() again — see client/gui/widgets.py.

UI thread only, like everything in tkinter.
"""

from __future__ import annotations

import logging
import tkinter as tk
from dataclasses import dataclass, fields
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk
from typing import Callable, Dict, Optional, Tuple

from client.env import env
from client.gui import raster, windows
from client.icon import asset

logger = logging.getLogger("garage16.theme")

SETTING_KEY = "theme"
AUTO, DARK_MODE, LIGHT_MODE = "auto", "dark", "light"
MODES = (AUTO, DARK_MODE, LIGHT_MODE)

FONT_FILES = ("Garage16Display-Regular.ttf", "Garage16Display-Bold.ttf", "Garage16Mono-Regular.ttf", "Garage16Mono-Bold.ttf")
# First installed family wins. The Garage16 families are Oswald and IBM Plex Mono (client/assets/fonts);
# the names after Segoe UI / Consolas only matter on a developer's Linux machine.
DISPLAY_FAMILIES = ("Garage16 Display", "Segoe UI", "DejaVu Sans")
BODY_FAMILIES = ("Segoe UI", "Inter", "DejaVu Sans")
MONO_FAMILIES = ("Garage16 Mono", "Consolas", "DejaVu Sans Mono")
TIGHT_TIME_SIZE = 34              # design pixels of the big lap time when the screen is low (normally 46)
CHECK_SIZE, CHECK_SPACE = 18, 8   # the box of a check box and the gap to its text, design pixels
ARROW_WIDTH, ARROW_HEIGHT = 30, 18


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str            # the window
    panel: str         # cards, header
    raised: str        # hover, disabled button, banner
    field: str         # input fields, check boxes
    hairline: str      # card borders, separators (decoration only)
    outline: str       # borders that show where a control is (3:1)
    text: str
    muted: str
    signal: str        # the Garage16 red as a surface: main button, LED "offline"
    signal_hover: str
    on_signal: str     # text on `signal`
    signal_text: str   # red as text
    valid: str         # green as text
    valid_fill: str    # green as a lamp or bar
    gold: str          # yellow as text
    gold_fill: str     # yellow as a lamp or bar
    best: str          # fastest sector, purple as on the website
    off: str           # LED "off", bars without a meaning


DARK = Palette(
    name="dark", bg="#14171A", panel="#1B1F23", raised="#20252A", field="#20252A", hairline="#2C3136", outline="#6B737B",
    text="#ECEDEE", muted="#8B9199", signal="#E0472B", signal_hover="#F0553A", on_signal="#0D0F11",
    signal_text="#EE6A50", valid="#4CA771", valid_fill="#4CA771", gold="#D8A83E", gold_fill="#D8A83E", best="#B77DF0", off="#6B737B",
)
LIGHT = Palette(
    name="light", bg="#F1F3F4", panel="#FFFFFF", raised="#E6E9EB", field="#FFFFFF", hairline="#CDD2D6", outline="#78808A",
    text="#14171A", muted="#59616A", signal="#C2341B", signal_hover="#A62A14", on_signal="#FFFFFF",
    signal_text="#C2341B", valid="#22734A", valid_fill="#2C9159", gold="#8A5F00", gold_fill="#AD7600", best="#7A3DC2", off="#78808A",
)
PALETTES = {DARK_MODE: DARK, LIGHT_MODE: LIGHT}

# (font name, families, size in design pixels, weight; G16Link is underlined)
FONTS: Tuple[Tuple[str, Tuple[str, ...], int, str], ...] = (
    ("G16Body", BODY_FAMILIES, 14, "normal"),
    ("G16BodyBold", BODY_FAMILIES, 14, "bold"),
    ("G16Small", BODY_FAMILIES, 12, "normal"),
    ("G16Link", BODY_FAMILIES, 13, "normal"),
    ("G16ButtonSmall", BODY_FAMILIES, 13, "normal"),
    ("G16Title", DISPLAY_FAMILIES, 22, "bold"),
    ("G16Heading", DISPLAY_FAMILIES, 15, "normal"),
    ("G16Value", DISPLAY_FAMILIES, 20, "normal"),
    ("G16Button", DISPLAY_FAMILIES, 15, "bold"),
    ("G16Time", MONO_FAMILIES, 46, "bold"),
    ("G16Number", MONO_FAMILIES, 18, "bold"),
    ("G16Mono", MONO_FAMILIES, 14, "normal"),
    ("G16MonoSmall", MONO_FAMILIES, 12, "normal"),
)


def mode_setting() -> str:
    """What the driver chose: "auto", "dark" or "light"."""
    from client.config import read_setting

    chosen = read_setting(SETTING_KEY, AUTO)
    return chosen if chosen in MODES else AUTO


def save_mode(mode: str) -> None:
    from client.config import write_setting

    if mode not in MODES:
        raise ValueError(f"unknown theme {mode!r}")
    write_setting(SETTING_KEY, mode)


def resolve(mode: str) -> Palette:
    """The palette for a mode. "auto" follows Windows; where Windows does not say, the window is dark."""
    if mode in PALETTES:
        return PALETTES[mode]
    return LIGHT if windows.prefers_light() else DARK


def prepare_process() -> None:
    """Before the first Tk window of the process (client/main.py): sharp drawing and the app's fonts."""
    windows.enable_dpi_awareness()
    windows.load_private_fonts(path for path in (asset(f"fonts/{name}") for name in FONT_FILES) if path is not None)


class Theme:
    """The look of one Tk root and all its windows. Get it with theme_of(widget)."""

    def __init__(self, root: tk.Tk, mode: Optional[str] = None, scale: Optional[float] = None):
        self.root = root
        self.mode = mode if mode in MODES else mode_setting()
        self.palette = resolve(self.mode)
        self.scale = scale or self._screen_scale()
        self._images: Dict[tuple, tk.PhotoImage] = {}
        self._parts: Dict[tuple, tk.PhotoImage] = {}          # pictures that ttk elements refer to by name: redrawn, never replaced
        self.tight = False                                    # a screen without much height: the big time is smaller (client/gui/app.py)
        self._logo_shapes: Optional[list] = None
        self._available = {name.lower(): name for name in tkfont.families(root)}
        self._fonts: Dict[str, tkfont.Font] = {}
        self._style = ttk.Style(root)
        self.animations = windows.animations_enabled()
        self._set_fonts()
        for palette in PALETTES.values():
            self._create(palette)
        self._show()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_class("TCombobox", sequence, _wheel_leaves_choice_alone)

    # ------------------------------------------------------------------ sizes and fonts

    def _screen_scale(self) -> float:
        try:
            forced = float(env("UI_SCALE") or 0)       # developers and screenshots
        except ValueError:
            forced = 0.0
        if 0.5 <= forced <= 4:
            return forced
        return (windows.dpi_of(self.root) or windows.BASE_DPI) / windows.BASE_DPI

    def px(self, design_pixels: float) -> int:
        """A design size in real pixels. Never 0 for something that should be visible."""
        value = round(design_pixels * self.scale)
        return max(value, 1) if design_pixels > 0 else value

    def family(self, families: Tuple[str, ...]) -> str:
        for name in families:
            if name.lower() in self._available:
                return self._available[name.lower()]
        return tkfont.nametofont("TkDefaultFont", root=self.root).actual("family")

    def _set_fonts(self) -> None:
        self.root.tk.call("tk", "scaling", self.scale * windows.BASE_DPI / 72)
        for name, families, size, weight in FONTS:
            if name == "G16Time" and self.tight:
                size = TIGHT_TIME_SIZE
            look = {"family": self.family(families), "size": -self.px(size), "weight": weight, "underline": name == "G16Link"}   # negative = pixels
            if name in self._fonts:
                self._fonts[name].configure(**look)
            else:
                exists = name in tkfont.names(self.root)
                self._fonts[name] = tkfont.Font(root=self.root, name=name, exists=exists)
                self._fonts[name].configure(**look)
        for standard in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont"):
            tkfont.nametofont(standard, root=self.root).configure(family=self.family(BODY_FAMILIES), size=-self.px(14))

    def font(self, name: str) -> tkfont.Font:
        return self._fonts[name]

    def set_tight(self, tight: bool) -> None:
        """Tight = a low screen: the lap time of the main window is set smaller. The caller builds its widgets again."""
        if tight != self.tight:
            self.tight = tight
            self._set_fonts()

    def rescale(self, scale: float) -> bool:
        """After the window moved to a screen with another scaling. True when something changed; the
        caller then rebuilds its widgets, because paddings were computed with the old scale."""
        if abs(scale - self.scale) < 0.01:
            return False
        self.scale = scale
        self._images.clear()
        self._set_fonts()
        for palette in PALETTES.values():
            self._stylesheet_for(palette)
            self._draw_parts(palette)
        return True

    # ------------------------------------------------------------------ switching

    def use(self, mode: str, save: bool = False) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown theme {mode!r}")
        self.mode = mode
        if save:
            save_mode(mode)
        self.refresh()

    def refresh(self) -> bool:
        """Follows Windows in "auto" (client/gui/app.py calls this every few seconds)."""
        palette = resolve(self.mode)
        if palette is self.palette:
            return False
        self.palette = palette
        self._show()
        return True

    def _show(self) -> None:
        self._style.theme_use(f"garage16-{self.palette.name}")      # sends <<ThemeChanged>> to all widgets
        p = self.palette
        for pattern, value in (("*Listbox.background", p.panel), ("*Listbox.foreground", p.text), ("*Text.background", p.panel),
                               ("*TCombobox*Listbox.background", p.field), ("*TCombobox*Listbox.foreground", p.text),
                               ("*TCombobox*Listbox.selectBackground", p.signal), ("*TCombobox*Listbox.selectForeground", p.on_signal)):
            self.root.option_add(pattern, value)
        for window in [self.root, *self._toplevels(self.root)]:
            self.dress_window(window)

    def _toplevels(self, widget):
        for child in widget.winfo_children():
            if isinstance(child, tk.Toplevel):
                yield child
            yield from self._toplevels(child)

    def dress_window(self, window) -> None:
        """Background and title bar of a Tk or Toplevel. install() and Dialog call this."""
        p = self.palette
        window.configure(background=p.bg)
        if not getattr(window, "_garage16_dressed", False):
            window._garage16_dressed = True
            # The frame with the title bar exists only once the window is shown
            window.bind("<Map>", lambda event: self._dress_title_bar(window) if event.widget is window else None, add="+")
        if window.winfo_ismapped():
            self._dress_title_bar(window)

    def _dress_title_bar(self, window) -> None:
        p = self.palette
        windows.style_title_bar(window, p.name == DARK_MODE, p.panel, p.text)

    # ------------------------------------------------------------------ pictures

    def image(self, key: tuple, size: int, draw: Callable[[], list], grid: float = 16, extra: float = 0) -> tk.PhotoImage:
        """A cached picture `size` design pixels high (and wide, plus `extra` transparent design pixels on the
        right). `key` must contain everything `draw` depends on."""
        pixels, room = self.px(size), self.px(extra)
        full_key = (*key, pixels, room)
        if full_key not in self._images:
            self._images[full_key] = tk.PhotoImage(master=self.root, data=raster.png(pixels, grid, draw(), width=pixels + room), format="png")
        return self._images[full_key]

    def icon(self, name: str, color: str, size: int = 16) -> tk.PhotoImage:
        return self.image(("icon", name, color), size, lambda: raster.ICONS[name](color))

    def spaced_icon(self, name: str, color: str, size: int = 14, space: float = 8) -> tk.PhotoImage:
        """An icon with `space` design pixels of room on its right: the gap to the text beside it (a list row)."""
        return self.image(("icon", name, color), size, lambda: raster.ICONS[name](color), extra=space)

    def logo(self, size: int) -> Optional[tk.PhotoImage]:
        if self._logo_shapes is None:
            path = asset("garage16.svg")
            try:
                self._logo_shapes = raster.shapes_from_svg(Path(path).read_text(encoding="utf-8")) if path else []
            except OSError:
                self._logo_shapes = []
        if not self._logo_shapes:
            return None
        return self.image(("logo",), size, lambda: self._logo_shapes, grid=64)

    # ------------------------------------------------------------------ the stylesheet

    def _create(self, palette: Palette) -> None:
        name = f"garage16-{palette.name}"
        if name not in self._style.theme_names():
            self._style.theme_create(name, parent="clam")
        self._style.theme_use(name)                       # elements are made in the theme that is in use
        self._make_parts(palette)
        self._stylesheet_for(palette)

    def _make_parts(self, p: Palette) -> None:
        """The check box and the drop-down arrow are pictures (the clam originals show a × and a tiny triangle)."""
        states = ("off", "off_focus", "off_disabled", "on", "on_focus", "on_disabled", "arrow", "arrow_disabled")
        for state in states:
            self._parts[(p.name, state)] = tk.PhotoImage(master=self.root)
        self._draw_parts(p)
        part = lambda state: str(self._parts[(p.name, state)])          # noqa: E731
        self._style.element_create("G16Check.indicator", "image", part("off"),
                                   ("disabled", "selected", part("on_disabled")), ("disabled", part("off_disabled")),
                                   ("selected", "focus", part("on_focus")), ("selected", part("on")), ("focus", part("off_focus")),
                                   sticky="")
        self._style.element_create("G16Combo.arrow", "image", part("arrow"), ("disabled", part("arrow_disabled")), sticky="")

    def _draw_parts(self, p: Palette) -> None:
        """(Re)draws those pictures at the current scale into the same image objects; the stylesheet keeps their names."""
        def draw(state: str, shapes, width: float, extra: float, size: float) -> None:
            pixels = self.px(size)
            self._parts[(p.name, state)].configure(data=raster.png(pixels, 16, shapes, width=self.px(width) + self.px(extra)), format="png")

        for focus, suffix in ((False, ""), (True, "_focus")):
            draw("off" + suffix, raster.check_box(False, p.field, p.outline, p.on_signal, ring=p.text if focus else ""), CHECK_SIZE, CHECK_SPACE, CHECK_SIZE)
            draw("on" + suffix, raster.check_box(True, p.signal, p.signal, p.on_signal, ring=p.text if focus else ""), CHECK_SIZE, CHECK_SPACE, CHECK_SIZE)
        draw("off_disabled", raster.check_box(False, p.bg, p.outline, p.muted), CHECK_SIZE, CHECK_SPACE, CHECK_SIZE)
        draw("on_disabled", raster.check_box(True, p.raised, p.outline, p.muted), CHECK_SIZE, CHECK_SPACE, CHECK_SIZE)
        pixels, width = self.px(ARROW_HEIGHT), self.px(ARROW_WIDTH)
        shift = (width - pixels) / 2 * 16 / pixels                      # in grid units: the arrow in the middle of the wider picture
        for state, color in (("arrow", p.text), ("arrow_disabled", p.muted)):
            shapes = [raster.Shape(tuple(tuple((x + shift, y) for x, y in polygon) for polygon in shape.polygons), shape.color)
                      for shape in raster.chevron(color)]
            self._parts[(p.name, state)].configure(data=raster.png(pixels, 16, shapes, width=width), format="png")

    def _stylesheet_for(self, p: Palette) -> None:
        self._style.theme_settings(f"garage16-{p.name}", _stylesheet(p, self.px))


def _wheel_leaves_choice_alone(event) -> str:
    """The mouse wheel over a drop-down list must not change its value (a wheel turned to scroll the window did that);
    it scrolls the window instead, if that scrolls (client/gui/widgets.py Dialog)."""
    scroll = getattr(event.widget.winfo_toplevel(), "_g16_scroll", None)
    if scroll is not None:
        scroll(event)
    return "break"


def _stylesheet(p: Palette, px: Callable[[float], int]) -> dict:
    """Every ttk style of the client. Surfaces: "" (window), "Card", "Banner"."""
    surfaces = {"": p.bg, "Card": p.panel, "Banner": p.raised}

    def flat(color: str) -> dict:
        return {"background": color, "bordercolor": color, "lightcolor": color, "darkcolor": color}

    sheet: dict = {
        ".": {"configure": {
            "background": p.bg, "foreground": p.text, "font": "G16Body", "troughcolor": p.bg, "bordercolor": p.hairline,
            "lightcolor": p.bg, "darkcolor": p.bg, "focuscolor": p.text, "insertcolor": p.text,
            "selectbackground": p.signal, "selectforeground": p.on_signal, "fieldbackground": p.field,
            "space": px(6),            # between the icon and the text of a label
        }},
        "TSeparator": {"configure": {"background": p.hairline}},
    }

    for surface, color in surfaces.items():
        dot = f"{surface}." if surface else ""
        sheet[f"{dot}TFrame"] = {"configure": flat(color)}
        for role, look in {
            "": {"foreground": p.text, "font": "G16Body"},
            "Bold": {"foreground": p.text, "font": "G16BodyBold"},
            "Muted": {"foreground": p.muted, "font": "G16Body"},
            "Small": {"foreground": p.muted, "font": "G16Small"},
            "Error": {"foreground": p.signal_text, "font": "G16Body"},
            "Title": {"foreground": p.text, "font": "G16Title"},
            "Heading": {"foreground": p.muted, "font": "G16Heading"},
            "Value": {"foreground": p.text, "font": "G16Value"},
            "Time": {"foreground": p.text, "font": "G16Time"},
            "Number": {"foreground": p.text, "font": "G16Number"},
            "Mono": {"foreground": p.text, "font": "G16Mono"},
            "MonoSmall": {"foreground": p.muted, "font": "G16MonoSmall"},
            "Valid": {"foreground": p.valid, "font": "G16BodyBold"},
            "Invalid": {"foreground": p.signal_text, "font": "G16BodyBold"},
        }.items():
            sheet[f"{role + '.' if role else ''}{dot}TLabel"] = {"configure": {"background": color, "borderwidth": 0, "padding": 0, **look}}
        # The same number in another colour: state "selected" = best (purple), "invalid" = does not count
        for role in ("Time", "Number", "Mono", "MonoSmall"):
            sheet[f"{role}.{dot}TLabel"]["map"] = {"foreground": [("invalid", p.muted), ("selected", p.best)]}
        box = {"configure": {"background": color, "foreground": p.text, "font": "G16Body", "indicatorbackground": p.field,
                             "indicatorforeground": p.on_signal, "upperbordercolor": p.outline, "lowerbordercolor": p.outline,
                             "indicatorsize": px(14), "indicatormargin": (0, 0, px(8), 0), "padding": (0, px(2)), "focuscolor": p.text},
               "map": {"background": [("active", color)], "foreground": [("disabled", p.muted)],
                       "indicatorbackground": [("selected", p.signal), ("active", p.hairline)],
                       "upperbordercolor": [("focus", p.text), ("selected", p.signal)],
                       "lowerbordercolor": [("focus", p.text), ("selected", p.signal)]}}
        sheet[f"{dot}TRadiobutton"] = box
        # The check box is a picture of its own: a tick in a rounded box (clam draws a ×)
        sheet[f"{dot}TCheckbutton"] = {
            "configure": {**box["configure"], "padding": (0, px(2))},
            "map": {"background": [("active", color)], "foreground": [("disabled", p.muted)]},
            "layout": [("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("G16Check.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})],
        }
        sheet[f"Link.{dot}TButton"] = {
            "configure": {**flat(color), "foreground": p.text, "font": "G16Link", "padding": (0, px(4)), "anchor": "w"},
            "map": {"background": [("active", color)], "foreground": [("disabled", p.muted), ("active", p.signal_text)],
                    "bordercolor": [("focus", p.text)], "lightcolor": [], "darkcolor": []},
        }

    # A card is its 1 px border around the panel colour
    sheet["Outline.TFrame"] = {"configure": flat(p.hairline)}
    sheet["Tooltip.TLabel"] = {"configure": {"background": p.raised, "foreground": p.text, "font": "G16Small", "padding": (px(8), px(4))}}
    for kind, color in {"Info": p.off, "Warning": p.gold_fill, "Error": p.signal, "Good": p.valid_fill, "Best": p.best, "Plain": p.off}.items():
        sheet[f"{kind}.Bar.TFrame"] = {"configure": flat(color)}

    # The main button (red), the ordinary button (outlined) — 2 px ring in the text colour when focused
    no_focus_dots = [("Button.border", {"sticky": "nswe", "border": "1", "children": [
        ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})]
    sheet["TButton"] = {
        "configure": {"background": p.panel, "foreground": p.text, "bordercolor": p.outline, "lightcolor": p.panel, "darkcolor": p.panel,
                      "font": "G16Button", "padding": (px(16), px(8)), "anchor": "center", "relief": "raised", "borderwidth": 1},
        "map": {"background": [("disabled", p.bg), ("pressed", p.hairline), ("active", p.raised)],
                "lightcolor": [("focus", p.text), ("disabled", p.bg), ("pressed", p.hairline), ("active", p.raised)],
                "darkcolor": [("focus", p.text), ("disabled", p.bg), ("pressed", p.hairline), ("active", p.raised)],
                "foreground": [("disabled", p.muted)],
                "bordercolor": [("focus", p.text), ("disabled", p.hairline)]},
        "layout": no_focus_dots,
    }
    sheet["Primary.TButton"] = {
        "configure": {**flat(p.signal), "foreground": p.on_signal},
        "map": {"background": [("disabled", p.raised), ("pressed", p.signal), ("active", p.signal_hover)],
                "lightcolor": [("focus", p.text), ("disabled", p.raised), ("active", p.signal_hover)],
                "darkcolor": [("focus", p.text), ("disabled", p.raised), ("active", p.signal_hover)],
                "bordercolor": [("focus", p.text), ("disabled", p.raised), ("active", p.signal_hover)],
                "foreground": [("disabled", p.muted)]},
    }
    sheet["Small.TButton"] = {"configure": {"font": "G16ButtonSmall", "padding": (px(12), px(4))}}

    field = {"fieldbackground": p.field, "foreground": p.text, "bordercolor": p.outline, "lightcolor": p.field, "darkcolor": p.field,
             "insertcolor": p.text, "insertwidth": px(1), "padding": (px(8), px(6)), "arrowcolor": p.text, "background": p.field,
             "arrowsize": px(12)}
    focus_ring = {"bordercolor": [("focus", p.text)], "lightcolor": [("focus", p.text)], "darkcolor": [("focus", p.text)],
                  "foreground": [("disabled", p.muted)]}
    for widget in ("TEntry", "TCombobox", "TSpinbox"):
        sheet[widget] = {"configure": field, "map": dict(focus_ring)}
    sheet["TCombobox"]["layout"] = [
        ("Entry.field", {"sticky": "nswe", "children": [
            ("G16Combo.arrow", {"side": "right", "sticky": ""}),
            ("Combobox.padding", {"sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})]
    sheet["TCombobox"]["map"].update({"fieldbackground": [("readonly", p.field)], "selectbackground": [("readonly", p.field)],
                                      "selectforeground": [("readonly", p.text)], "background": [("active", p.hairline)]})
    # The thumb is the outline colour (3:1 against the track), the track the panel colour
    sheet["Vertical.TScrollbar"] = {
        "configure": {"background": p.outline, "troughcolor": p.panel, "bordercolor": p.panel, "lightcolor": p.outline,
                      "darkcolor": p.outline, "arrowcolor": p.muted, "gripcount": 0, "arrowsize": px(14), "relief": "flat"},
        "map": {"background": [("disabled", p.panel), ("active", p.muted)], "lightcolor": [("disabled", p.panel), ("active", p.muted)],
                "darkcolor": [("disabled", p.panel), ("active", p.muted)], "arrowcolor": [("disabled", p.hairline)]},
        "layout": [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})],
    }
    sheet["Treeview"] = {
        "configure": {"background": p.panel, "fieldbackground": p.panel, "foreground": p.text, "bordercolor": p.panel,
                      "lightcolor": p.panel, "darkcolor": p.panel, "font": "G16Body", "rowheight": px(28), "borderwidth": 0},
        "map": {"background": [("selected", p.hairline)], "foreground": [("selected", p.text)]},
        "layout": [("Treeview.treearea", {"sticky": "nswe"})],
    }
    # A list row: picture, then text — no indent for a tree that is none
    sheet["Item"] = {"layout": [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}), ("Treeitem.text", {"sticky": "nswe"})]})]}
    # The ring around a list or other thing that takes the keyboard focus and has no ring of its own (2 px)
    sheet["Focus.TFrame"] = {"configure": flat(p.text)}
    sheet["TNotebook"] = {"configure": {**flat(p.bg), "tabmargins": (0, 0, 0, 0), "borderwidth": 0}}
    sheet["TNotebook.Tab"] = {
        "configure": {**flat(p.bg), "foreground": p.muted, "font": "G16Button", "padding": (px(16), px(8)), "focuscolor": p.text,
                      "borderwidth": 1},
        "map": {"foreground": [("selected", p.text), ("active", p.text)], "background": [("selected", p.raised), ("active", p.raised)],
                "bordercolor": [("selected", p.outline), ("focus", p.text)], "lightcolor": [("selected", p.raised), ("active", p.raised)],
                "darkcolor": [("selected", p.raised), ("active", p.raised)], "expand": [("selected", (0, 0, 0, 0))]},
        "layout": [("Notebook.tab", {"sticky": "nswe", "children": [("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.focus", {"side": "top", "sticky": "nswe", "children": [("Notebook.label", {"side": "top", "sticky": ""})]})]})]})],
    }
    sheet["Heading"] = {"configure": {**flat(p.raised), "foreground": p.muted, "font": "G16Small", "padding": px(4)}}
    return sheet


def install(root: tk.Tk, mode: Optional[str] = None, scale: Optional[float] = None) -> Theme:
    """Gives a root window its Theme (once) and returns it."""
    theme = getattr(root, "_garage16_theme", None)
    if theme is None:
        theme = root._garage16_theme = Theme(root, mode=mode, scale=scale)
    return theme


def theme_of(widget) -> Theme:
    """The Theme of the root this widget belongs to."""
    return install(widget._root())


def color_tokens(palette: Palette) -> Dict[str, str]:
    return {f.name: getattr(palette, f.name) for f in fields(palette) if f.name != "name"}
