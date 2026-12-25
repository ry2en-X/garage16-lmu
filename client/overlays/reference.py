"""reference.py — the laps the overlays compare with.

At the start of a session (track and car are known) a thread of the overlay process asks the server once which laps there
are for the four sources (GET /api/v1/overlays/references: official laps only) and fetches those that are not on this PC
yet, from the same endpoint the LapTime Analyzer draws (GET /api/v1/analysis/compare). While driving nothing is asked; only
when the car stands in the pits it may look again (a new best lap, or the server was away at the start). Without the server the
laps kept last time are used. What this PC knows about laps the server has not judged is never a reference: an invalid,
waiting or not scored lap cannot get in here.

Kept in <config folder>/overlay_references/<account>/: one index per track and car, one file per lap. Laps of an account
that is no longer connected are removed.

Reference.time_at() is the clock of that lap from the line on, fitted to its official lap time — live.LiveLap measures the
running lap the same way, so the difference is what the LapTime Analyzer will show for the finished lap."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import shutil
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from client import config as config_module
from client.overlays import corners as corners_module
from client.telemetry.reader import model_text

logger = logging.getLogger("garage16.overlays")

CHANNELS = ("speed", "throttle", "brake", "steering", "gear")          # server/analysis/telemetry_channels.py
STEP_M, MAX_POINTS = 2.0, 8000
CALIBRATION_MAX_S = 0.5            # as server/analysis/telemetry_analysis.py
END_GAP_MAX_M = 100.0
FORMAT = 1
KEEP_LAPS = 60
AGAIN_AFTER_S = 120.0
TIMEOUT_S = (10, 30)


class Unusable(ValueError):
    """The server's answer cannot be used as a reference."""


@dataclass(frozen=True)
class Key:
    """Track and car as LMU names them — as the recording sends them to the server."""
    track_name: str
    car_name: str
    veh_file: str
    vehicle_model: str
    vehicle_class: str = ""

    @classmethod
    def of(cls, context) -> "Key":
        """From shared.CONTEXT_FIELDS."""
        def raw(value: bytes) -> str:
            return value.split(b"\x00", 1)[0].decode(errors="replace")
        return cls(raw(context.track_name), raw(context.vehicle_name), raw(context.veh_file), model_text(context.vehicle_model.split(b"\x00", 1)[0]),
                   raw(context.vehicle_class))

    @property
    def file(self) -> str:
        return hashlib.sha256("\n".join((self.track_name, self.veh_file, self.vehicle_model or self.car_name)).encode()).hexdigest()[:24]


@dataclass
class Reference:
    """One lap on an even grid of the distance. Units as in the LapTime Analyzer: km/h, %, steering in % (right = +)."""
    lap_id: int
    lap_time: float
    start: float
    step: float
    times: Sequence[float]                       # since the line, fitted to lap_time
    channels: Dict[str, Sequence[float]]
    steer_sign: float = 1.0                      # LMU's raw steering times this is "right = +"
    x: Optional[Sequence[float]] = None          # plan view of the line, m (server's map); None: left/right not known
    y: Optional[Sequence[float]] = None
    driver_name: str = ""
    own: bool = False
    length: float = 0.0
    corners: tuple = ()                          # corners.Corner, as the server found them in this lap
    mirrored: bool = False                       # x is -(world x), as the server's map is drawn
    _speeds: tuple = field(default=(1.0, 1.0), repr=False)      # m/s at the first and last point

    @property
    def end(self) -> float:
        return self.start + self.step * (len(self.times) - 1)

    def _at(self, values: Sequence[float], dist: float) -> float:
        place = (dist - self.start) / self.step
        if place <= 0:
            return values[0]
        index = int(place)
        if index >= len(values) - 1:
            return values[-1]
        return values[index] + (place - index) * (values[index + 1] - values[index])

    def time_at(self, dist: float) -> float:
        """Seconds from the line to `dist`. Before the first and after the last point at the speed there."""
        if dist < self.start:
            return self.times[0] - (self.start - dist) / self._speeds[0]
        if dist > self.end:
            return self.times[-1] + (dist - self.end) / self._speeds[1]
        return self._at(self.times, dist)

    def value(self, channel: str, dist: float) -> Optional[float]:
        """None when the lap has no such channel. The gear is the one that was in at that point, never in between."""
        values = self.channels.get(channel)
        if not values:
            return None
        if channel == "gear":
            return values[min(max(int((dist - self.start) / self.step), 0), len(values) - 1)]
        return self._at(values, dist)


