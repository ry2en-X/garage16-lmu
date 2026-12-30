"""best_laps.py — the fastest official lap of every track and class (or car model), without reading every lap.

V1.2.1. The start page, the circuits and the driver profile numbered ALL laps to keep the first of each group: 1 to 1.5 s
with 500,000 laps. The leaderboards' indexes (track, class / model, valid, lap time) already hold each group in order of lap time.
So the database jumps from one group to the next (a "loose index scan", written as a recursive query, which PostgreSQL and SQLite
both know) and takes the first official lap of each: work per group, not per lap. The result is always exact, nothing is stored."""

from __future__ import annotations

import threading
import time
from typing import Callable, Hashable, List

from sqlalchemy import func, literal_column, select, union_all
from sqlalchemy.orm import Session, aliased

from server.core.models import Lap
from server.laps.official import official_filter


def _tracks():
    """Every track name, one jump through the index each. The last row is NULL."""
    lap = aliased(Lap)
    tracks = select(func.min(Lap.track_name).label("track")).cte("tracks", recursive=True)
    return tracks.union_all(
        select(select(func.min(lap.track_name)).where(lap.track_name > tracks.c.track).scalar_subquery()).where(tracks.c.track.is_not(None)))


def driven_tracks(db: Session) -> List[str]:
    """The tracks with an official lap."""
    tracks, lap = _tracks(), aliased(Lap)
    return list(db.execute(select(tracks.c.track).where(
        tracks.c.track.is_not(None), select(lap.id).where(lap.track_name == tracks.c.track, official_filter(lap)).exists())).scalars())


def _groups(column):
    """Every pair (track, value of `column`) that occurs; laps without a value as (track, NULL)."""
    lap, tracks = aliased(Lap), _tracks()
    of = getattr(lap, column.key)
    first = select(func.min(of)).where(lap.track_name == tracks.c.track).scalar_subquery()
    pairs = select(tracks.c.track.label("track"), first.label("value")).where(tracks.c.track.is_not(None)).cte("pairs", recursive=True)
    following = select(func.min(of)).where(lap.track_name == pairs.c.track, of > pairs.c.value).scalar_subquery()
    pairs = pairs.union_all(select(pairs.c.track, following).where(pairs.c.value.is_not(None)))
    without = select(tracks.c.track, literal_column("NULL").label("value")).where(
        tracks.c.track.is_not(None), select(lap.id).where(lap.track_name == tracks.c.track, of.is_(None)).exists())
    return union_all(select(pairs.c.track, pairs.c.value).where(pairs.c.value.is_not(None)), without).subquery("found")


def fastest_ids(db: Session, column=Lap.car_class) -> List[int]:
    """Ids of the fastest official lap per track and `column` (Lap.car_class or Lap.car_model); the older lap wins a tie."""
    groups, lap = _groups(column), aliased(Lap)
    of = getattr(lap, column.key)

    def fastest(same):
        return select(lap.id).where(lap.track_name == groups.c.track, same, official_filter(lap)).order_by(lap.lap_time, lap.id).limit(1).scalar_subquery()
    # two queries in one: "= value" can use the index, "IS NULL" is a condition of its own
    rows = db.execute(union_all(select(fastest(of == groups.c.value)).where(groups.c.value.is_not(None)),
                                select(fastest(of.is_(None))).where(groups.c.value.is_(None)))).scalars()
    return [lap_id for lap_id in rows if lap_id is not None]


# ---------------------------------------------------------------------- numbers that need every lap

KEEP_S = 30.0                   # as long as the public answers may be kept anyway (server/api/caching.py)
WORTH_KEEPING_S = 0.05          # a small server counts again each time and is always exact
_kept: dict = {}
_locks: dict = {}
_guard = threading.Lock()


def remember(key: Hashable, count: Callable[[], object], clock: Callable[[], float] = time.monotonic):
    """`count()`, or its result of the last KEEP_S seconds when it took long. Only one request at a time works it out, the others
    wait for its answer. For figures like "how many laps": there is no index that knows them."""
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        found = _kept.get(key)
        if found is not None and clock() < found[0]:
            return found[1]
        begin = clock()
        value = count()
        end = clock()
        if end - begin >= WORTH_KEEPING_S:
            _kept[key] = (end + KEEP_S, value)
        else:
            _kept.pop(key, None)
        return value


def forget() -> None:
    """After laps were deleted: the counts are worked out again."""
    _kept.clear()
