"""manager.py — the client's side of the overlays: hands every frame over, and starts, watches and ends the process.

frame() is called by the telemetry loop. While no overlay is on it is one comparison. Otherwise it copies about 40 numbers
into the shared area; whatever goes wrong there stays there (it is counted, and after some errors the overlays get no more
data until the client is started again), the recording never notices.

The overlay process is `Garage16.exe --overlays <area>` (as the analysis window: the packaged program runs itself). A thread
gives it a sign of life every second. Without one the overlay process ends by itself, so none is left behind when the client
is killed. When the overlay process ends unexpectedly it is started again, RESTARTS times within RESTART_WINDOW_S."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from typing import Callable, List, Optional

from client.i18n import N_
from client.overlays import settings as settings_module
from client.overlays.live import LiveLap
from client.overlays.settings import OverlaySettings
from client.overlays.shared import Area

logger = logging.getLogger("garage16.overlays")

BEAT_S = 1.0
LEAVING_LOOK_S = 0.1
RESTARTS, RESTART_WINDOW_S = 3, 600.0
RESTART_AFTER_S = (1.0, 5.0, 15.0)
MAX_FRAME_ERRORS = 20
END_WAIT_S = 2.0

OFF, RUNNING, RESTARTING, FAILED = "off", "running", "restarting", "failed"
STOPPED_TEXT = N_("The overlays stopped several times and stay off now. Your recording is not affected. The log file says why.")


def overlay_command(area: str) -> List[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--overlays", area]
    return [sys.executable, "-m", "client.main", "--overlays", area]


class OverlayManager:
    def __init__(self, on_problem: Callable[[str], None] = lambda text: None, popen: Callable = subprocess.Popen,
                 command: Callable[[str], List[str]] = overlay_command, clock: Callable[[], float] = time.monotonic):
        self.settings: OverlaySettings = settings_module.load()
        self.state = OFF
        self._on_problem, self._popen, self._command, self._clock = on_problem, popen, command, clock
        self._area: Optional[Area] = None
        self._live: Optional[LiveLap] = None          # not None = the telemetry loop writes
        self._frame_errors = 0
        self._process = None
        self._leaving = None                          # a process that was told to end and has not yet ...
        self._leave_by = 0.0                          # ... and when it is killed
        self._ends: List[float] = []                  # when the process ended unexpectedly
        self._start_at: Optional[float] = None
        self._beat = self._settings_serial = self._edit_serial = self._places_serial = 0
        self._edit = False
        self._lock = threading.RLock()                # process and settings only; the telemetry loop never takes it
        self._wake = threading.Event()
        self._closing = False
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ the telemetry loop

    def frame(self, frame) -> None:
        live = self._live
        if live is None:
            return
        try:
            serial = live.context_serial
            values = live.feed(frame)
            if values is None:
                return
            if live.context_serial != serial:
                self._area.context.write(*live.context_values(frame))
            self._area.state.write(*values)
        except Exception:  # noqa: BLE001 — an overlay is never worth a lap
            self._frame_errors += 1
            if self._frame_errors in (1, MAX_FRAME_ERRORS):
                logger.exception("Overlays: a frame could not be handed over (%d)", self._frame_errors)
            if self._frame_errors >= MAX_FRAME_ERRORS:
                self._live = None

    # ------------------------------------------------------------------ settings

    def start(self) -> None:
        """Once, when the client has started: with the overlays of last time."""
        with self._lock:
            self._apply()

    def change(self, settings: OverlaySettings) -> None:
        with self._lock:
            if self.state == FAILED or not self.settings.wanted:      # switched on (again) by the driver: a new chance
                self._ends.clear()
                self.state = OFF
            self.settings = settings
            settings_module.save(settings)
            self._settings_serial += 1
            self._apply()

    def set_editing(self, on: bool) -> None:
        with self._lock:
            self._edit = bool(on)
            self._edit_serial += 1
            self._send()

    def reset_places(self) -> None:
        """All overlays back to their standard place and size."""
        with self._lock:
            if self._process is None:
                settings_module.forget_places()
            else:                                      # the places are the overlay process's file
                self._places_serial += 1
                self._send()

    def status(self):
        """What the overlay process last said (shared.STATUS_FIELDS), None while it does not run."""
        area = self._area
        return area.status.read() if area is not None and self.state == RUNNING else None

    @property
    def editing(self) -> bool:
        status = self.status()
        return bool(status is not None and status.editing)

    # ------------------------------------------------------------------ the process

    def _apply(self) -> None:
        if self._closing:
            return
        if not self.settings.wanted:
            self._stop()
            self.state = OFF
            return
        if self._leaving is not None:                 # off and on again: look() starts it when the old one is gone
            self.state = RESTARTING
        elif self.state != FAILED and self._process is None and self._start_at is None:
            self._start()
        else:
            self._send()

    def _start(self) -> None:
        self._start_at = None
        try:
            if self._area is None:
                self._area = Area.create()            # kept until the client ends: the telemetry loop may be writing
            self._send()
            options = {"close_fds": True, "stdin": subprocess.DEVNULL}
            if os.name == "nt":
                # behind the game and the recording when the processor is busy
                options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            self._process = self._popen(self._command(self._area.name), **options)
        except (OSError, ValueError):
            logger.exception("The overlay process could not be started")
            self._ended()
            return
        self.state = RUNNING
        if self._live is None and self._frame_errors < MAX_FRAME_ERRORS:
            self._live = LiveLap()
        if self._thread is None:
            self._thread = threading.Thread(target=self._watch, name="overlays", daemon=True)
            self._thread.start()

    def _send(self) -> None:
        if self._area is not None:
            self._area.control.write(self._beat & 0xFFFFFFFF, self._settings_serial, self._edit_serial, self._places_serial, self._edit,
                                     self._leaving is not None)

    def _stop(self) -> None:
        """Tells the process to end. The watching thread sees it off: this runs in the window's thread, which must not wait."""
        self._live, self._start_at = None, None
        process, self._process = self._process, None
        if process is not None:
            self._leaving, self._leave_by = process, self._clock() + END_WAIT_S
            self._send()

    def _see_off(self) -> None:
        if self._leaving.poll() is None:
            if self._clock() >= self._leave_by:
                self._leaving.kill()
            return
        self._leaving = None
        if self.settings.wanted and self.state == RESTARTING:
            self._start()

    def _ended(self) -> None:
        """It ended although nobody asked it to."""
        now = self._clock()
        self._process = None
        self._ends = [moment for moment in self._ends if now - moment < RESTART_WINDOW_S] + [now]
        if len(self._ends) > RESTARTS:
            self.state, self._live = FAILED, None
            logger.warning("The overlay process ended %d times — it is not started again.", len(self._ends))
            self._on_problem(STOPPED_TEXT)
        else:
            self.state = RESTARTING
            self._start_at = now + RESTART_AFTER_S[len(self._ends) - 1]
        if self._thread is None and self.state == RESTARTING:
            self._thread = threading.Thread(target=self._watch, name="overlays", daemon=True)
            self._thread.start()

    def look(self) -> None:
        """One round of the watching thread."""
        with self._lock:
            if self._closing:
                return
            self._beat += 1
            if self._leaving is not None:
                self._send()
                self._see_off()
            elif self._process is not None:
                code = self._process.poll()
                if code is None:
                    self._send()
                else:
                    logger.warning("The overlay process ended (code %s).", code)
                    self._ended()
            elif self._start_at is not None and self._clock() >= self._start_at:
                self._start()

    def _watch(self) -> None:
        while not self._wake.wait(BEAT_S if self._leaving is None else LEAVING_LOOK_S):
            try:
                self.look()
            except Exception:  # noqa: BLE001
                logger.exception("Overlays: watching the process failed")

    def close(self) -> None:
        """The client ends."""
        with self._lock:
            self._closing = True
            self._stop()
            self.state = OFF
            process, self._leaving = self._leaving, None
        self._wake.set()
        if process is not None:                       # nobody is left to see it off
            try:
                process.wait(END_WAIT_S)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(END_WAIT_S)
        if self._area is not None:
            self._area.close()
