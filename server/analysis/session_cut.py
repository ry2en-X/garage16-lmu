"""
server/analysis/session_cut.py — V1.0.6 WP-11 (A2): where one session ends and the next begins, decided in the database.

A session is a run of the driver's laps (ordered by recorded_at, id) on the same track, car and session type
without a pause longer than SESSION_GAP_SECONDS (server/analysis/lap_insights.group_sessions). That is a statement
about NEIGHBOURING laps, so it must be made over ALL of the driver's laps (the visible ones, for another driver):
reading only the laps of one track or one car first would make the laps on either side of a missing lap look like
neighbours (Auto A, Auto B, Auto A -> "one session" under the filter Auto A).

Every read here therefore computes, over the unfiltered laps, a flag `starts` ("this lap begins a session": no lap
before it, another track / car / type than the lap before it, or a pause), and applies the filters (track, car,
kind) AFTER that. group_sessions uses the flag (`starts_session` in the lap dict) instead of looking at the
neighbours it was given. The list, the opened session, the notes and the training history therefore agree.

The car of a lap is `car_model`, else `car_name` (the same as group_sessions), written here as
coalesce(nullif(car_model, ''), car_name).
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from server.analysis.lap_insights import SESSION_GAP_SECONDS
from server.analysis.session_report import KIND_RANGES
from server.core.models import Lap
from server.laps.official import is_official, visible_filter

# what the cut needs of every lap (callers add what they need besides)
BASE_COLUMNS = (Lap.id, Lap.lap_number, Lap.lap_time, Lap.is_valid, Lap.recorded_at, Lap.session_type,
                Lap.track_name, Lap.car_model, Lap.car_name, Lap.review_status)


def car_of(car_model, car_name):
    """The car identity of a lap, as SQL (group_sessions: car_model or car_name)."""
    return func.coalesce(func.nullif(car_model, ""), car_name)


def kind_condition(session_type, kind: str):
    """The session kind (practice / qualifying / race / other) as a condition on the session type column —
    the same ranges as server/analysis/session_report.session_kind."""
    if kind in KIND_RANGES:
        low, high = KIND_RANGES[kind]
        return and_(session_type >= low, session_type <= high)
    return ~or_(*[and_(session_type >= low, session_type <= high) for low, high in KIND_RANGES.values()])


def _starts():
    """(order, starts) — the sort key of group_sessions and "this lap begins a session" over the window of
    the driver's laps."""
    at = func.coalesce(Lap.recorded_at, 0)
    order = (at, Lap.id)
    car = car_of(Lap.car_model, Lap.car_name)

    def before(column):
        return func.lag(column).over(order_by=order)

    starts = case(
        (or_(before(Lap.id).is_(None),
             Lap.track_name.is_distinct_from(before(Lap.track_name)),
             car.is_distinct_from(before(car)),
             Lap.session_type.is_distinct_from(before(Lap.session_type)),
             at - before(at) > SESSION_GAP_SECONDS), 1),
        else_=0)
    return at, starts


def _driver_laps(columns: Sequence, driver_id: int, visible_only: bool, before: Optional[tuple] = None):
    stmt = select(*BASE_COLUMNS, *[c for c in columns if c not in BASE_COLUMNS])
    stmt = stmt.where(Lap.driver_id == driver_id)
    if visible_only:
        stmt = stmt.where(visible_filter())
    if before is not None:   # only laps older than (recorded_at, id): the laps before the cursor lose nothing
        at, lap_id = before
        stmt = stmt.where(or_(Lap.recorded_at < at, and_(Lap.recorded_at == at, Lap.id < lap_id)))
    return stmt


def read_cut(db: Session, columns: Sequence, driver_id: int, *, visible_only: bool = False, track_name: Optional[str] = None,
             car_model: Optional[str] = None, kind: Optional[str] = None, before: Optional[tuple] = None,
             limit: Optional[int] = None) -> list:
    """The driver's laps newest first (recorded_at, id), each with `starts` (1: it begins a session). The cut is made
    over all the laps (visible ones only when visible_only), the filters narrow the rows afterwards. before =
    (recorded_at, id) of a lap: only older laps. One query."""
    at, starts = _starts()
    inner = _driver_laps(columns, driver_id, visible_only, before).add_columns(starts.label("starts"), at.label("sort_at"))
    sub = inner.subquery()
    stmt = select(*[sub.c[c.key] for c in (*BASE_COLUMNS, *[c for c in columns if c not in BASE_COLUMNS])], sub.c.starts)
    if track_name:
        stmt = stmt.where(sub.c.track_name == track_name)
    if car_model:
        stmt = stmt.where(car_of(sub.c.car_model, sub.c.car_name) == car_model)
    if kind:
        stmt = stmt.where(kind_condition(sub.c.session_type, kind))
    stmt = stmt.order_by(sub.c.sort_at.desc(), sub.c.id.desc())
    if limit:
        stmt = stmt.limit(limit)
    return db.execute(stmt).all()


def read_session(db: Session, columns: Sequence, driver_id: int, lap_id: int, *, visible_only: bool = False) -> list:
    """The laps of the session this lap belongs to, oldest first, each with `starts`; [] when the lap is not among
    the driver's (visible) laps. One query (the cut over all laps, a running count of the starts = the number of
    the session, then the laps with the number of the lap's session)."""
    at, starts = _starts()
    cols = [*BASE_COLUMNS, *[c for c in columns if c not in BASE_COLUMNS]]
    cut = _driver_laps(columns, driver_id, visible_only).add_columns(starts.label("starts"), at.label("sort_at")).subquery("cut")
    numbered = select(*[cut.c[c.key] for c in cols], cut.c.starts, cut.c.sort_at,
                      func.sum(cut.c.starts).over(order_by=(cut.c.sort_at, cut.c.id)).label("sid")).cte("numbered")
    wanted = select(numbered.c.sid).where(numbered.c.id == lap_id).scalar_subquery()
    stmt = (select(*[numbered.c[c.key] for c in cols], numbered.c.starts)
            .where(numbered.c.sid == wanted).order_by(numbered.c.sort_at, numbered.c.id))
    return db.execute(stmt).all()


def lap_dicts(rows, *, extra: Sequence[str] = ()) -> List[dict]:
    """Rows of read_cut / read_session as the slim dicts group_sessions reads (with the cut)."""
    return [{"id": r.id, "lap_number": r.lap_number, "lap_time": r.lap_time, "is_valid": bool(r.is_valid),
             "counts": is_official(r),
             "recorded_at": r.recorded_at, "session_type": r.session_type, "track_name": r.track_name,
             "car_model": r.car_model or r.car_name, "stats": None, "starts_session": bool(r.starts),
             **{key: getattr(r, key) for key in extra}} for r in rows]
