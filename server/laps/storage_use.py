"""storage_use.py — what a driver's laps take up on the server, and deleting them (V1.2.1).

A driver has a share of the disk (GARAGE16_DRIVER_QUOTA_GB). Once it is used up his new laps wait on his PC, and until V1.2.0 there
was no way to make room. Now he sees what takes the space and can delete laps himself, for good.

Every lap is in exactly one group, the first one of this list that fits:
  review     waits for an admin                                        always stays
  best       the fastest lap that counts and waits for nobody,
             per track and car                                         always stays
  reference  somebody's reference lap, whatever else it is             always stays
  invalid    does not count at all, also one set aside after a failed file check
  not_scored left the track and was no best
  counting   any other lap that counts (slower than his best)

Deleting goes in two steps. preview() says how many laps and bytes a choice means and gives a fingerprint of exactly these laps.
delete_chosen() takes it back, locks the laps, looks again, and deletes only when they are still the same ones in the same groups
(V1.2.1.1; until then their number and the highest id had to fit). All of them go in one transaction or none: a lap with its record
entries and reports. A lock on a lap also keeps everybody from making it a reference meanwhile. The files follow after the commit;
one that is left behind by a crash is an orphan, which the cleanup finds. The whole of it runs under the write lock, so that no
backup sees half of it. The audit log keeps that laps were deleted, not which driver."""

from __future__ import annotations

import hashlib
import logging
import os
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
LOGGED = 50                    # the audit log keeps this many lap numbers per entry
AT_ONCE = 500                  # ids in one statement
GB = 1024 ** 3


class Changed(Exception):
    """The laps are not the ones of the preview any more."""


def _car():
    return func.coalesce(Lap.car_model, Lap.car_name)


def _grouped(driver_id: int):
    """(id, group, bytes, track, car, recorded_at, path) of every lap of the driver, as a subquery."""
    status = func.coalesce(Lap.review_status, "")
    # a "pending" lap counts provisionally: the best of the others stays, too, or nothing is left when an admin turns it down
    ranked = (select(Lap.id.label("id"), func.row_number().over(partition_by=(Lap.track_name, _car()), order_by=(Lap.lap_time, Lap.id)).label("place"))
              .where(Lap.driver_id == driver_id, official_filter(), status.not_in(OPEN)).subquery())
    referenced = select(ReferenceLap.id).where(ReferenceLap.lap_id == Lap.id).exists()          # anybody's, not only the driver's own
    group = case((status.in_(OPEN), REVIEW), (ranked.c.place == 1, BEST), (referenced, REFERENCE),
                 (or_(Lap.is_valid.is_(False), status == QUARANTINED), INVALID), (status == NOT_SCORED, NOT_SCORED), else_=COUNTING)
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


def _chosen(db: Session, driver_id: int, groups: Sequence[str], track_name: Optional[str], car_model: Optional[str],
            older_than_days: Optional[int], up_to_id: Optional[int], now: Optional[float]) -> list:
    """The laps a choice means right now, by id."""
    laps = _grouped(driver_id)
    conditions = [laps.c.group.in_([name for name in groups if name in IN_BULK])]
    if track_name:
        conditions.append(laps.c.track == track_name)
    if car_model:
        conditions.append(laps.c.car == car_model)
    if older_than_days:
        conditions.append(laps.c.recorded_at < int((time.time() if now is None else now) - older_than_days * 86400))
    if up_to_id is not None:
        conditions.append(laps.c.id <= up_to_id)
    return list(db.execute(select(laps).where(*conditions).order_by(laps.c.id)).all())


def _fingerprint(driver_id: int, rows: list) -> str:
    """Of these laps of this driver, each as it was shown. Not the ids alone: SQLite gives the highest id again after a deletion, but
    the name of a file is the hash of what is in it. No secret in it: it opens nothing, the laps are always looked up anew among the driver's own."""
    digest = hashlib.sha256(f"garage16 storage 1|{driver_id}".encode())
    for row in rows:
        digest.update(repr((row.id, row.group, row.path, row.bytes, row.track, row.car, row.recorded_at)).encode())
    return digest.hexdigest()


def _identity(path: str):
    """Which file is at this path, None: none."""
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_ino, found.st_mtime_ns, found.st_size


def _bytes_of(rows: list) -> int:
    return sum(row.bytes or 0 for row in rows) + _size_of_files([row.path for row in rows if row.bytes is None])


def preview(db: Session, driver_id: int, groups: Sequence[str], track_name: Optional[str] = None, car_model: Optional[str] = None,
            older_than_days: Optional[int] = None, now: Optional[float] = None) -> dict:
    """What a choice means: {"laps", "bytes", "first", "last" (recorded_at), "up_to_id", "selection"}. Changes nothing."""
    rows = _chosen(db, driver_id, groups, track_name, car_model, older_than_days, None, now)
    driven = [row.recorded_at for row in rows if row.recorded_at is not None]
    return {"laps": len(rows), "bytes": _bytes_of(rows), "first": min(driven, default=None), "last": max(driven, default=None),
            "up_to_id": rows[-1].id if rows else None, "selection": _fingerprint(driver_id, rows) if rows else None}


def delete_chosen(db: Session, driver_id: int, groups: Sequence[str], selection: Optional[str], up_to_id: int, track_name: Optional[str] = None,
                  car_model: Optional[str] = None, older_than_days: Optional[int] = None, now: Optional[float] = None,
                  request_id: Optional[str] = None) -> dict:
    """Deletes exactly the laps of a preview, all of them or none. `selection`: its fingerprint; Changed when it does not fit any more.
    Laps uploaded since (above `up_to_id`) were not shown: they stay and do not get in the way."""
    def looked_up() -> list:
        rows = _chosen(db, driver_id, groups, track_name, car_model, older_than_days, up_to_id, now)
        if not rows or _fingerprint(driver_id, rows) != selection:
            raise Changed()
        return rows
    with writing(wait_s=10):
        try:
            ids: List[int] = [row.id for row in looked_up()]
            blocks = [ids[begin:begin + AT_ONCE] for begin in range(0, len(ids), AT_ONCE)]
            # From here on nobody judges these laps, deletes them, reports them or makes one a reference (a foreign key needs the lap,
            # too); whoever was faster has finished. So the second look is final. SQLite: the transaction has the database to itself.
            for block in blocks:
                db.execute(select(Lap.id).where(Lap.id.in_(block)).order_by(Lap.id).with_for_update()).all()
            rows = looked_up()
            freed, files = _bytes_of(rows), {row.path: _identity(row.path) for row in rows}
            for block in blocks:
                db.query(RecordEvent).filter(RecordEvent.lap_id.in_(block)).delete(synchronize_session=False)
                db.query(LapReport).filter(LapReport.lap_id.in_(block)).delete(synchronize_session=False)
                db.query(Lap).filter(Lap.id.in_(block)).delete(synchronize_session=False)
            for begin in range(0, len(rows), LOGGED):
                part = rows[begin:begin + LOGGED]
                audit.append(db, "laps.deleted", actor="driver", request_id=request_id,
                             detail={"laps": len(part), "lap_ids": [row.id for row in part], "bytes": _bytes_of(part)})
            db.commit()
        except Exception:
            db.rollback()
            raise
        for row in rows:
            try:
                # the same lap, uploaded again since the commit, lies at the same path: that file stays
                if files[row.path] is not None and _identity(row.path) == files[row.path]:
                    Path(row.path).unlink(missing_ok=True)
            except OSError:
                logger.warning("The file of deleted lap %s could not be removed; the orphan cleanup finds it", row.id)
    return {"laps": len(rows), "bytes": freed}
