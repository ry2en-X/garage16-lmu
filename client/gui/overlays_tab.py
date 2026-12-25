"""overlays_tab.py — the tab "Overlays (Beta)" of the settings window (V1.1).

Shows what registry.OVERLAYS holds: a switch per overlay, a preview of the chosen one (drawn by the overlay itself from a
made-up moment, client/overlays/demo.py), the lap to compare with, opacity, edit mode, keys and — as soon as every overlay in
them exists (client/overlays/presets.py) — the compilations per kind of session. Everything takes effect at once."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from dataclasses import replace
from tkinter import ttk

from client.gui.status import format_time
from client.gui.widgets import button
from client.i18n import N_, t
from client.overlays import manager as manager_module, presets, reference as reference_module, registry, stint
from client.overlays.base import Look
from client.overlays.demo import DemoView
from client.overlays.settings import OPACITIES, SOURCES

PREVIEW_WIDTH, PREVIEW_HEIGHT = 460, 136
STATE_TEXTS = {
    manager_module.OFF: N_("Switched off"), manager_module.RUNNING: N_("Running"), manager_module.RESTARTING: N_("Starting again …"),
    manager_module.FAILED: N_("Stopped after several errors. Switch an overlay off and on to try again."),
}


class Preview:
    """The chosen overlay on a dark canvas, at the size it has over the game (smaller when it is wider than the tab)."""

    def __init__(self, parent, px, source):
        self._look, self._source, self._px = Look(parent), source, px
        self.canvas = tk.Canvas(parent, width=px(PREVIEW_WIDTH), height=px(PREVIEW_HEIGHT), highlightthickness=0, borderwidth=0,
                                background=self._look.palette.bg, takefocus=0)
        self._inner = tk.Canvas(self.canvas, highlightthickness=0, borderwidth=0, background=self._look.palette.panel, takefocus=0)
        self._item = self.canvas.create_window(px(PREVIEW_WIDTH) // 2, px(PREVIEW_HEIGHT) // 2, window=self._inner)

    def show(self, key: str) -> None:
        kind = registry.BY_KEY[key]
        share = min(1.0, (PREVIEW_WIDTH - 16) / kind.size[0], (PREVIEW_HEIGHT - 16) / kind.size[1])
        width, height = (self._px(side * share) for side in kind.size)
        self._inner.delete("all")
        self._inner.configure(width=width, height=height)
        self.canvas.itemconfigure(self._item, width=width, height=height)
        self.overlay = kind(self._inner, self._look)
        self.overlay.resize(width, height)
        self.overlay.draw(DemoView(self._source()))


def pace_source_address():
    """Where Ohne Speed's times are published, as the server last said it with the reference laps; None before that."""
    config = reference_module.read_config()
    if config is None:
        return None
    try:
        return next(filter(None, map(stint.source_address, reference_module.Store.for_config(config).race_paces())), None)
    except OSError:
        return None


