"""
server/api/v1/my_laps.py — V1.1: a driver's own driven laps per class, track and car, and his reference laps.

Both are private to the signed-in driver. A reference lap is the lap he keeps as the one to compare with on one
track layout (the raw LMU track string) and car model (laps.car_model, else laps.car_name, as for goals). It can
be any lap he may open. Its `state` says whether it can still be used:

  ok            valid and official — the only state the overlays take (`usable`)
  not_official  valid, but it does not count (waiting for review, not scored, set aside)
  invalid       his own lap, invalid
  not_visible   another driver's lap that he may no longer open
  deleted       the lap is gone
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.core.database import get_db
from server.core.models import Driver, Lap, ReferenceLap
from server.core.rate_limit import rate_limit
from server.laps.official import is_official, is_visible, lap_figures

router = APIRouter(tags=["training"])

MAX_REFERENCES = 500
_limit = rate_limit("analysis", per_driver=True)


@router.get("/drivers/me/lap-counts")
def lap_counts(viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
               _rl: None = Depends(_limit)) -> dict:
    """Your uploaded laps per class, track and car in one query. valid + invalid + in_review + not_scored are
    all of them, counted as on the driver profile."""
    car = func.coalesce(Lap.car_model, Lap.car_name)
    rows = db.execute(
        select(Lap.car_class, Lap.track_name, car, func.count(Lap.id), *lap_figures())
        .where(Lap.driver_id == viewer.id)
        .group_by(Lap.car_class, Lap.track_name, car)
        .order_by(func.count(Lap.id).desc(), Lap.track_name, car)
    ).all()
    return {"rows": [
        {"car_class": cls, "track_name": track, "car_model": model, "valid": int(valid),
         "invalid": int(total - valid - review - not_scored), "in_review": int(review), "not_scored": int(not_scored)}
        for cls, track, model, total, valid, review, not_scored in rows
    ]}


# ------------------------------------------------------------------------------ reference laps

class ReferenceIn(BaseModel):
    lap_id: int = Field(ge=1)
    # the combination the reference is meant for; when given, the lap has to be of it
    track_name: Optional[str] = Field(default=None, max_length=200)
    car_model: Optional[str] = Field(default=None, max_length=120)


def _state(lap: Optional[Lap], viewer: Driver) -> str:
    if lap is None:
        return "deleted"
    own = lap.driver_id == viewer.id
    if not own and not is_visible(lap):
        return "not_visible"
    if not lap.is_valid:
        return "invalid"
    return "ok" if is_official(lap) else "not_official"


def _entry(row: ReferenceLap, lap: Optional[Lap], driver_name: Optional[str], viewer: Driver) -> dict:
    state = _state(lap, viewer)
    shown = lap if state not in ("deleted", "not_visible") else None   # nothing about a lap you may not open
    return {
        "track_name": row.track_name, "car_model": row.car_model, "state": state, "usable": state == "ok",
        "lap_id": shown.id if shown else None,
        "lap_time": shown.lap_time if shown else None,
        "car_class": shown.car_class if shown else None,
        "driver_id": shown.driver_id if shown else None,
        "driver_name": driver_name if shown else None,
        "own": shown.driver_id == viewer.id if shown else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _entries(db: Session, viewer: Driver, track_name: Optional[str], car_model: Optional[str]) -> list:
    query = (select(ReferenceLap, Lap, Driver.display_name)
             .outerjoin(Lap, Lap.id == ReferenceLap.lap_id)
             .outerjoin(Driver, Driver.id == Lap.driver_id)
             .where(ReferenceLap.driver_id == viewer.id)
             .order_by(ReferenceLap.track_name, ReferenceLap.car_model))
    if track_name:
        query = query.where(ReferenceLap.track_name == track_name)
    if car_model:
        query = query.where(ReferenceLap.car_model == car_model)
    return [_entry(row, lap, name, viewer) for row, lap, name in db.execute(query).all()]


@router.get("/reference-laps")
def get_reference_laps(track_name: Optional[str] = Query(default=None, max_length=200),
                       car_model: Optional[str] = Query(default=None, max_length=120),
                       viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
                       _rl: None = Depends(_limit)) -> dict:
    """Your reference laps, optionally only for one track and/or car model."""
    return {"reference_laps": _entries(db, viewer, track_name, car_model)}


@router.put("/reference-laps")
def put_reference_lap(body: ReferenceIn, viewer: Driver = Depends(get_current_driver),
                      db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    """Keeps this lap as your reference for its track and car model (replaces the one there)."""
    lap = db.get(Lap, body.lap_id)
    # a lap you may not open answers like one that does not exist
    if lap is None or (lap.driver_id != viewer.id and not is_visible(lap)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {body.lap_id} not found.")
    car = lap.car_model or lap.car_name
    if (body.track_name and body.track_name != lap.track_name) or (body.car_model and body.car_model != car):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This lap was not driven on that track with that car.")
    mine = db.query(ReferenceLap).filter(ReferenceLap.driver_id == viewer.id)
    row = mine.filter(ReferenceLap.track_name == lap.track_name, ReferenceLap.car_model == car).one_or_none()
    if row is None:
        if mine.count() >= MAX_REFERENCES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "You have too many reference laps. Remove one first.")
        row = ReferenceLap(driver_id=viewer.id, track_name=lap.track_name, car_model=car)
        db.add(row)
    row.lap_id = lap.id
    try:
        db.commit()
    except IntegrityError:   # the same save twice at once
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Saved at the same time somewhere else — please try again.")
    return _entries(db, viewer, lap.track_name, car)[0]


@router.delete("/reference-laps", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference_lap(track_name: str = Query(min_length=1, max_length=200),
                         car_model: str = Query(min_length=1, max_length=120),
                         viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
                         _rl: None = Depends(_limit)) -> Response:
    db.query(ReferenceLap).filter(ReferenceLap.driver_id == viewer.id, ReferenceLap.track_name == track_name,
                                  ReferenceLap.car_model == car_model).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
