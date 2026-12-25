"""server/laps/facets.py — V1.0.6 WP-3: what a driver has driven, in one small query.

The pickers of the LapTime Analyzer and the Stint Analyzer let the driver filter by track, car and
session type. Those choices must also offer tracks and cars that are not in the first block of the
list (older laps are loaded on demand), so they cannot be derived from the block itself: one
GROUP BY over the driver's laps (index ix_laps_driver_id) gives every combination with its lap count.
Another driver's laps count only when visible (valid, not quarantined), like everywhere else.
"""

from __future__ import annotations

from typing import List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.core.models import Lap
from server.laps.official import validity_filter, visible_filter


def lap_facets(db: Session, driver_id: int, own: bool, validity=None) -> List[dict]:
    """[{track_name, car_model, session_type, laps}] — one row per combination, sorted by track, car, type."""
    car = func.coalesce(Lap.car_model, Lap.car_name)
    stmt = select(Lap.track_name, car.label("car_model"), Lap.session_type, func.count(Lap.id).label("laps")).where(
        Lap.driver_id == driver_id, *validity_filter(validity))
    if not own:
        stmt = stmt.where(visible_filter())
    rows = db.execute(stmt.group_by(Lap.track_name, car, Lap.session_type).order_by(
        Lap.track_name, car, Lap.session_type)).all()
    return [{"track_name": r.track_name, "car_model": r.car_model, "session_type": r.session_type, "laps": int(r.laps)}
            for r in rows]