def build_tab(app, dialog, page) -> None:
    from client.gui.settings_dialog import _choice

    overlays, px, window = app.overlays, dialog.theme.px, dialog.window

    def change(**what) -> None:
        overlays.change(replace(overlays.settings, **what))
        refresh()

    page.note(t("Not yet checked in every situation. Please report errors."), "Muted")

    # ---- which ones
    page.heading(t("Windows over the game"))
    preview = Preview(page.frame, px, lambda: overlays.settings.source)
    boxes = {}

    def switched(key: str) -> None:
        overlays.change(overlays.settings.switched(key, bool(boxes[key][0].get())))
        show(key)
        refresh()

    for kind in registry.OVERLAYS:
        holder = page.row("")
        holder.grid_configure(column=0, columnspan=2)
        value = tk.BooleanVar(window, value=kind.key in overlays.settings.shown)
        box = ttk.Checkbutton(holder, text=t(kind.title), variable=value, command=lambda key=kind.key: switched(key))
        box.pack(anchor="w")
        ttk.Label(holder, text=t(kind.about), style="Small.TLabel", justify="left", wraplength=px(PREVIEW_WIDTH)).pack(anchor="w", padx=(px(26), 0))
        boxes[kind.key] = (value, box)
        if kind.key == "stint":                                # figures from outside are named, with a link once the address is known
            text, address = t("Reference times: {0}", stint.SOURCE_NAME), pace_source_address()
            source = (button(holder, text, lambda address=address: webbrowser.open(address), kind="link") if address
                      else ttk.Label(holder, text=text, style="Small.TLabel"))
            source.pack(anchor="w", padx=(px(26), 0))
    state = page.note("")

    chosen = _choice(page.row(t("Preview")), tuple((kind.key, kind.title) for kind in registry.OVERLAYS), registry.KEYS[0], lambda key: show(key))
    chosen.pack(anchor="w")

    def show(key: str) -> None:
        chosen.current(registry.KEYS.index(key))
        preview.show(key)

    preview.canvas.grid(row=page.next_row, column=0, columnspan=2, sticky="w", pady=(px(4), px(8)))
    page.next_row += 1

    # ---- compilations: here as soon as all their overlays exist
    offered = presets.offered(registry.KEYS)
    if len(offered) == len(presets.PRESETS):
        page.heading(t("Compilations"))
        holder = page.row(t("Session type"))
        automatic = tk.BooleanVar(window, value=overlays.settings.by_session)
        ttk.Checkbutton(holder, text=t("Switch automatically"), variable=automatic, command=lambda: change(by_session=bool(automatic.get()))).pack(anchor="w")
        row = ttk.Frame(holder)
        row.pack(anchor="w", pady=(px(4), 0))
        for preset in offered:
            def take(preset=preset) -> None:
                automatic.set(False)
                change(shown=preset.overlays, by_session=False)
            button(row, t(preset.title), take, kind="small").pack(side="left", padx=(0, px(8)))
        for preset in offered:
            what = ", ".join(t(registry.BY_KEY[key].title) for key in preset.overlays)
            ttk.Label(holder, text=f"{t(preset.title)}: {what}", style="Small.TLabel", justify="left", wraplength=px(PREVIEW_WIDTH - 130)).pack(anchor="w")

    # ---- the lap to compare with
    page.heading(t("Compare with"))

    def new_source(source: str) -> None:
        change(source=source)
        show(registry.KEYS[chosen.current()])

    _choice(page.row(t("Reference lap")), SOURCES, overlays.settings.source, new_source).pack(anchor="w")
    reference = page.note(t("Loaded at the start of a session, only from valid, official laps."))

    # ---- look, place, keys
    page.heading(t("Appearance"))
    _choice(page.row(t("Opacity")), tuple((value, f"{value} %") for value in OPACITIES), overlays.settings.opacity,
            lambda value: change(opacity=value), width=8).pack(anchor="w")
    holder = page.row(t("Position and size"))
    arrange = button(holder, t("Move and resize"), lambda: (overlays.set_editing(not overlays.editing), window.after(300, refresh)))
    arrange.pack(side="left", padx=(0, px(8)))
    button(holder, t("Back to standard"), overlays.reset_places, kind="link").pack(side="left")
    keys = tk.BooleanVar(window, value=overlays.settings.keys)
    ttk.Checkbutton(page.row(t("Keys")), text=t("Shift + F8: show or hide") + "\n" + t("Shift + F9: move and resize"), variable=keys,
                    command=lambda: change(keys=bool(keys.get()))).pack(anchor="w")
    taken = page.note("")

    def refresh() -> None:
        """What is on, and what the overlay process says."""
        status, by_session = overlays.status(), overlays.settings.by_session
        for key, (value, box) in boxes.items():
            value.set(key in overlays.settings.shown)
            box.state(["disabled"] if by_session else ["!disabled"])
        state.configure(text=t(STATE_TEXTS[overlays.state]))
        arrange.state(["!disabled"] if overlays.state == manager_module.RUNNING else ["disabled"])
        arrange.configure(text=t("Done") if status is not None and status.editing else t("Move and resize"))
        reference.configure(text=t("Loaded at the start of a session, only from valid, official laps.") if status is None or status.reference == 0
                            else t("Reference lap ready: {0}", format_time(status.reference_time)) if status.reference == 2 else t("No reference lap yet"))
        taken.configure(text=t("Another program already uses one of the keys.") if status is not None and status.keys_failed else "")

    def again() -> None:
        if window.winfo_exists():
            refresh()
            window.after(1000, again)

    show(registry.KEYS[0])
    again()
