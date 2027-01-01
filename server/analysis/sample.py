"""
sample.py — V1.2.1.1: the sample analysis. Two laps of one driver that everybody may open in the lap analysis without an
account. The head admin chooses them (Admin -> System); without a choice there is no sample.

A visitor is GUEST: a driver without an account who owns nothing. Of all endpoints only those of the lap analysis know him
(lap_viewer instead of get_current_driver), and _lap_for_viewer (server/analysis/lap_access.py) shows him these two laps and
nothing else. A lap that is deleted or no longer counts ends the sample by itself."""

from __future__ import annotations

import json
from typing import Optional, Tuple

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.accounts.sessions import SESSION_COOKIE_NAME
from server.core.database import get_db
from server.core.models import AppSetting, Driver, Lap
from server.laps.official import is_official

SETTING_KEY = "sample_laps"
GUEST_ID = 0                 # no driver has it: ids begin at 1


def guest() -> Driver:
    return Driver(id=GUEST_ID, display_name="")


def is_guest(viewer: Driver) -> bool:
    return viewer.id == GUEST_ID


def _chosen(db: Session) -> Tuple[int, ...]:
    row = db.get(AppSetting, SETTING_KEY)
    try:
        ids = json.loads(row.value) if row is not None else []
    except ValueError:
        return ()
    return tuple(ids) if isinstance(ids, list) and len(ids) == 2 and all(isinstance(i, int) for i in ids) else ()


def _fits(db: Session, ids: Tuple[int, ...]) -> Optional[str]:
    """Why these two laps cannot be the sample, None when they can."""
    laps = db.execute(select(Lap.id, Lap.driver_id, Lap.track_name, Lap.is_valid, Lap.review_status).where(Lap.id.in_(ids))).all()
    if len(set(ids)) != 2 or len(laps) != 2:
        return "Two different laps are needed."
    if not all(is_official(lap) for lap in laps):
        return "Both laps have to count."
    if len({lap.driver_id for lap in laps}) != 1:
        return "Both laps have to be from the same driver."
    return None if len({lap.track_name for lap in laps}) == 1 else "Both laps have to be from the same track."


def sample_laps(db: Session) -> Tuple[int, ...]:
    """(lap 1, lap 2), or () when there is no sample."""
    ids = _chosen(db)
    return ids if ids and _fits(db, ids) is None else ()


def set_sample(db: Session, ids: Tuple[int, ...]) -> Tuple[int, ...]:
    """Does not commit. () takes the sample away."""
    problem = _fits(db, ids) if ids else None
    if problem is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "sample", "message": problem})
    row = db.get(AppSetting, SETTING_KEY)
    if row is None:
        row = AppSetting(key=SETTING_KEY, value="[]")
        db.add(row)
    row.value = json.dumps(list(ids))
    return ids


def lap_viewer(request: Request, authorization: Optional[str] = Header(None),
               session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME), db: Session = Depends(get_db)) -> Driver:
    """Whoever is signed in, exactly as everywhere. Somebody who is not, or whose session has ended, is a guest while there is a
    sample: he gets a 401 as before for every lap that is not part of it."""
    try:
        return get_current_driver(request, authorization, session_cookie, db)
    except HTTPException as exc:
        if authorization or exc.status_code != status.HTTP_401_UNAUTHORIZED or not sample_laps(db):
            raise
    return guest()
