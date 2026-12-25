"""own_best.py — the driver's own best lap and sectors on this PC, for the "Last lap" card.

Source: the small JSON files next to every recorded lap (recorder.py). They stay on disk after the upload
and after the telemetry file was cleaned up, so nothing has to be asked from the server. Compared is only
what belongs together: same track, same car model, same class; only laps LMU let count and the server counts, too.
A lap that is not uploaded yet counts for now (without a server there is no better answer) and is dropped when the
server's answer says otherwise; only one whose time LMU never confirmed waits for that answer. Where there is nothing to compare with, the answer is None — the window then shows no gap
instead of a wrong one.

Runs on the saver thread (client/main.py lap_saved), never on the 60 Hz telemetry loop. The folder of a
track is read once per track and car; after that each new lap is added in memory.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .recorder import _slugify

logger = logging.getLogger("garage16.own_best")


@dataclass(frozen=True)
class Best:
    lap_time: Optional[float] = None
    sectors: Tuple[Optional[float], Optional[float], Optional[float]] = (None, None, None)


@dataclass(frozen=True)
class Comparison:
    """A finished lap against the laps before it. None = nothing to compare with."""
    best_time: Optional[float] = None                                  # the best BEFORE this lap
    delta: Optional[float] = None                                      # this lap minus best_time
    sector_deltas: Tuple[Optional[float], ...] = (None, None, None)


def clean_sectors(values) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Three sector times, or None for each one LMU did not give (it writes 0)."""
    out: List[Optional[float]] = []
    for i in range(3):
        value = values[i] if isinstance(values, (list, tuple)) and i < len(values) else None
        usable = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 36000
        out.append(float(value) if usable else None)
    return out[0], out[1], out[2]


def _car_key(vehicle_model, car_model, car_name, car_class) -> Tuple[str, str]:
    return (str(vehicle_model or car_model or car_name or "").strip(), str(car_class or "").strip())


def _faster(a: Optional[float], b: Optional[float]) -> Optional[float]:
    return b if a is None else a if b is None else min(a, b)


def _gap(time: Optional[float], reference: Optional[float]) -> Optional[float]:
    """The difference of the two times as they are SHOWN (milliseconds), so the numbers on screen add up."""
    return None if time is None or reference is None else round(round(time, 3) - round(reference, 3), 3)


def _unconfirmed(report) -> bool:
    """LMU showed no new time after the lap (parser.py): the server holds it, the time may be another lap's."""
    late = report.get("late") if isinstance(report, dict) else None
    return bool(isinstance(late, dict) and late.get("complete") and report.get("lap_time_unconfirmed"))


def _counts(meta: dict) -> bool:
    if meta.get("is_valid") is not True or meta.get("rejected") or meta.get("server_is_valid") is False:
        return False
    counts = meta.get("server_counts")                 # None: not uploaded yet, or by a client before 1.1
    return counts if isinstance(counts, bool) else not _unconfirmed(meta.get("lap_report"))


def _merge(best: Best, lap_time, sectors: Sequence[Optional[float]]) -> Best:
    usable = isinstance(lap_time, (int, float)) and not isinstance(lap_time, bool) and lap_time > 0
    s = [_faster(a, b) for a, b in zip(best.sectors, sectors)]
    return Best(_faster(best.lap_time, float(lap_time) if usable else None), (s[0], s[1], s[2]))


class OwnBests:
    def __init__(self, data_dir):
        self._data_dir = Path(data_dir)
        self._cache: Dict[tuple, Best] = {}
        self._keys: Dict[str, tuple] = {}              # lap file name -> its cache key (the saver and uploader threads share this)
        self._lock = threading.Lock()

    def compare(self, lap, meta_path: Optional[Path] = None) -> Comparison:
        """Compares a lap just saved (`meta_path`: its own JSON file, left out) with the earlier ones,
        then counts it in."""
        key = (lap.track_name, *_car_key(getattr(lap, "vehicle_model", ""), lap.car_model, lap.car_name, lap.car_class))
        with self._lock:
            best = self._cache.get(key)
            if best is None:
                best = self._scan(key, meta_path)
            sectors = clean_sectors(lap.sector_times)
            delta = _gap(lap.lap_time, best.lap_time) if lap.lap_time > 0 else None
            gaps = tuple(_gap(s, b) for s, b in zip(sectors, best.sectors))
            self._cache[key] = _merge(best, lap.lap_time, sectors) if lap.is_valid and not _unconfirmed(getattr(lap, "lap_report", None)) else best
            if meta_path is not None:
                self._keys[Path(meta_path).name] = key
        return Comparison(best_time=best.lap_time, delta=delta, sector_deltas=gaps)

    def forget(self, file_name: str) -> None:
        """What the server says about this lap changed (stored in the lap's file: recorder.py mark_uploaded,
        note_decision): drop what was remembered for its track and car, so the next lap is compared with a fresh best."""
        with self._lock:
            key = self._keys.pop(file_name, None)
            if key is not None:
                self._cache.pop(key, None)

    def _scan(self, key: tuple, skip: Optional[Path]) -> Best:
        best = Best()
        folder = self._data_dir / _slugify(key[0])
        for path in folder.glob("*/*.json"):
            if skip is not None and path.name == Path(skip).name:
                continue
            try:
                meta = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(meta, dict) or meta.get("track_name") != key[0]:
                continue
            if _car_key(meta.get("vehicle_model"), meta.get("car_model"), meta.get("car_name"), meta.get("car_class")) != key[1:]:
                continue
            self._keys[path.name] = key                     # also a lap that does not count: an admin may still let it
            if not _counts(meta):
                continue
            best = _merge(best, meta.get("lap_time"), clean_sectors(meta.get("sector_times")))
        return best
