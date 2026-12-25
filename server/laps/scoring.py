"""
scoring.py — which laps need an admin at all (V1.1, A3).

A lap that only left the track is worth an admin's time when it would be a best. Every other one gets
review_status "not_scored": stored and analysable, never official, never in the review queue.

"Would be a best" is ONE rule: no official lap of the same driver on the same track, in the same car model and
class, is ahead of it (lap time, then id, as on the leaderboards). The driver's own laps are enough: they are among
the laps of each of his teams and among all laps, so a lap that beats the team or everybody beats his own best too.
This is also why a team change or a deleted driver never turns somebody else's not_scored lap into a best.

Only OFFICIAL laps are compared (server/laps/official.py). A faster lap that still waits does not count: were the
slower one put aside because of it, it would be lost when the admin rejects the faster one.

Everything else that sends a lap to review (time, copy, car figures, data quality, a new driver's record, an admin's
own decision) is never touched here, however slow the lap is.

  settle      one lap that was just judged: queue or not_scored
  best_lost   a lap stopped being official — THE place for it: every path that takes a lap out calls it
              (admin review, admin invalidate, quarantine, revalidation), and not_scored laps that are a best now go to review
  requeue     the same for any scope (car models regrouped, revalidation)
  cleanup_*   the admin's button for laps that already wait; never run by the server itself
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional, Sequence

import sqlalchemy as sa
from sqlalchemy.orm import Session, aliased

from server.core.database import acquire_record_lock
from server.core.models import Driver, Lap
from server.core.request_context import current_request_id
from server.laps import track_limits
from server.laps.official import HELD, NOT_SCORED, official_filter
from server.ops import audit

OPEN_STATES = ("pending", HELD)

# "left the track". A penalty alone can have other causes, so it only counts next to one of these. short_distance is
# not here: a lap that is too short may also be a forged one.
LEFT_TRACK_CODES = frozenset({"four_wheels_off", "edge_exceeded", "track_limits_points", "late_track_limits"})
WITH_LEFT_TRACK_CODES = LEFT_TRACK_CODES | {"penalty_added"}

CLEANUP_MAX = 5000               # laps of one clean-up; the admin runs it again for the rest
CLEANUP_LISTED = 100             # laps the preview names


def lap_findings(lap) -> List[dict]:
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    return [f for f in (validation.get("findings") or []) + (validation.get("linked") or []) if isinstance(f, dict)]


def review_codes(lap) -> set:
    """The codes that send the lap to review (not "info")."""
    return {f.get("code") for f in lap_findings(lap) if f.get("severity") not in (None, track_limits.INFO)}


def only_left_track(lap) -> bool:
    """Nothing but track limits speaks against the lap."""
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    if validation.get("fair_play") or validation.get("review"):
        return False
    codes = review_codes(lap)
    return bool(codes & LEFT_TRACK_CODES) and codes <= WITH_LEFT_TRACK_CODES


# ---------------------------------------------------------------- the rule

def _ahead(other):
    """SQL: `other` is an official lap of the same driver, track, car model and class ahead of Lap."""
    same_car = sa.or_(sa.and_(Lap.car_model.is_not(None), other.car_model == Lap.car_model),        # as records.py
                      sa.and_(Lap.car_model.is_(None), other.car_model.is_(None), other.car_name == Lap.car_name))
    return sa.and_(official_filter(other), other.driver_id == Lap.driver_id, other.track_name == Lap.track_name, same_car,
                   other.car_class.is_not_distinct_from(Lap.car_class), other.id != Lap.id,
                   sa.or_(other.lap_time < Lap.lap_time, sa.and_(other.lap_time == Lap.lap_time, other.id < Lap.id)))


def _is_beaten():
    other = aliased(Lap)
    return sa.exists().where(_ahead(other)).correlate(Lap)


def would_be_best(db: Session, lap: Lap) -> bool:
    db.flush()
    return db.query(Lap.id).filter(Lap.id == lap.id, _is_beaten()).first() is None


# ---------------------------------------------------------------- one lap

def settle(db: Session, lap: Lap, *, actor: Optional[str] = None) -> None:
    """After a lap was judged: a waiting lap that only left the track and is no best becomes not_scored; a
    not_scored lap that a new check suspects of more goes to review. In the caller's transaction, under the record
    lock. `actor`: writes the audit event (the upload has its own)."""
    previous = lap.review_status
    if not lap.is_valid:
        return
    if previous in OPEN_STATES and only_left_track(lap) and not would_be_best(db, lap):
        lap.review_status = NOT_SCORED
    elif previous == NOT_SCORED and review_codes(lap) - WITH_LEFT_TRACK_CODES:
        lap.review_status = HELD
    else:
        return
    db.add(lap)
    db.flush()
    if actor:
        kind = "lap.not_scored" if lap.review_status == NOT_SCORED else "lap.requeued"
        audit.append(db, kind, actor=actor, lap_id=lap.id, driver_id=lap.driver_id, request_id=current_request_id(),
                     detail={"previous": previous, "codes": sorted(c for c in review_codes(lap) if c)})


# ---------------------------------------------------------------- a best is gone

def best_lost(db: Session, lap: Lap, reason: str, *, actor: str = "system") -> List[int]:
    """`lap` is no longer official (or never was: then nothing happens). Call it after the change, in the same
    transaction and before the audit event of the change (an upload takes the record lock first, then the log's). Returns the ids of the laps that now wait for an admin."""
    acquire_record_lock(db, lap.track_name, lap.car_model or lap.car_name)
    return requeue(db, reason, driver_id=lap.driver_id, track_name=lap.track_name, cause=lap.id, actor=actor)


def requeue(db: Session, reason: str, *, driver_id: Optional[int] = None, track_name: Optional[str] = None,
            cause: Optional[int] = None, actor: str = "system") -> List[int]:
    """not_scored laps that would be a best now → "held", each with an audit event."""
    db.flush()
    query = db.query(Lap).filter(Lap.review_status == NOT_SCORED, Lap.is_valid.is_(True), ~_is_beaten())
    if driver_id is not None:
        query = query.filter(Lap.driver_id == driver_id)
    if track_name is not None:
        query = query.filter(Lap.track_name == track_name)
    laps = query.order_by(Lap.id).with_for_update().populate_existing().all()
    for lap in laps:
        lap.review_status = HELD
        db.add(lap)
    db.flush()
    for lap in laps:
        audit.append(db, "lap.requeued", actor=actor, lap_id=lap.id, driver_id=lap.driver_id, request_id=current_request_id(),
                     detail={"reason": reason, "because_of_lap": cause, "previous": NOT_SCORED})
    return [lap.id for lap in laps]


# ---------------------------------------------------------------- the admin's clean-up

def _cleanup_laps(db: Session, lap_ids: Optional[Sequence[int]] = None) -> List[Lap]:
    query = db.query(Lap).filter(Lap.review_status.in_(OPEN_STATES), Lap.is_valid.is_(True), _is_beaten())
    if lap_ids is not None:
        query = query.filter(Lap.id.in_(lap_ids))
    return [lap for lap in query.order_by(Lap.id).populate_existing().all() if only_left_track(lap)]


def _best_time(db: Session, lap: Lap) -> Optional[float]:
    other = aliased(Lap)
    return db.query(sa.func.min(other.lap_time)).select_from(Lap).join(other, _ahead(other)).filter(Lap.id == lap.id).scalar()


def cleanup_preview(db: Session) -> dict:
    """What the button would do; changes nothing. `lap_ids` is what the admin then confirms."""
    waiting = db.query(sa.func.count(Lap.id)).filter(Lap.review_status.in_(OPEN_STATES)).scalar() or 0
    found = _cleanup_laps(db)
    laps = found[:CLEANUP_MAX]
    listed = laps[:CLEANUP_LISTED]
    names = dict(db.query(Driver.id, Driver.display_name).filter(Driver.id.in_({l.driver_id for l in listed})).all()) if listed else {}
    return {"waiting": waiting, "count": len(found), "counting_now": sum(1 for l in laps if l.review_status == "pending"),
            "lap_ids": [l.id for l in laps],
            "laps": [{"id": l.id, "driver_name": names.get(l.driver_id), "track_name": l.track_name,
                      "car_model": l.car_model or l.car_name, "car_class": l.car_class, "lap_time": l.lap_time,
                      "best_time": _best_time(db, l), "review_status": l.review_status} for l in listed]}


def cleanup_apply(db: Session, lap_ids: Sequence[int]) -> dict:
    """Takes the previewed laps out of the queue. Each is checked again under the locks: one that was decided or
    became a best since the preview stays as it is. The caller commits."""
    ids = sorted({int(i) for i in lap_ids})[:CLEANUP_MAX]
    rows = db.query(Lap).filter(Lap.id.in_(ids)).order_by(Lap.id).with_for_update().all()
    for track, car in sorted({(l.track_name, l.car_model or l.car_name) for l in rows}):
        acquire_record_lock(db, track, car)
    laps = _cleanup_laps(db, ids)
    previous = {lap.id: lap.review_status for lap in laps}
    for lap in laps:
        lap.review_status = NOT_SCORED
        db.add(lap)
    db.flush()
    for lap in laps:
        audit.append(db, "lap.not_scored", actor="admin", lap_id=lap.id, driver_id=lap.driver_id, request_id=current_request_id(),
                     detail={"previous": previous[lap.id], "cleanup": True})
    skipped = len(ids) - len(laps)
    audit.append(db, "review.cleanup", actor="admin", request_id=current_request_id(),
                 detail={"laps": len(laps), "skipped": skipped, "at": datetime.now(timezone.utc).isoformat()})
    return {"done": [lap.id for lap in laps], "skipped": skipped}
