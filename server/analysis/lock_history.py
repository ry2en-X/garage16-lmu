"""
lock_history.py — where a wheel locked under braking, per lap, and how often at the same spot (V1.0.6).

A lock-up in ONE lap is a driving matter (press the brake a little less hard). Only when the same wheel locks
at the same spot in several of the last laps is it worth suggesting a brake-balance change. For that the server
keeps the lock-up spots of every lap (laps.lock_spots, migration 0025) and counts, for the lock-ups of the lap
under analysis, in how many of the last laps the same wheel locked at the same place.

  spots_for_file   the spots of one lap, measured from its file (the same measurement as the events view)
  history_for      the window of the last WINDOW laps (same driver, track and car, values computed) and the
                   count per lock-up of the lap — None when the lap's own spots are not computed yet

laps.lock_spots: NULL = not computed (older laps until the figures refresh has been through them, a file
without wheel-slip channels), [] = computed, nothing locked. A lap with NULL is not part of any window:
"not computed" must never count as "did not lock".
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from server.core.models import Lap

logger = logging.getLogger("garage16.lock_history")

WINDOW = 5          # "of your last 5 laps" ...
MIN_LAPS = 3        # ... at least 3 of them
SPOT_M = 60.0       # two lock-ups of one wheel are "the same spot" when their middles are at most this far apart


def spots_for_file(path: Path) -> Optional[List[dict]]:
    """The lock-up spots measured from the lap's file, None when they cannot be measured (no wheel-slip
    channels, an unreadable file). Never raises: the spots are a convenience, never a reason to fail an upload."""
    from server.analysis.distribution import WHEEL_EVENT_CHANNELS
    from server.analysis.telemetry_analysis import load_lap

    return _measured(lambda: load_lap(Path(path), list(WHEEL_EVENT_CHANNELS)), Path(path).name)


def spot_columns() -> List[str]:
    """What spots_of_columns() needs of a lap file."""
    from server.analysis.distribution import WHEEL_EVENT_CHANNELS
    from server.analysis.telemetry_analysis import CALIBRATION_COLUMNS
    from server.analysis.telemetry_channels import required_raw_columns

    return [*CALIBRATION_COLUMNS, *required_raw_columns(list(WHEEL_EVENT_CHANNELS))]


def spots_of_columns(columns: dict, name: str = "") -> Optional[List[dict]]:
    """The same from columns the upload has read already."""
    from server.analysis.telemetry_analysis import series_of

    return _measured(lambda: series_of({key: columns[key] for key in dict.fromkeys(spot_columns()) if key in columns}, set(columns)), name)


def _measured(load, name: str) -> Optional[List[dict]]:
    from server.analysis.distribution import lock_spots
    from server.analysis.telemetry_analysis import AnalysisError

    try:
        return lock_spots(load())
    except AnalysisError:
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Lock-up spots of %s could not be measured: %s", name, exc)
        return None


def _middle(spot: dict) -> Optional[float]:
    at, until = spot.get("at"), spot.get("until", spot.get("at"))
    if not isinstance(at, (int, float)) or not isinstance(until, (int, float)):
        return None
    return (float(at) + float(until)) / 2.0


def same_spot(a: dict, b: dict) -> bool:
    """The same wheel, and the middles of the two lock-ups at most SPOT_M apart."""
    if a.get("wheel") != b.get("wheel"):
        return False
    ma, mb = _middle(a), _middle(b)
    return ma is not None and mb is not None and abs(ma - mb) <= SPOT_M


def _same_car(lap: Lap):
    if lap.car_model:
        return Lap.car_model == lap.car_model
    return and_(Lap.car_model.is_(None), Lap.car_name == lap.car_name)


def history_for(db: Session, lap: Lap) -> Optional[dict]:
    """{"laps": n, "of": WINDOW, "min": MIN_LAPS, "events": [{"wheel", "at", "count"}]}: the lap and the (up to)
    WINDOW - 1 laps before it of the same driver, track and car whose spots are computed; `events` has one
    entry per lock-up of `lap` with the number of window laps (the lap itself included) in which the same
    wheel locked at the same spot. None when the lap's own spots are not computed — the hint then stays the
    cautious driving hint."""
    mine = lap.lock_spots
    if not isinstance(mine, list):
        return None
    before = (db.query(Lap.lock_spots)
              .filter(Lap.driver_id == lap.driver_id, Lap.track_name == lap.track_name, _same_car(lap),
                      Lap.id != lap.id, Lap.lock_spots.is_not(None),
                      or_(Lap.recorded_at < lap.recorded_at,
                          and_(Lap.recorded_at == lap.recorded_at, Lap.id < lap.id)))
              .order_by(Lap.recorded_at.desc(), Lap.id.desc()).limit(WINDOW - 1).all())
    others = [spots for (spots,) in before if isinstance(spots, list)]
    events = []
    for spot in mine:
        if not isinstance(spot, dict) or _middle(spot) is None:
            continue
        count = 1 + sum(1 for spots in others if any(isinstance(s, dict) and same_spot(spot, s) for s in spots))
        events.append({"wheel": spot.get("wheel"), "at": spot.get("at"), "count": count})
    return {"laps": 1 + len(others), "of": WINDOW, "min": MIN_LAPS, "events": events}
