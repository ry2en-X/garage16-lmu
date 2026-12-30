"""store.py — two small files next to client_config.json, both written by the client only:

    strategy.json           the driver's race rules and the figures he typed in himself
    strategy_history.json   per track and car what was measured last: practice and races apart, because the virtual energy per
                            lap differed by a third between sessions on the same track (Monza 3.5 % and 4.75 %)

The overlay process reads both. An unreadable file counts as empty, an unusable value as not there."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, fields, replace
from typing import Dict, List, NamedTuple, Optional, Tuple

from client.overlays.settings import _folder, _read, _write
from client.strategy.calc import Use

RULES_FILE, HISTORY_FILE = "strategy.json", "strategy_history.json"
KEEP_COMBINATIONS, KEEP_STOPS = 60, 12
LOOK_AGAIN_S = 5.0


@dataclass(frozen=True)
class Rules:
    """What the driver typed in. None = the measured or standard value counts."""
    minutes: Optional[float] = 60.0
    laps: Optional[int] = None
    min_stops: int = 0
    max_stint_minutes: Optional[float] = None
    tyre_change: bool = False
    tyre_sets: Optional[int] = None
    refuelling: bool = True
    reserve: float = 0.3
    tyres_changed: int = 4
    least_stop: Optional[float] = None
    tyre_life: Optional[int] = None                 # typed in; None = worked out from the wear and `tread`
    # the figures of figures.py, overwritten for the car and track in `own_for`
    own: Dict[str, float] = field(default_factory=dict)
    own_for: str = ""
    tread: float = 20.0                             # % a tyre is driven down to


LIMITS = {"minutes": (1, 2880), "laps": (1, 5000), "min_stops": (0, 100), "max_stint_minutes": (1, 2880), "tyre_sets": (1, 100), "reserve": (0, 10),
          "least_stop": (0, 3600), "tyre_life": (1, 1000), "tyres_changed": (1, 4), "tread": (0, 95)}
OWN = {"lap_time": (10, 1200), "energy": (0.05, 100), "fuel": (0.05, 100), "tank": (1, 500), "lane": (0, 600), "tyre": (0, 60), "loss": (0, 10),
       "price": (0, 10), "refuel": (0.05, 50)}


def number(value, low: float, high: float) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        return None
    return value


def rules_of(data: dict) -> Rules:
    standard, out = Rules(), {}
    for name, (low, high) in LIMITS.items():
        value = number(data.get(name), low, high)
        if value is not None:
            out[name] = int(value) if name in ("laps", "min_stops", "tyre_sets", "tyre_life", "tyres_changed") else float(value)
        elif name in data and getattr(standard, name) is not None and data[name] is None and name == "minutes":
            out[name] = None
    for name in ("tyre_change", "refuelling"):
        if isinstance(data.get(name), bool):
            out[name] = data[name]
    own = data.get("own")
    out["own"] = {name: float(own[name]) for name, limits in OWN.items() if number(own.get(name), *limits) is not None} if isinstance(own, dict) else {}
    out["own_for"] = data["own_for"] if isinstance(data.get("own_for"), str) else ""
    rules = replace(standard, **out)
    return rules if rules.minutes or rules.laps else replace(rules, minutes=standard.minutes)


def load_rules() -> Rules:
    return rules_of(_read(RULES_FILE))


def save_rules(rules: Rules) -> None:
    _write(RULES_FILE, {item.name: getattr(rules, item.name) for item in fields(rules)})


# ---------------------------------------------------------------------- measured earlier

class KeptStop(NamedTuple):
    """V1.2.0 kept (litres, standing) only, and too few litres: those are not read any more."""
    litres: float
    standing: float
    energy: float                                    # %
    filling: float                                   # seconds
    tyres: int


STOP_LIMITS = ((0, 500), (0, 600), (0, 100.5), (0, 600), (0, 4))


@dataclass(frozen=True)
class Kept:
    """The history of one track and car."""
    race: Optional[Use] = None
    practice: Optional[Use] = None
    tank: Optional[float] = None
    lane: Optional[float] = None
    stops: Tuple["KeptStop", ...] = ()               # the newest last
    wear: Optional[Tuple[float, ...]] = None         # % of the tread per lap: FL, FR, RL, RR


def combination(track: str, car: str) -> str:
    return f"{track}|{car}"


def _use_of(data) -> Optional[Use]:
    if not isinstance(data, dict) or number(data.get("lap_time"), *OWN["lap_time"]) is None:
        return None
    return Use(float(data["lap_time"]), number(data.get("energy"), *OWN["energy"]), number(data.get("fuel"), *OWN["fuel"]))


def kept_of(data) -> Kept:
    if not isinstance(data, dict):
        return Kept()
    stops = data.get("stops") if isinstance(data.get("stops"), list) else []
    return Kept(_use_of(data.get("race")), _use_of(data.get("practice")), number(data.get("tank"), *OWN["tank"]), number(data.get("lane"), *OWN["lane"]),
                tuple(KeptStop(*map(float, stop[:4]), int(stop[4])) for stop in stops if isinstance(stop, list) and len(stop) == len(STOP_LIMITS)
                      and all(number(value, *limits) is not None for value, limits in zip(stop, STOP_LIMITS))), _wear_of(data.get("wear")))


def _wear_of(data) -> Optional[Tuple[float, ...]]:
    good = isinstance(data, list) and len(data) == 4 and all(number(value, 0, 50) is not None for value in data)
    return tuple(map(float, data)) if good and max(data) > 0 else None


def combinations() -> List[Tuple[str, str]]:
    """(track, car) of everything measured on this PC, the newest first."""
    found = [tuple(key.split("|", 1)) for key, entry in _read(HISTORY_FILE).items() if "|" in key and isinstance(entry, dict)]
    return found[::-1]


def load_kept(track: str, car: str) -> Kept:
    return kept_of(_read(HISTORY_FILE).get(combination(track, car)))


def keep(track: str, car: str, race: bool, use: Optional[Use], tank: Optional[float], lanes: List[float], stops: List[KeptStop],
         wear: Optional[Tuple[float, ...]] = None) -> None:
    """Writes what a session measured. `stops`, `lanes`: only those not written yet."""
    if not track or not car:
        return
    everything = _read(HISTORY_FILE)
    key = combination(track, car)
    entry = everything.pop(key, None)
    entry = entry if isinstance(entry, dict) else {}
    if use is not None:
        entry["race" if race else "practice"] = {"lap_time": round(use.lap_time, 3), "energy": use.energy and round(use.energy, 3), "fuel": use.fuel and round(use.fuel, 3)}
    if tank:
        entry["tank"] = round(tank, 1)
    if lanes:
        entry["lane"] = round(sorted(lanes)[len(lanes) // 2], 1)
    if stops:
        entry["stops"] = (list(entry["stops"]) if isinstance(entry.get("stops"), list) else [])
        entry["stops"] = (entry["stops"] + [[round(value, 1) for value in stop] for stop in stops])[-KEEP_STOPS:]
    if wear:
        entry["wear"] = [round(value, 3) for value in wear]
    entry["seen"] = int(time.time())
    everything[key] = entry                              # to the end: the oldest go first
    while len(everything) > KEEP_COMBINATIONS:
        everything.pop(next(iter(everything)))
    _write(HISTORY_FILE, everything)


class Files:
    """Both files for a reader that asks often: looked at again when they changed, at most every LOOK_AGAIN_S."""

    def __init__(self, clock=time.monotonic):
        self._clock, self._due, self._stamp, self._key = clock, -math.inf, None, None
        self.rules, self.kept = Rules(), Kept()

    def look(self, track: str, car: str) -> bool:
        """True when something is different from before."""
        key = (track, car)
        if key == self._key and self._clock() < self._due:
            return False
        self._due = self._clock() + LOOK_AGAIN_S
        stamp = []
        for name in (RULES_FILE, HISTORY_FILE):
            try:
                stamp.append((_folder() / name).stat().st_mtime_ns)
            except OSError:
                stamp.append(0)
        if key == self._key and stamp == self._stamp:
            return False
        self._key, self._stamp = key, stamp
        self.rules, self.kept = load_rules(), load_kept(track, car)
        return True
