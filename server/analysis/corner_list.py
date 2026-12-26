"""server/analysis/corner_list.py — the corners of a track layout, learned once from many laps and then fixed (V1.2).

Until V1.1.2 the corners were looked for anew in every pair of laps. The same car on the same track had 4, 5 or 6 of them, and a
spin became "corner 5", so the corner numbers of two analyses did not mean the same place. Now a layout's list is learned from
the corners stored with its official laps (laps.lap_stats["corners"]): places where enough laps have a corner. It is kept in
app_settings and does not change any more, whatever is driven later. A layout with too few laps yet works as before.

  learn_missing   once an hour in the background (server/ops/background.py): layouts that have enough laps and no list yet
  known           the list of a layout, None when it has none; one small read
  forget          an admin's way out when a list is wrong: python -m scripts.ops.corner_lists --forget "<track>" """

from __future__ import annotations

import hashlib
import logging
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.core.models import AppSetting, Lap
from server.laps.official import official_filter

logger = logging.getLogger("garage16.corners")

MIN_LAPS = 12                # fewer say too little about what is a corner and what was a lift
MAX_LAPS = 300               # the newest ones
REACH_M = 45.0               # apexes of one corner lie within this of each other's middle (cars, lines and speeds differ)
SHARE = 0.4                  # so many laps have to have it — of all, or of one class with CLASS_LAPS laps
CLASS_LAPS = 8
MAX_CORNERS = 60             # app_settings.value holds 400 characters: 60 × "13629," = 360
PREFIX = "corners:"


def _key(track_name: str) -> str:
    return PREFIX + hashlib.sha256(track_name.encode()).hexdigest()[:32]


def learn(laps: Sequence[Tuple[Optional[str], Sequence[float]]]) -> List[int]:
    """[(class, [apex in metres, …]), …] -> the apexes of the layout in driving order.

    The place most laps have a corner at comes first, then the next one that is left … Two corners closer than REACH_M cannot
    be told apart and are one."""
    classes: Dict[Optional[str], int] = {}
    for car_class, _ in laps:
        classes[car_class] = classes.get(car_class, 0) + 1
    points = np.array([(apex, index) for index, (_, apexes) in enumerate(laps) for apex in apexes], dtype=float)
    if not len(points):
        return []
    points = points[np.argsort(points[:, 0], kind="stable")]
    owner = [car_class for car_class, _ in laps]
    found: List[int] = []
    while len(points) and len(found) < MAX_CORNERS:
        left = np.searchsorted(points[:, 0], points[:, 0] - REACH_M / 2)
        right = np.searchsorted(points[:, 0], points[:, 0] + REACH_M / 2, side="right")
        at = float(np.median(points[slice(left[k := int(np.argmax(right - left))], right[k]), 0]))
        near = np.abs(points[:, 0] - at) <= REACH_M
        with_it = {int(index) for index in points[near, 1]}
        by_class = {car_class: sum(owner[index] == car_class for index in with_it) for car_class in classes}
        if len(with_it) >= SHARE * len(laps) or any(count >= CLASS_LAPS and by_class[car_class] >= max(SHARE, 0.5) * count for car_class, count in classes.items()):
            found.append(int(round(float(np.median(points[near, 0])))))
        points = points[~near]
    return sorted(found)


def known(db: Session, track_name: Optional[str]) -> Optional[List[int]]:
    if not track_name:
        return None
    value = db.execute(select(AppSetting.value).where(AppSetting.key == _key(track_name))).scalar()
    try:
        return [int(part) for part in value.split(",")] if value else None
    except ValueError:
        return None


def known_of(db: Session, track_names: Sequence[str]) -> Dict[str, List[int]]:
    keys = {_key(name): name for name in track_names if name}
    rows = db.execute(select(AppSetting.key, AppSetting.value).where(AppSetting.key.in_(keys))).all() if keys else []
    return {keys[key]: [int(part) for part in value.split(",")] for key, value in rows if value}


def forget(db: Session, track_name: str) -> bool:
    """The caller commits. The list is learned anew within the hour."""
    row = db.get(AppSetting, _key(track_name))
    if row is None:
        return False
    db.delete(row)
    return True


def learn_missing(db: Session) -> List[str]:
    """Learns the lists that are missing. Commits per layout; the layouts that got one."""
    tracks = db.execute(select(Lap.track_name).where(official_filter()).group_by(Lap.track_name).having(func.count(Lap.id) >= MIN_LAPS)).scalars().all()
    have = set(known_of(db, tracks))
    done = []
    for track in tracks:
        if track in have:
            continue
        rows = db.execute(select(Lap.car_class, Lap.lap_stats["corners"].label("corners")).where(
            Lap.track_name == track, official_filter(), Lap.lap_stats.is_not(None)).order_by(Lap.id.desc()).limit(MAX_LAPS)).all()
        laps = [(row.car_class, [corner[0] for corner in row.corners if isinstance(corner, list) and corner and isinstance(corner[0], (int, float))])
                for row in rows if isinstance(row.corners, list) and row.corners]
        corners = learn(laps) if len(laps) >= MIN_LAPS else []
        if corners:
            db.add(AppSetting(key=_key(track), value=",".join(map(str, corners))))
            db.commit()
            done.append(track)
            logger.info("Corner list of %s: %d corners from %d laps", track, len(corners), len(laps))
    return done
