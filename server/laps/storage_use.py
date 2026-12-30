"""storage_use.py — what a driver's laps take up on the server, and deleting them (V1.2.1).

A driver has a share of the disk (GARAGE16_DRIVER_QUOTA_GB). Once it is used up his new laps wait on his PC, and until V1.2.0 there
was no way to make room. Now he sees what takes the space and can delete laps himself, for good.

Every lap is in exactly one group:
  best       the fastest lap that counts, per track and car            always stays
  reference  kept by the driver as his reference lap                   always stays
  review     waits for an admin                                        always stays
  counting   any other lap that counts (slower than his best)
  not_scored left the track and was no best
  invalid    does not count at all, also one set aside after a failed file check

Deleting goes in two steps. preview() says exactly how many laps and how many bytes a choice means; delete() takes that answer
back and does nothing when it no longer fits (a lap was uploaded, judged or deleted meanwhile). A lap goes with everything that
points at it (record entries, reports; somebody's reference lap says that it is gone) and with its file, in blocks under the write
lock, so that no backup sees half of it. The audit log keeps that laps were deleted, not which driver."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import List, Optional, Sequence

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from server.core.config import settings
from server.core.models import Lap, LapReport, RecordEvent, ReferenceLap
from server.laps.official import NOT_SCORED, QUARANTINED, official_filter
from server.ops import audit
from server.ops.write_lock import writing

logger = logging.getLogger("garage16.storage")

BEST, REFERENCE, REVIEW, COUNTING, INVALID = "best", "reference", "review", "counting", "invalid"
GROUPS = (BEST, REFERENCE, COUNTING, NOT_SCORED, REVIEW, INVALID)
IN_BULK = (INVALID, NOT_SCORED, COUNTING)      # the others always stay
OPEN = ("held", "pending")
BLOCK = 50                     # the audit log keeps this many lap numbers per entry
GB = 1024 ** 3


class Changed(Exception):
    """The laps are not the ones of the preview any more."""


def _car():
    return func.coalesce(Lap.car_model, Lap.car_name)


def _grouped(driver_id: int):
    """(id, group, bytes, track, car, recorded_at, path) of every lap of the driver, as a subquery."""
    ranked = (select(Lap.id.label("id"), func.row_number().over(partition_by=(Lap.track_name, _car()), order_by=(Lap.lap_time, Lap.id)).label("place"))
              .where(Lap.driver_id == driver_id, official_filter()).subquery())
    kept = select(ReferenceLap.lap_id).where(ReferenceLap.driver_id == driver_id, ReferenceLap.lap_id.is_not(None))
    status = func.coalesce(Lap.review_status, "")
    group = case((status.in_(OPEN), REVIEW), (or_(Lap.is_valid.is_(False), status == QUARANTINED), INVALID),
                 (ranked.c.place == 1, BEST), (Lap.id.in_(kept), REFERENCE), (status == NOT_SCORED, NOT_SCORED), else_=COUNTING)
    return (select(Lap.id, group.label("group"), Lap.telemetry_bytes.label("bytes"), Lap.track_name.label("track"), _car().label("car"),
                   Lap.recorded_at.label("recorded_at"), Lap.telemetry_path.label("path"))
            .outerjoin(ranked, ranked.c.id == Lap.id).where(Lap.driver_id == driver_id).subquery())


def _size_of_files(paths: Sequence[str]) -> int:
    total = 0
    for path in paths:
        try:
            total += Path(path).stat().st_size
        except OSError:
            pass                                 # no file: takes no space
    return total


def usage(db: Session, driver_id: int) -> dict:
    """Bytes and laps per group and per track and car. The sizes are the ones of the files as received; laps from before V0.9.9
    have none in the database, theirs are read from the files."""
    laps = _grouped(driver_id)
    groups = {name: {"laps": 0, "bytes": 0} for name in GROUPS}
    combos: dict = {}
    for name, track, car, count, size in db.execute(
            select(laps.c.group, laps.c.track, laps.c.car, func.count(), func.coalesce(func.sum(laps.c.bytes), 0))
            .group_by(laps.c.group, laps.c.track, laps.c.car)):
        for entry in (groups[name], combos.setdefault((track, car), {"laps": 0, "bytes": 0})):
            entry["laps"] += int(count)
            entry["bytes"] += int(size)
    for name, track, car, path in db.execute(select(laps.c.group, laps.c.track, laps.c.car, laps.c.path).where(laps.c.bytes.is_(None))):
        size = _size_of_files([path])
        groups[name]["bytes"] += size
        combos[(track, car)]["bytes"] += size
    used = sum(entry["bytes"] for entry in groups.values())
    limit = int(settings.driver_quota_gb * GB) if settings.driver_quota_gb > 0 else None
    return {"used_bytes": used, "limit_bytes": limit, "laps": sum(entry["laps"] for entry in groups.values()),
            "groups": [{"group": name, **entry} for name, entry in groups.items()],
            "tracks": [{"track_name": track, "car_model": car, **entry}
                       for (track, car), entry in sorted(combos.items(), key=lambda item: -item[1]["bytes"])]}


def _chosen(driver_id: int, groups: Sequence[str], track_name: Optional[str], car_model: Optional[str], older_than_days: Optional[int],
            up_to_id: Optional[int], now: float):
    laps = _grouped(driver_id)
    conditions = [laps.c.group.in_([name for name in groups if name in IN_BULK])]
    if track_name:
        conditions.append(laps.c.track == track_name)
    if car_model:
        conditions.append(laps.c.car == car_model)
    if older_than_days:
        conditions.append(laps.c.recorded_at < int(now - older_than_days * 86400))
    if up_to_id is not None:
        conditions.append(laps.c.id <= up_to_id)
    return laps, conditions


def preview(db: Session, driver_id: int, groups: Sequence[str], track_name: Optional[str] = None, car_model: Optional[str] = None,
            older_than_days: Optional[int] = None, up_to_id: Optional[int] = None, now: Optional[float] = None) -> dict:
    """What a choice means: {"laps", "bytes", "first", "last" (recorded_at), "up_to_id"}. Changes nothing."""
    laps, conditions = _chosen(driver_id, groups, track_name, car_model, older_than_days, up_to_id, time.time() if now is None else now)
    count, size, first, last, newest = db.execute(
        select(func.count(), func.coalesce(func.sum(laps.c.bytes), 0), func.min(laps.c.recorded_at), func.max(laps.c.recorded_at), func.max(laps.c.id))
        .select_from(laps).where(*conditions)).one()
    unknown = db.execute(select(laps.c.path).where(*conditions, laps.c.bytes.is_(None))).scalars().all()
    return {"laps": int(count), "bytes": int(size) + _size_of_files(unknown), "first": first, "last": last, "up_to_id": newest}


def delete_chosen(db: Session, driver_id: int, groups: Sequence[str], expected_laps: int, up_to_id: int, track_name: Optional[str] = None,
                  car_model: Optional[str] = None, older_than_days: Optional[int] = None, now: Optional[float] = None,
                  request_id: Optional[str] = None) -> dict:
    """Deletes exactly the laps of a preview. Raises Changed when they are not the same any more, before anything is deleted."""
    laps, conditions = _chosen(driver_id, groups, track_name, car_model, older_than_days, up_to_id, time.time() if now is None else now)
    ids = list(db.execute(select(laps.c.id).where(*conditions).order_by(laps.c.id)).scalars())
    if len(ids) != expected_laps or not ids or ids[-1] != up_to_id:
        raise Changed()
    return delete_laps(db, driver_id, ids, request_id)


def delete_laps(db: Session, driver_id: int, lap_ids: Sequence[int], request_id: Optional[str] = None) -> dict:
    """Deletes laps of this driver with their files. Every block is complete in itself: after a crash or an error the laps of the
    blocks before are gone, the others untouched. A file that cannot be removed is an orphan, which the cleanup finds."""
    done, freed = 0, 0
    for begin in range(0, len(lap_ids), BLOCK):
        block = list(lap_ids[begin:begin + BLOCK])
        with writing(wait_s=10):
            try:
                # locked: a second tab that deletes the same laps waits here and then finds them gone, so none is counted twice
                rows = db.execute(select(Lap.id, Lap.telemetry_path, Lap.telemetry_bytes).where(Lap.id.in_(block), Lap.driver_id == driver_id)
                                  .order_by(Lap.id).with_for_update()).all()
                ids: List[int] = [row.id for row in rows]
                if ids:
                    freed_here = sum(row.telemetry_bytes if row.telemetry_bytes is not None else _size_of_files([row.telemetry_path]) for row in rows)
                    db.query(RecordEvent).filter(RecordEvent.lap_id.in_(ids)).delete(synchronize_session=False)
                    db.query(LapReport).filter(LapReport.lap_id.in_(ids)).delete(synchronize_session=False)
                    db.query(ReferenceLap).filter(ReferenceLap.lap_id.in_(ids)).update({ReferenceLap.lap_id: None}, synchronize_session=False)
                    db.query(Lap).filter(Lap.id.in_(ids)).delete(synchronize_session=False)
                    audit.append(db, "laps.deleted", actor="driver", request_id=request_id, detail={"laps": len(ids), "lap_ids": ids, "bytes": freed_here})
                db.commit()
            except Exception:
                db.rollback()
                raise
            for row in rows:
                try:
                    Path(row.telemetry_path).unlink(missing_ok=True)
                except OSError:
                    logger.warning("The file of deleted lap %s could not be removed; the orphan cleanup finds it", row.id)
            if ids:
                done, freed = done + len(ids), freed + freed_here
    return {"laps": done, "bytes": freed}
