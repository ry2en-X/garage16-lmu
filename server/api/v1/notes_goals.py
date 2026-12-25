"""
server/api/v1/notes_goals.py — V1.0.5 WP-G: the set-up diary (a note per session), lap-time goals,
and the training history of one track + car model.

Who may do what
  * set-up note: written, changed and deleted by the driver whose session it is, nobody else.
    Read by that driver and by drivers who share a team with them (the same circle as the Stint
    Analyzer's session lists); a team mate's note belongs to a session of valid laps only.
  * goals: private to the driver (read and write).
  * training history: your own sessions, or a team mate's (valid laps only, like everywhere);
    goal and own-only fields only for your own.

A session is what the Stint Analyzer calls one (server/analysis/lap_insights.group_sessions);
see server/analysis/training_history.py for how a note finds its session again.
"""

from __future__ import annotations

import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.analysis import training_history as th
from server.api.v1.stints import _check_driver, _teammate_ids
from server.core.database import get_db
from server.core.models import Driver, Lap, SessionNote, TrackGoal
from server.core.rate_limit import rate_limit
from server.laps.official import is_visible, official_filter

router = APIRouter(tags=["training"])

SETUP_NAME_MAX = 80
NOTE_TEXT_MAX = 2000
MAX_GOALS = 200
MIN_TARGET_S, MAX_TARGET_S = 15.0, 1800.0
SECTOR_SUM_TOLERANCE_S = 0.01
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_limit = rate_limit("analysis", per_driver=True)


def _clean(value: Optional[str], single_line: bool) -> Optional[str]:
    if value is None:
        return None
    value = _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))
    if single_line:
        value = " ".join(value.split())
    value = value.strip()
    return value or None


# ------------------------------------------------------------------------------ set-up notes

class NoteIn(BaseModel):
    lap_id: int = Field(ge=1)
    setup_name: Optional[str] = Field(default=None, max_length=SETUP_NAME_MAX)
    text: Optional[str] = Field(default=None, max_length=NOTE_TEXT_MAX)

    @field_validator("setup_name")
    @classmethod
    def _name(cls, value):
        return _clean(value, True)

    @field_validator("text")
    @classmethod
    def _text(cls, value):
        return _clean(value, False)


