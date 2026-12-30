"""service.py — the calculator in the client: listens to the telemetry loop, keeps what was measured, asks the website.

frame() runs in the telemetry loop: some numbers into the tracker, no file, no request, and it never raises. Files and requests
are the work of a thread of its own that looks around every WORK_S."""

from __future__ import annotations

import logging
import threading
from collections import namedtuple
from typing import Callable, Optional

from client.overlays.live import LiveLap
from client.overlays.shared import STATE_FIELDS
from client.strategy import calc, figures as figures_module, store, website as website_module
from client.strategy.figures import Figures, Website
from client.strategy.tracker import SessionTracker

logger = logging.getLogger("garage16.strategy")

State = namedtuple("State", [name for name, _ in STATE_FIELDS])
WORK_S = 2.0
MAX_ERRORS = 20


def _text(raw) -> str:
    return (raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw or "")).strip()


class StrategyService:
    def __init__(self, read_config: Optional[Callable] = None, fetch: Callable = website_module.fetch):
        self.tracker = SessionTracker()
        self.rules = store.load_rules()
        self.website = Website()
        self.tank: Optional[float] = None
        self.track = self.car = ""                      # as LMU names them now
        self._names: dict = {}                          # what the website is asked with
        self._live = LiveLap()
        self._errors = 0
        self._saved = (0, 0, 0)                         # tracker.changed, stops and lanes already in the file
        self._tracker_of_saved: Optional[int] = None
        self._asked: Optional[tuple] = None
        self._read_config, self._fetch = read_config, fetch
        self._wake, self._thread = threading.Event(), None

    # ------------------------------------------------------------------ the telemetry loop

    def frame(self, frame) -> None:
        if self._errors >= MAX_ERRORS:
            return
        try:
            live, serial = self._live, self._live.context_serial
            values = live.feed(frame)
            if values is None:
                return
            if live.context_serial != serial:
                self._session(frame)
            self.tracker.feed(State._make(values))
        except Exception:  # noqa: BLE001 — a calculation is never worth a lap
            self._errors += 1
            if self._errors in (1, MAX_ERRORS):
                logger.exception("Strategy: a frame could not be used (%d)", self._errors)

    def _session(self, frame) -> None:
        """Another session, track or car. A new tracker: the thread may still be saving the old one."""
        tele, scoring, session = frame.telemetry, frame.scoring, frame.session
        tracker = SessionTracker()
        tracker.track_length = self._live.track_length
        capacity = float(getattr(tele, "fuel_capacity", 0.0) or 0.0)
        name = _text(tele.vehicle_name)
        model = _text(bytes(getattr(tele, "vehicle_model", b"")))
        self.tracker = tracker
        self.tank = capacity if 0.5 <= capacity <= 500 else None
        self.track, self.car = _text(session.track_name), model or name
        self._names = {"track_name": self.track, "car_name": name, "veh_file": _text(getattr(scoring, "veh_filename", b"")), "vehicle_model": model}

    # ------------------------------------------------------------------ the thread

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="strategy", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._wake.wait(WORK_S):
            try:
                self.work()
            except Exception:  # noqa: BLE001
                logger.exception("Strategy: saving or asking failed")

    def work(self) -> None:
        self.save()
        self.ask()

    def save(self) -> None:
        tracker, track, car, tank = self.tracker, self.track, self.car, self.tank
        if id(tracker) != self._tracker_of_saved:
            self._tracker_of_saved, self._saved = id(tracker), (-1, 0, 0)
        changed, stops_kept, lanes_kept = self._saved
        if tracker.changed == changed or not track:
            return
        changed, stops = tracker.changed, list(tracker.stops)
        lanes = [stop.lane for stop in stops if stop.lane is not None]
        use = tracker.use() if len(tracker.laps) >= figures_module.MIN_LAPS else None
        store.keep(track, car, tracker.race, use, tank, lanes if len(lanes) != lanes_kept else [],
                   [store.KeptStop(stop.litres, stop.standing, stop.energy, stop.filling, stop.tyres) for stop in stops[stops_kept:]
                    if stop.litres >= figures_module.MIN_LITRES or stop.energy >= figures_module.MIN_ENERGY], tracker.wear())
        self._saved = (changed, len(stops), len(lanes))

    def ask(self) -> None:
        """Once per track and car."""
        names = dict(self._names)
        key = (names.get("track_name"), names.get("vehicle_model") or names.get("car_name"))
        if not names or key == self._asked or self._read_config is None:
            return
        config = self._read_config()
        if config is None:
            return
        self._asked = key
        self.website = self._fetch(config, names) or Website()

    def close(self) -> None:
        self._wake.set()
        try:
            self.save()
        except Exception:  # noqa: BLE001
            logger.exception("Strategy: saving failed")

    # ------------------------------------------------------------------ the window

    @property
    def key(self) -> str:
        return store.combination(self.track, self.car)

    @property
    def connected(self) -> bool:
        """LMU says which car and track it is; without it the driver may choose one."""
        return self.tracker.state is not None

    def pick(self, track: str, car: str) -> None:
        if not self.connected:
            self.track, self.car, self.tank = track, car, None
            self._names = {"track_name": track, "car_name": car, "vehicle_model": car}

    def change(self, rules: store.Rules) -> None:
        self.rules = rules
        store.save_rules(rules)

    def figures(self) -> Figures:
        """For the car and track of now. In a race the plan takes what this race measured."""
        website = self.website if self._asked == (self.track, self.car) else Website(rule_sets=self.website.rule_sets)
        return figures_module.choose(self.rules, store.load_kept(self.track, self.car), self.tracker, self.tank, website, self.key)

    def advice(self, found: Figures) -> Optional[calc.Advice]:
        return figures_module.advice(found, self.tracker)