def _numbers(values) -> Optional[List[float]]:
    """A channel without holes: a missing value takes the one before."""
    if not isinstance(values, list) or not values:
        return None
    out, last = [], next((v for v in values if isinstance(v, (int, float))), None)
    if last is None:
        return None
    for value in values:
        last = value if isinstance(value, (int, float)) else last
        out.append(float(last))
    return out


def build(stored: dict, track_length: float = 0.0) -> Reference:
    """The Reference from what compact() kept. `track_length`: LMU's, to fit the clock to the official time at the line."""
    try:
        times, lap_time = [float(v) for v in stored["times"]], float(stored["lap_time"])
        start, step = float(stored["start"]), float(stored["step"])
        channels = {key: values for key, values in stored["channels"].items() if len(values) == len(times)}
        first = int(stored.get("first", 0))
        # an implausible beginning (server: clean_from_m) is left out, exactly as in the LapTime Analyzer
        times, start = times[first:], start + first * step
        channels = {key: values[first:] for key, values in channels.items()}
        if len(times) < 10 or step <= 0 or lap_time <= 0 or any(b < a for a, b in zip(times, times[1:])):
            raise Unusable("times")
        speed = channels.get("speed") or [100.0]
        speeds = (max(speed[0] / 3.6, 5.0), max(speed[-1] / 3.6, 5.0))
        base = times[0] - start / speeds[0]                       # the moment at the line on the recording's clock
        end = start + step * (len(times) - 1)
        rate = 0.0
        if abs(track_length - end) <= END_GAP_MAX_M:
            over = times[-1] + (track_length - end) / speeds[1] - base
            if abs(lap_time - over) <= CALIBRATION_MAX_S:
                rate = (lap_time - over) / track_length
        fitted = [t - base + rate * (start + i * step) for i, t in enumerate(times)]
        mirrored = stored.get("mirrored")                          # without it left and right are not known
        plan = [stored.get(axis)[first:] if stored.get(axis) and mirrored is not None else None for axis in ("x", "y")]
        return Reference(int(stored["lap_id"]), lap_time, start, step, fitted, channels, float(stored.get("steer_sign") or 1.0),
                         plan[0], plan[1], str(stored.get("driver_name") or ""), bool(stored.get("own")), track_length or end,
                         mirrored=bool(mirrored), _speeds=speeds)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise Unusable(str(exc)) from exc


def compact(answer: dict, entry: dict) -> dict:
    """What is kept of GET /analysis/compare?lap_a=…  `entry`: the lap's line of GET /overlays/references."""
    try:
        times = answer["time"]["a"]
        grid = answer["grid"]
        if not isinstance(times, list) or any(not isinstance(v, (int, float)) for v in times):
            raise Unusable("times")
        begins = ((answer.get("start") or {}).get("a") or {}).get("clean_from_m")
        first = 0 if begins is None else max(math.ceil((float(begins) - grid["start"]) / grid["step"] - 0.05), 0)
        channels = {key: _numbers((answer["channels"].get(key) or {}).get("a")) for key in CHANNELS}
        plan, orientation = answer.get("map") or {}, (answer.get("orientation") or {}).get("a") or {}
        return {"format": FORMAT, "lap_id": int(entry["lap_id"]), "lap_time": float(entry["lap_time"]), "own": bool(entry.get("own")),
                "driver_name": entry.get("driver_name") or "", "start": grid["start"], "step": grid["step"], "first": first,
                "times": times, "channels": {key: values for key, values in channels.items() if values},
                "steer_sign": -1.0 if orientation.get("steering") == -1 else 1.0, "x": _numbers(plan.get("x_a")), "y": _numbers(plan.get("y_a")),
                "mirrored": bool(plan.get("mirrored")) if plan.get("a_decided") else None}
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise exc if isinstance(exc, Unusable) else Unusable(str(exc)) from exc


