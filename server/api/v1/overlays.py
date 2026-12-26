"""
server/api/v1/overlays.py — V1.1: which laps the desktop client's overlays compare with.

The client knows a car only by LMU's own texts; which car model that is, is decided here, as for an uploaded lap
(server/catalog/car_identity.py). One request at the start of a session answers all four sources, each with the fastest
lap (or the driver's own reference lap) of this track layout and car model:

  my_best        your fastest lap            my_reference   the reference lap you keep (my_laps.py)
  team_best      your teams' fastest lap     garage16_best  the fastest lap on Garage16

Only official laps with a readable telemetry file: an invalid, held, not scored or quarantined lap is never one of them.
The telemetry itself comes from GET /analysis/compare?lap_a=…, so the overlays compare with exactly the numbers the
LapTime Analyzer draws, and who may open the lap is checked there again.

Besides the laps, the same answer holds what else the overlays show while driving, so nothing is asked then: each lap's
corners, the places where the caller has lost laps to the track limits, his lap-time goal for track and car, and the race pace of Ohne Speed for track and class.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from server.analysis import corner_list
from server.accounts.auth import get_current_driver
from server.analysis.analysis_reference import LapContext, resolve_reference
from server.analysis.corners import corner_analysis
from server.analysis.telemetry_analysis import AnalysisError, LapSeries, channel_values, load_lap
from server.analysis.training_history import read_goal
from server.api.v1.analysis import _analysable, _telemetry_file
from server.catalog import car_identity
from server.catalog.catalog import canonical_class
from server.core.database import get_db
from server.core.models import Driver, Lap, ReferenceLap
from server.core.rate_limit import rate_limit
from server.laps.official import is_official
from server.references import ohne_speed

router = APIRouter(tags=["overlays"])

SOURCES = {"my_best": "my_best", "team_best": "team_best", "garage16_best": "wr"}     # source -> kind of resolve_reference
NO_REFERENCE, NOT_USABLE = "no_reference", "not_usable"


def _kept_reference(db: Session, viewer: Driver, context: LapContext) -> tuple:
    row = db.execute(select(ReferenceLap).where(
        ReferenceLap.driver_id == viewer.id, ReferenceLap.track_name == context.track_name,
        ReferenceLap.car_model == (context.car_model or context.car_name))).scalar_one_or_none()
    if row is None:
        return None, NO_REFERENCE
    lap = db.get(Lap, row.lap_id) if row.lap_id is not None else None
    # an official lap is valid and not quarantined: every signed-in driver may open it
    if lap is None or not is_official(lap) or not _analysable(lap):
        return None, NOT_USABLE
    return lap, None


def corners_of(series: LapSeries, known: Optional[list] = None) -> list:
    """A lap's corners for the overlays, found as the lap analysis finds them (server/analysis/corners.py)."""
    gear = channel_values(series, "gear") if "gear" in series.raw else None
    out = []
    for corner in corner_analysis(series, series, known=known):
        own = corner["a"]
        at = min(int(np.searchsorted(series.dist, own["apex"])), len(series.dist) - 1)
        engaged = None if gear is None or not np.isfinite(gear[at]) else int(round(float(gear[at])))
        out.append({"n": corner["n"], "apex": own["apex"], "brake": own["brake"], "speed": own["min"], "gear": engaged})
    return out


def _corners(lap: Lap, known: Optional[list] = None) -> list:
    try:
        return corners_of(load_lap(_telemetry_file(lap), ["speed", "brake", "throttle", "gear"]), known)
    except AnalysisError:
        return []


# the driver's own laps that were lost to the track limits, and where
LOST_LAPS_MAX = 300
SAME_PLACE_M = 100.0
MARKS = ("game_invalidated", "track_limits_points")                 # LMU reports these 2–5 s after the car is back
LEFT_TRACK = ("four_wheels_off", "edge_exceeded")
LIMITS = MARKS + LEFT_TRACK + ("game_time_not_counted", "game_lap_not_counted", "late_track_limits", "wheels_off")
BEFORE_MARK_S = 10.0