def _lap_session(db: Session, lap_id: int, viewer: Driver, *, write: bool):
    """(lap, rows, session) for the session this lap belongs to. Own laps: all of them. A team
    mate's: valid laps only, read access only. Anything else: 404 (same answer as 'no such lap')."""
    lap = db.get(Lap, lap_id)
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {lap_id} not found.")
    own = lap.driver_id == viewer.id
    if not own:
        if not is_visible(lap) or lap.driver_id not in _teammate_ids(db, viewer):
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {lap_id} not found.")
        if write:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the driver can change the note of a session.")
    rows = th.read_rows(db, lap.driver_id, lap.track_name)   # all laps: the session must not depend on the viewer
    session = th.session_of_lap(rows, lap.id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {lap_id} not found.")
    return lap, rows, session


def _note_answer(lap: Lap, session: dict, note: Optional[SessionNote], viewer: Driver) -> dict:
    return {"lap_id": lap.id, "own": lap.driver_id == viewer.id,
            "note": th.note_dict(note) if note else None,
            "limits": {"setup_name": SETUP_NAME_MAX, "text": NOTE_TEXT_MAX},
            "session": {"track_name": session["track_name"], "car_model": session["car_model"],
                        "session_type": session["session_type"], "started": session["started"],
                        "ended": session["ended"]}}


@router.get("/stints/session-note")
def get_session_note(lap_id: int = Query(ge=1), viewer: Driver = Depends(get_current_driver),
                     db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    """The set-up note of the session this lap belongs to (note: null when there is none)."""
    lap, _rows, session = _lap_session(db, lap_id, viewer, write=False)
    note = th.find_note(th.read_notes(db, lap.driver_id, lap.track_name), session)
    return _note_answer(lap, session, note, viewer)


def _commit_or_conflict(db: Session) -> None:
    """Two saves at once (double click, two tabs) both create the row: the second hits the unique
    constraint — a 409 the page can retry, not a 500 (review finding K6)."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Saved at the same time somewhere else — please try again.")


@router.put("/stints/session-note")
def put_session_note(body: NoteIn, viewer: Driver = Depends(get_current_driver),
                     db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    """Creates or replaces the note of the session this lap belongs to. Empty name and text = delete."""
    lap, _rows, session = _lap_session(db, body.lap_id, viewer, write=True)
    note = th.find_note(th.read_notes(db, viewer.id, lap.track_name), session)
    if not body.setup_name and not body.text:
        if note is not None:
            db.delete(note)
            db.commit()
        return _note_answer(lap, session, None, viewer)
    if note is None:
        note = SessionNote(driver_id=viewer.id, track_name=session["track_name"], car_model=session["car_model"],
                           session_type=session["session_type"], session_start=int(session["started"] or 0))
        db.add(note)
    note.setup_name, note.text = body.setup_name, body.text
    _commit_or_conflict(db)
    db.refresh(note)
    return _note_answer(lap, session, note, viewer)


@router.delete("/stints/session-note", status_code=status.HTTP_204_NO_CONTENT)
def delete_session_note(lap_id: int = Query(ge=1), viewer: Driver = Depends(get_current_driver),
                        db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> Response:
    lap, _rows, session = _lap_session(db, lap_id, viewer, write=True)
    note = th.find_note(th.read_notes(db, viewer.id, lap.track_name), session)
    if note is not None:
        db.delete(note)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------ goals

class GoalIn(BaseModel):
    track_name: str = Field(min_length=1, max_length=200)
    car_model: str = Field(min_length=1, max_length=100)
    target_time: Optional[float] = Field(default=None, gt=0, le=MAX_TARGET_S)
    sector_times: Optional[List[float]] = None

    @field_validator("sector_times")
    @classmethod
    def _sectors(cls, value):
        if value is None:
            return None
        if len(value) != 3 or any(not (0 < s < MAX_TARGET_S) for s in value):
            raise ValueError("sector_times needs three positive times.")
        return [round(float(s), 3) for s in value]


def _best_valid(db: Session, driver_id: int, track_name: str, car_model: str) -> Optional[float]:
    best = db.execute(select(func.min(Lap.lap_time)).where(
        Lap.driver_id == driver_id, Lap.track_name == track_name, official_filter(),
        func.coalesce(Lap.car_model, Lap.car_name) == car_model, Lap.lap_time > 0)).scalar()
    return round(float(best), 3) if best else None


def _goal_start(db: Session, goal: TrackGoal, best: Optional[float]) -> Optional[float]:
    """Where the progress bar starts: the best lap when the goal was set — or, for a goal set before the
    first lap, the first session's best: the same rule as the training history (review finding K4:
    /goals said 0 % where the history said 40 %). Read only in that rare case."""
    if goal.start_time is not None or best is None:
        return goal.start_time
    rows = th.read_rows(db, goal.driver_id, goal.track_name)
    return th.build_history(rows, goal.car_model, [], None)["summary"]["first_best"]


def _goal_answer(db: Session, goal: TrackGoal) -> dict:
    best = _best_valid(db, goal.driver_id, goal.track_name, goal.car_model)
    return {**th.goal_dict(goal), **th.goal_status(goal.target_time, goal.sector_times, best, _goal_start(db, goal, best), [])}


@router.get("/goals")
def list_goals(viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
               _rl: None = Depends(_limit)) -> dict:
    """Your goals, each with your current best on that combination and the progress (one query for
    the goals, one for the bests). Sector gaps: see /training/history."""
    goals = db.execute(select(TrackGoal).where(TrackGoal.driver_id == viewer.id)
                       .order_by(TrackGoal.updated_at.desc(), TrackGoal.id.desc())).scalars().all()
    bests = {}
    if goals:
        car = func.coalesce(Lap.car_model, Lap.car_name)
        rows = db.execute(select(Lap.track_name, car, func.min(Lap.lap_time)).where(
            Lap.driver_id == viewer.id, official_filter(), Lap.lap_time > 0,
            Lap.track_name.in_({g.track_name for g in goals})).group_by(Lap.track_name, car)).all()
        bests = {(t, c): round(float(m), 3) for t, c, m in rows}
    out = []
    for goal in goals:
        best = bests.get((goal.track_name, goal.car_model))
        out.append({**th.goal_dict(goal),
                    **th.goal_status(goal.target_time, goal.sector_times, best, _goal_start(db, goal, best), [])})
    return {"goals": out}


@router.put("/goals")
def put_goal(body: GoalIn, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
             _rl: None = Depends(_limit)) -> dict:
    """Sets the goal for a track and car model. Give the lap time, the three sector times, or both
    (their sum must then equal the lap time); with sectors only, the lap time is their sum."""
    target, sectors = body.target_time, body.sector_times
    if sectors is not None:
        total = round(sum(sectors), 3)
        if target is not None and abs(total - target) > SECTOR_SUM_TOLERANCE_S:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The sector times must add up to the lap time.")
        target = total
    if target is None or not (MIN_TARGET_S <= target <= MAX_TARGET_S):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"Give a lap time between {MIN_TARGET_S:g} and {MAX_TARGET_S:g} seconds.")
    goal = th.read_goal(db, viewer.id, body.track_name, body.car_model)
    if goal is None:
        if db.query(TrackGoal).filter(TrackGoal.driver_id == viewer.id).count() >= MAX_GOALS:
            raise HTTPException(status.HTTP_409_CONFLICT, f"At most {MAX_GOALS} goals.")
        goal = TrackGoal(driver_id=viewer.id, track_name=body.track_name, car_model=body.car_model)
        db.add(goal)
    goal.target_time, goal.sector_times = round(target, 3), sectors
    goal.start_time = _best_valid(db, viewer.id, body.track_name, body.car_model)   # the bar starts here
    _commit_or_conflict(db)
    db.refresh(goal)
    return _goal_answer(db, goal)


@router.delete("/goals", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(track_name: str = Query(min_length=1, max_length=200), car_model: str = Query(min_length=1, max_length=100),
                viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
                _rl: None = Depends(_limit)) -> Response:
    goal = th.read_goal(db, viewer.id, track_name, car_model)
    if goal is not None:
        db.delete(goal)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------ training history

@router.get("/training/history")
def training_history(
    track_name: str = Query(min_length=1, max_length=200),
    car_model: Optional[str] = Query(default=None, max_length=100),
    driver_id: Optional[int] = Query(default=None, ge=1),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(_limit),
) -> dict:
    """Every session of one track + car model, oldest first (see server/analysis/training_history.py),
    with the set-up notes, the goal (your own history only) and the car models driven on this
    track. Without car_model: the one with the most laps. One request, slim columns, no telemetry."""
    target = _check_driver(db, viewer, driver_id)
    own = target == viewer.id
    rows = th.read_rows(db, target, track_name, valid_only=not own)
    counts: dict = {}
    for row in rows:
        counts[row["car_model"]] = counts.get(row["car_model"], 0) + 1
    cars = [{"car_model": c, "laps": n} for c, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] or ""))]
    chosen = car_model or (cars[0]["car_model"] if cars else None)
    name = db.execute(select(Driver.display_name).where(Driver.id == target)).scalar()
    out = {"track_name": track_name, "driver": {"id": target, "name": name, "own": own}, "car_models": cars,
           "valid_laps_only": not own}
    if chosen is None or chosen not in counts:
        return {**out, "car_model": chosen, "sessions": [], "summary": {"sessions": 0, "laps": 0}, "goal": None}
    notes = th.read_notes(db, target, track_name)   # the viewer may read it: own or a team mate's
    goal = th.read_goal(db, viewer.id, track_name, chosen) if own else None
    return {**out, **th.build_history(rows, chosen, notes, goal)}