class Store:
    """The laps kept on this PC for one account."""

    def __init__(self, root: Path, account: str):
        self.root, self.folder = root, root / account

    @classmethod
    def for_config(cls, config) -> "Store":
        account = hashlib.sha256(f"{config.api_url}\n{config.auth_token}".encode()).hexdigest()[:16]
        return cls(config_module.CONFIG_PATH.parent / "overlay_references", account)

    def _read(self, name: str) -> Optional[dict]:
        try:
            data = json.loads((self.folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) and data.get("format") == FORMAT else None

    def _write(self, name: str, data: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        beside = self.folder / (name + ".tmp")
        beside.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        os.replace(beside, self.folder / name)

    def lap(self, lap_id: int) -> Optional[dict]:
        return self._read(f"lap_{int(lap_id)}.json")

    def keep(self, stored: dict) -> None:
        self._write(f"lap_{stored['lap_id']}.json", stored)

    def index(self, key: Key) -> Dict[str, dict]:
        data = self._read(f"index_{key.file}.json")
        entries = data.get("sources") if data else None
        return {source: entry for source, entry in entries.items() if isinstance(entry, dict)} if isinstance(entries, dict) else {}

    def kept_extra(self, key: Key) -> dict:
        data = self._read(f"index_{key.file}.json")
        kept = data.get("extra") if data else None
        return kept if isinstance(kept, dict) else {}

    def race_paces(self):
        """The race pace of every track and car kept here, the one asked for last first."""
        for path in sorted(self.folder.glob("index_*.json"), key=lambda path: path.stat().st_mtime, reverse=True):
            data = self._read(path.name)
            extra = data.get("extra") if data else None
            if isinstance(extra, dict) and extra.get("race_pace"):
                yield extra["race_pace"]

    def write_index(self, key: Key, entries: Dict[str, dict], extra: Optional[dict] = None) -> None:
        self._write(f"index_{key.file}.json", {"format": FORMAT, "sources": entries, "extra": extra or {}})

    def tidy(self) -> None:
        """Other accounts' laps go, and of this one's the ones not used for longest."""
        for other in self.root.iterdir() if self.root.is_dir() else ():
            if other != self.folder and other.is_dir():
                shutil.rmtree(other, ignore_errors=True)
        laps = sorted(self.folder.glob("lap_*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        for path in laps[KEEP_LAPS:]:
            path.unlink(missing_ok=True)


LOADING, READY = "loading", "ready"
EXTRA = ("track_limits", "goal", "race_pace")                     # of GET /overlays/references, besides the laps


@dataclass(frozen=True)
class Loaded:
    """What is known for one track and car. `references`: source -> Reference (settings.SOURCES)."""
    key: Optional[Key] = None
    references: Dict[str, Reference] = field(default_factory=dict)
    state: str = LOADING
    extra: dict = field(default_factory=dict)    # EXTRA: what else the answer holds


def _get(url: str, token: str, params: dict):
    import requests

    return requests.get(url, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT_S)


def read_config():
    return config_module._from_env() or config_module._from_file()


class ReferenceLoader:
    """load() is called by the drawing loop and never waits; `loaded` is replaced as a whole when something is there."""

    def __init__(self, read_config: Callable = read_config, get: Callable = _get, clock: Callable[[], float] = time.monotonic):
        self.loaded = Loaded()
        self._read_config, self._get, self._clock = read_config, get, clock
        self._thread: Optional[threading.Thread] = None
        self._serial: Optional[int] = None
        self._wanted: Optional[tuple] = None
        self._asked = -math.inf
        self._lock = threading.Lock()

    def load(self, context, in_the_pits: bool = False) -> None:
        """`context`: shared.CONTEXT_FIELDS. Asks at the start of a session, and again in the pits after AGAIN_AFTER_S."""
        new = context.serial != self._serial
        if not new and not (in_the_pits and self._clock() - self._asked >= AGAIN_AFTER_S):
            return
        self._serial, self._asked = context.serial, self._clock()
        key = Key.of(context)
        if key != self.loaded.key:
            self.loaded = Loaded(key)
        with self._lock:
            self._wanted = (key, float(context.track_length))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="references", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            with self._lock:
                wanted, self._wanted = self._wanted, None
                if wanted is None:
                    self._thread = None
                    return
            try:
                self.work(*wanted)
            except Exception:  # noqa: BLE001 — without a reference the overlays say so
                logger.exception("The reference laps could not be loaded")
                same = self.loaded.key == wanted[0]
                self._tell(wanted[0], self.loaded.references if same else {}, extra=self.loaded.extra if same else {})

    def _tell(self, key: Key, references: Dict[str, Reference], state: str = READY, extra: Optional[dict] = None) -> None:
        if self.loaded.key == key:                       # else: another session began meanwhile
            self.loaded = Loaded(key, references, state, extra or {})

    def work(self, key: Key, track_length: float) -> None:
        config = self._read_config()
        if config is None or not key.track_name:
            self._tell(key, {})
            return
        store = Store.for_config(config)
        built: Dict[int, Reference] = {}

        def usable(entries: Dict[str, dict]) -> Dict[str, Reference]:
            out = {}
            for source, entry in entries.items():
                lap_id = entry.get("lap_id")
                if lap_id not in built:
                    stored = store.lap(lap_id) if isinstance(lap_id, int) else None
                    if stored is None:
                        continue
                    try:
                        built[lap_id] = replace(build(stored, track_length), corners=corners_module.parse(entry.get("corners")))
                    except Unusable as exc:
                        logger.info("Lap %s cannot be used as a reference: %s", lap_id, exc)
                        continue
                out[source] = built[lap_id]
            return out

        kept, extra = usable(store.index(key)), store.kept_extra(key)
        if kept or extra:
            self._tell(key, kept, LOADING, extra)        # at once; the server may know newer ones
        answer = self._ask(config, key)
        if answer is None:                               # not reachable: what was kept last time
            self._tell(key, kept, extra=extra)
            return
        entries, extra = answer
        for entry in {entry["lap_id"]: entry for entry in entries.values()}.values():
            known = store.lap(entry["lap_id"])
            if known is None or known.get("lap_time") != entry.get("lap_time"):
                self._fetch(config, store, entry)
        store.write_index(key, entries, extra)           # a source the server does not name any more is gone here, too
        store.tidy()
        self._tell(key, usable(entries), extra=extra)
        logger.info("Reference laps: %s", ", ".join(f"{source} lap {entry['lap_id']}" for source, entry in entries.items()) or "none")

    def _ask(self, config, key: Key) -> Optional[tuple]:
        """(the sources that have a lap, EXTRA), or None when the server did not answer the question."""
        from client.api_paths import url_for

        import requests

        try:
            answer = self._get(url_for(config.api_url, "/api/v1/overlays/references"), config.auth_token,
                               {"track_name": key.track_name, "car_name": key.car_name, "veh_file": key.veh_file, "vehicle_model": key.vehicle_model,
                                "vehicle_class": key.vehicle_class})
            if answer.status_code in (401, 403):         # this account may not see laps any more
                return {}, {}
            if answer.status_code != 200:                # 404: a server before 1.1
                logger.info("Reference laps: the server answered %s", answer.status_code)
                return None
            body = answer.json()
            entries = {source: entry for source, entry in body["references"].items() if isinstance(entry, dict) and isinstance(entry.get("lap_id"), int)}
            return entries, {name: body[name] for name in EXTRA if body.get(name)}
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.info("Reference laps: the server cannot be asked (%s)", type(exc).__name__)
            return None

    def _fetch(self, config, store: Store, entry: dict) -> None:
        from client.api_paths import url_for

        import requests

        try:
            answer = self._get(url_for(config.api_url, "/api/v1/analysis/compare"), config.auth_token,
                               {"lap_a": entry["lap_id"], "channels": ",".join(CHANNELS), "step": STEP_M, "max_points": MAX_POINTS})
            if answer.status_code == 200:
                store.keep(compact(answer.json(), entry))
            else:
                logger.info("Lap %s: the server answered %s", entry["lap_id"], answer.status_code)
        except (requests.RequestException, OSError, ValueError) as exc:
            logger.info("Lap %s could not be fetched (%s)", entry["lap_id"], exc if isinstance(exc, Unusable) else type(exc).__name__)