def _place_of(validation: dict, moderated: bool) -> Optional[tuple]:
    """(metre, exact) where this lap was lost, or None: not for the track limits, or nobody knows where.

    exact: the lap file shows the car off the track there. Otherwise the metre is where LMU reported it, which is later."""
    findings = [f for f in (validation or {}).get("findings") or [] if isinstance(f, dict)]
    codes = {f.get("code") for f in findings}
    lost = any(f.get("severity") == "invalid" and f.get("code") in LIMITS for f in findings) or (moderated and codes & set(LIMITS))
    if not lost or "pit_lane" in codes:
        return None
    placed = [f for f in findings if isinstance(f.get("at"), (int, float))]
    off = [f for f in placed if f.get("code") in LEFT_TRACK + ("wheels_off",) and isinstance(f.get("t"), (int, float))]
    mark = next((f for f in placed if f.get("code") in MARKS), None)
    if mark is not None:
        before = [f for f in off if isinstance(mark.get("t"), (int, float)) and 0.0 <= mark["t"] - f["t"] <= BEFORE_MARK_S]
        return (float(before[-1]["at"]), True) if before else (float(mark["at"]), False)
    far = [f for f in off if f["code"] in LEFT_TRACK]                  # two wheels on a kerb alone say nothing
    return (float(far[0]["at"]), True) if far else None


def _lost_places(db: Session, viewer: Driver, track_name: str) -> list:
    """[{"at", "exact", "laps"}] for this track layout, from the caller's own laps (any car)."""
    rows = db.execute(select(Lap.validation, Lap.review_status).where(
        Lap.driver_id == viewer.id, Lap.track_name == track_name, or_(Lap.is_valid.is_(False), Lap.review_status == "invalidated"))
        .order_by(Lap.id.desc()).limit(LOST_LAPS_MAX)).all()
    places: list = []
    for validation, review in rows:
        found = _place_of(validation if isinstance(validation, dict) else {}, review == "invalidated")
        if found is None:
            continue
        at, exact = found
        same = next((p for p in places if abs(p["at"] - at) <= SAME_PLACE_M), None)
        if same is None:
            places.append({"at": round(at, 1), "exact": exact, "laps": 1})
        else:
            same["laps"] += 1
            if exact and not same["exact"]:
                same.update(at=round(at, 1), exact=True)
    return sorted(places, key=lambda p: p["at"])


def _race_pace(db: Session, track_name: str, vehicle_class: Optional[str]) -> Optional[dict]:
    """Ohne Speed's race pace for this layout and class (8 times for 100 to 107 %), with its patch and date."""
    car_class = canonical_class(vehicle_class)
    rows = ohne_speed.references(db, track_name, car_class) if car_class else []
    if len(rows) != 1 or len(rows[0].pace or []) != len(ohne_speed.PERCENTS) or any(step is None for step in rows[0].pace):
        return None
    row = rows[0]
    return {"steps": list(row.pace), "patch": row.patch, "as_of": row.sheet_date.isoformat() if row.sheet_date else None,
            "calculated": bool(row.calculated), "url": ohne_speed.SOURCE_URL}


@router.get("/overlays/references")
def overlay_references(
    track_name: str = Query(min_length=1, max_length=200),
    car_name: str = Query(default="", max_length=120, description="LMU's vehicle name"),
    veh_file: Optional[str] = Query(default=None, max_length=100, description="LMU's veh_filename, as in the upload's car_model"),
    vehicle_model: Optional[str] = Query(default=None, max_length=100, description="LMU's model name, as in the upload"),
    vehicle_class: Optional[str] = Query(default=None, max_length=64, description="LMU's vehicle class"),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """The laps the overlays may compare with on this track in this car. A source without one is null, `reasons` says why."""
    car = car_identity.resolve(vehicle_model, veh_file, lambda key: car_identity.lookup_alias(db, key)).key
    context = LapContext(track_name, car, car_name, None)
    laps, reasons = {}, {}
    for source, kind in SOURCES.items():
        result = resolve_reference(db, viewer, kind, context, analysable=_analysable)
        laps[source], reasons[source] = result.lap, result.reason
    laps["my_reference"], reasons["my_reference"] = _kept_reference(db, viewer, context)

    known = corner_list.known(db, track_name)
    found: dict = {}                                   # lap id -> its corners, once

    def entry(lap: Optional[Lap]) -> Optional[dict]:
        if lap is None:
            return None
        if lap.id not in found:
            found[lap.id] = _corners(lap, known)
        owner = db.get(Driver, lap.driver_id)
        return {"lap_id": lap.id, "lap_time": lap.lap_time, "own": lap.driver_id == viewer.id,
                "driver_name": owner.display_name if owner else None, "corners": found[lap.id]}

    goal = read_goal(db, viewer.id, track_name, car or car_name)
    return {"track_name": track_name, "car_model": car, "goal": None if goal is None else {"target_time": goal.target_time},
            "references": {source: entry(lap) for source, lap in laps.items()},
            "reasons": {source: reason for source, reason in reasons.items() if reason},
            "track_limits": _lost_places(db, viewer, track_name), "race_pace": _race_pace(db, track_name, vehicle_class)}
