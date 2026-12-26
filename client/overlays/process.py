"""process.py — the overlay process: `Garage16.exe --overlays <area>`.

One loop on the main thread: read the shared area, let every overlay draw, handle the window's events, sleep until the next
picture. HZ pictures a second while there is something new, less while there is not. It ends when the client says so or gives
no sign of life for LOST_AFTER_S. Loading the reference laps and the keys have threads of their own."""

from __future__ import annotations

import logging
import os
import time
import tkinter as tk
from typing import Dict

from client.gui import placement, windows
from client.overlays import presets, registry, settings as settings_module
from client.overlays.base import Look
from client.overlays.demo import DemoView
from client.overlays.hotkeys import EDIT, SHOW, Hotkeys
from client.overlays.notice import Notice
from client.overlays.reference import ReferenceLoader
from client.overlays.settings import Layout
from client.overlays.shared import PITS, Area
from client.overlays.view import View
from client.overlays.window import OverlayWindow

logger = logging.getLogger("garage16.overlays")

HZ, IDLE_HZ = 60.0, 10.0
CONTROL_S, STATUS_S, HOUSE_S = 0.1, 1.0, 2.0
LOST_AFTER_S = 10.0


class OverlayProcess:
    def __init__(self, area: Area, root: tk.Tk, loader=None, hotkeys=None):
        self.area, self.root = area, root
        self.look = Look(root)
        self.view = View()
        self.loader = loader or ReferenceLoader()
        self.hotkeys = hotkeys or Hotkeys()
        self.layout = Layout.load()
        self.settings = settings_module.load()
        self.windows: Dict[str, OverlayWindow] = {}
        self.running, self.editing, self.hidden = True, False, False
        self._demo = None
        self._example = DemoView(self.settings.source)   # what they show in the pits, where they have nothing to say
        self.notice = Notice(root, self.look)
        self._control = None
        self._beat, self._beat_at = None, None
        self._seen = 0                                   # the counter of the last state read
        self._context = None
        self._screens = placement.screens_of(root)
        self._next = {"control": 0.0, "status": 0.0, "house": 0.0}
        self._sum = {"frames": 0, "read": 0, "missed": 0, "delay": 0.0, "delay_max": 0.0, "draw": 0.0}
        self._since, self._cpu, self._status_beat = time.perf_counter(), time.process_time(), 0
        self.hotkeys.switch(self.settings.keys)
        self._arrange()

    # ------------------------------------------------------------------ which windows there are

    def _arrange(self) -> None:
        session = self.view.state.session if self.view.state is not None else None
        wanted = presets.shown_keys(self.settings, session, registry.KEYS, self.editing)
        for key in [key for key in self.windows if key not in wanted]:
            self.windows.pop(key).destroy()
        for key in wanted:
            if key not in self.windows:
                self.windows[key] = OverlayWindow(self.root, registry.BY_KEY[key], self.look, self.layout.get(key), self.settings.opacity,
                                                  self.layout.put, lambda: self.set_editing(False))
                if self.editing:
                    self.windows[key].set_editing(True)

    def set_editing(self, on: bool) -> None:
        if on != self.editing:
            self.editing = on
            self._demo = DemoView(self.settings.source) if on else None
            self._arrange()                                  # in edit mode every compilation's overlays (presets.py)
            for window in self.windows.values():
                window.set_editing(on)
                if not on:
                    window.show(False)

    # ------------------------------------------------------------------ the client's side

    def _read_control(self, now: float) -> None:
        control = self.area.control.read()
        if control is None:
            if self._beat_at is None:
                self._beat_at = now
        else:
            before, self._control = self._control, control
            if control.beat != self._beat:
                self._beat, self._beat_at = control.beat, now
            if control.quit:
                self.running = False
            if before is None:
                if control.edit:                         # restarted while the driver was arranging them
                    self.set_editing(True)
            else:
                if control.places_serial != before.places_serial:
                    self.layout.clear()
                    for window in self.windows.values():
                        window.move_back(None)
                if control.settings_serial != before.settings_serial:
                    self._new_settings()
                if control.edit_serial != before.edit_serial:
                    self.set_editing(bool(control.edit))
        if self._beat_at is not None and now - self._beat_at > LOST_AFTER_S:
            logger.warning("No sign of life from the client — the overlays end.")
            self.running = False

    def _new_settings(self) -> None:
        before, self.settings = self.settings, settings_module.load()
        if self.settings.opacity != before.opacity:
            for window in self.windows.values():
                window.set_opacity(self.settings.opacity)
        self.hotkeys.switch(self.settings.keys)
        if self.editing:
            self._demo = DemoView(self.settings.source)
        self._example = DemoView(self.settings.source)
        self._arrange()

    def _read_keys(self) -> None:
        while not self.hotkeys.pressed.empty():
            key = self.hotkeys.pressed.get()
            if key == SHOW:
                self._show_or_hide()
            elif key == EDIT:
                self.set_editing(not self.editing)

    def _show_or_hide(self) -> None:
        """On or off, wherever the driver is, and a message says which. While he arranges them they stay on."""
        self.hidden = not self.hidden and not self.editing
        self.notice.say(self.view.now, not self.hidden, later=not self.editing and not self.view.in_car)

    # ------------------------------------------------------------------ one picture

    def step(self, now: float) -> None:
        view, view.now = self.view, now
        if now >= self._next["control"]:
            self._next["control"] = now + CONTROL_S
            self._read_control(now)
        counter = self.area.state.counter()
        state = self.area.state.read() if counter != self._seen else None
        if state is not None:
            if self._seen:
                self._sum["missed"] += max((counter - self._seen) // 2 - 1, 0)
            self._seen = counter
            self._sum["read"] += 1
            before = view.state
            view.take(state, now)
            if before is None or state.context_serial != before.context_serial:
                self._context = None
                self._arrange()                          # another kind of session, another compilation
            if self._context is None or self._context.serial != state.context_serial:
                self._context = self.area.context.read()
                if self._context is not None and self._context.serial == state.context_serial:
                    view.strategy.know(self._context)
            if self._context is not None and self._context.serial == state.context_serial:
                self.loader.load(self._context, in_the_pits=bool(state.hidden & PITS) and state.speed < 1.0)
        loaded = self.loader.loaded
        view.source = self.settings.source
        view.use(loaded.references, loaded.state, loaded.extra)
        self._read_keys()
        started = time.perf_counter()
        if self.editing:
            for window in self.windows.values():
                window.draw(self._demo)
        else:
            for window in self.windows.values():
                if self.hidden or not view.in_car:
                    window.show(False)
                else:
                    real = view.on_track or (window.kind.in_pits and view.strategy_advice() is not None)
                    window.draw(view if real else self._example, example=not real)
        self.notice.look(now)
        self.root.update()
        done = time.perf_counter()
        self._sum["draw"] += done - started
        self._sum["frames"] += 1
        if state is not None:
            delay = done - state.written
            self._sum["delay"] += delay
            self._sum["delay_max"] = max(self._sum["delay_max"], delay)
        if now >= self._next["house"]:
            self._next["house"] = now + HOUSE_S
            self._keep_house()
        if now >= self._next["status"]:
            self._next["status"] = now + STATUS_S
            self._write_status(done)

    def _keep_house(self) -> None:
        screens = placement.screens_of(self.root)
        if screens != self._screens:                     # one was unplugged, or the resolution changed
            self._screens = screens
            for key, window in self.windows.items():
                window.move_back(self.layout.get(key))
        for window in self.windows.values():
            window.keep_in_front()
        self.notice.keep_in_front()

    def _write_status(self, now: float) -> None:
        total, span = self._sum, max(now - self._since, 1e-6)
        cpu = time.process_time()
        self._status_beat += 1
        reference = self.view.reference
        state = 2 if reference is not None else 0 if self.view.loading or self.view.state is None else 1
        pictures, read = max(total["frames"], 1), max(total["read"], 1)
        self.area.status.write(self._status_beat, os.getpid(), self.editing, self.hotkeys.failed, total["frames"] / span, 1000 * total["delay"] / read,
                               1000 * total["delay_max"], 100 * (cpu - self._cpu) / span, 1000 * total["draw"] / pictures, total["read"],
                               total["missed"], self.area.state.discarded, state, reference.lap_time if reference is not None else 0.0)
        self._sum = dict.fromkeys(total, 0) | {"delay": 0.0, "delay_max": 0.0, "draw": 0.0}
        self._since, self._cpu = now, cpu

    def run(self) -> None:
        due = time.perf_counter()
        while self.running:
            self.step(time.monotonic())
            due += 1.0 / (HZ if self.view.fresh or self.editing else IDLE_HZ)
            now = time.perf_counter()
            if due < now:
                due = now                                # late: go on from here, do not try to catch up
            time.sleep(due - now)

    def close(self) -> None:
        self.hotkeys.switch(False)
        for window in self.windows.values():
            window.destroy()
        self.windows.clear()
        self.notice.destroy()


def run(area_name: str) -> int:
    from client.gui.theme import install, prepare_process
    from client.i18n import load_language

    load_language()
    prepare_process()
    windows.fine_timer()
    if hasattr(os, "nice"):
        os.nice(10)                                      # behind the recording; on Windows the client starts it that way
    area = Area(area_name)
    root = tk.Tk()
    root.withdraw()
    root.title("Garage16")
    install(root)
    overlays = OverlayProcess(area, root)
    try:
        overlays.run()
    finally:
        overlays.close()
    return 0
