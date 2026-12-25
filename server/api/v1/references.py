"""server/api/v1/references.py — V1.1: reference lap times from outside (server/references/ohne_speed.py).

Public like the leaderboards, always with source, link, patch and date. A reference is never a record.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, StringConstraints
from sqlalchemy.orm import Session

from server.catalog.catalog import canonical_class, class_sort_key
from server.core.database import get_db
from server.references import ohne_speed

router = APIRouter(prefix="/public", tags=["references"])

TrackName = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class PaceStepOut(BaseModel):
    percent: int
    level: str          # Alien, Competitive, Good, Midpack, Tail-ender, Offline
    lap_time: float


class ReferenceOut(BaseModel):
    car_class: str
    track_label: str                # the track's name in the source
    hotlap: Optional[float]         # only for best laps; None: the source has none
    race_pace: List[PaceStepOut]    # only for the median of a stint
    calculated: bool                # True: worked out by the source, not driven
    patch: Optional[str]            # "1.4+"; None: the source names none
    as_of: Optional[date]           # the source's own date
    fetched_at: datetime


class ReferenceSourceOut(BaseModel):
    name: str
    url: str


class ReferenceTimesOut(BaseModel):
    track_name: str
    source: ReferenceSourceOut
    references: List[ReferenceOut]  # empty: nothing clearly assigned


class TrackReferencesOut(BaseModel):
    track_name: str
    references: List[ReferenceOut]


class ReferenceTimesOfTracksOut(BaseModel):
    source: ReferenceSourceOut
    tracks: List[TrackReferencesOut]    # every track asked for, once


def _source() -> ReferenceSourceOut:
    return ReferenceSourceOut(name=ohne_speed.SOURCE_NAME, url=ohne_speed.SOURCE_URL)


def _references(rows) -> List[ReferenceOut]:
    return [
        ReferenceOut(
            car_class=row.car_class, track_label=row.track_label, hotlap=row.hotlap, calculated=row.calculated,
            patch=row.patch, as_of=row.sheet_date, fetched_at=row.fetched_at,
            race_pace=[PaceStepOut(percent=p, level=ohne_speed.LEVELS[p], lap_time=t)
                       for p, t in zip(ohne_speed.PERCENTS, row.pace)],
        )
        for row in sorted(rows, key=lambda r: class_sort_key(r.car_class))
    ]


@router.get("/reference-times", response_model=ReferenceTimesOut)
def reference_times(track_name: str = Query(min_length=1, max_length=200),
                    car_class: Optional[str] = Query(None, max_length=64),
                    db: Session = Depends(get_db)) -> ReferenceTimesOut:
    """The references of one track (LMU's track string, layout included), one per class; `car_class` for one only."""
    rows = ohne_speed.references(db, track_name, canonical_class(car_class))
    return ReferenceTimesOut(track_name=track_name, source=_source(), references=_references(rows))


@router.get("/reference-times/tracks", response_model=ReferenceTimesOfTracksOut)
def reference_times_of_tracks(track_name: List[TrackName] = Query(min_length=1, max_length=50),
                              db: Session = Depends(get_db)) -> ReferenceTimesOfTracksOut:
    """The same for several tracks at once (`track_name` repeated, at most 50): the dashboard shows all of a driver's tracks."""
    found = ohne_speed.references_by_track(db, track_name)
    return ReferenceTimesOfTracksOut(
        source=_source(), tracks=[TrackReferencesOut(track_name=raw, references=_references(rows)) for raw, rows in found.items()])
