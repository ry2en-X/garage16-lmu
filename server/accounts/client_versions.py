"""
server/accounts/client_versions.py — V1.0.6 WP-2: which client version does each driver upload with?

Admin only. The data was already stored (laps.client_version, upload_events.client_version, and since
migration 0024 device_tokens.client_version / last_upload_at); this module reads it with a fixed number
of queries (independent of the number of drivers) and compares numerically with parse_version
(1.0.10 is newer than 1.0.9).

Two sides:
  * remember_device_version(): called by the upload; stores the version on the connected PC's token.
    Never raises — a failure here must never fail an upload.
  * overview(), lockout_summary(): what the admin sees.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, select

from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import DeviceToken, Driver, Lap, UploadEvent
from server.core.versioning import parse_version
from server.ops import client_releases

logger = logging.getLogger("garage16.client_versions")

MAX_VERSION_LEN = 32
_VERSION_RE = re.compile(r"^\d{1,6}(\.\d{1,6}){1,3}$")

CURRENT = "current"
BEHIND = "behind"          # below LATEST_CLIENT_VERSION (yellow)
BELOW_MIN = "below_min"    # below GARAGE16_MIN_CLIENT_VERSION (red)
UNKNOWN = "unknown"


def clean_version(value) -> Optional[str]:
    """The version when it is a plain dotted number (1.0.5, 1.0.5.1), cut to 32 characters; else None."""
    if not isinstance(value, str):
        return None
    v = value.strip()[:MAX_VERSION_LEN]
    return v if _VERSION_RE.match(v) else None


def classify(version: Optional[str], latest: str, minimum: str) -> str:
    v = clean_version(version)
    if v is None:
        return UNKNOWN
    pv = parse_version(v)
    if pv < parse_version(minimum):
        return BELOW_MIN
    if pv < parse_version(latest):
        return BEHIND
    return CURRENT


def remember_device_version(device_id: Optional[int], version, *, uploaded: bool) -> None:
    """Sets client_version (and, when a lap arrived, last_upload_at) on the PC's token. Own short
    session, after the upload's transaction; any failure is logged and swallowed."""
    if not device_id:
        return
    try:
        v = clean_version(version)
        if v is None:
            return
        with SessionLocal() as db:
            device = db.get(DeviceToken, device_id)
            if device is None:
                return
            device.client_version = v
            if uploaded:
                device.last_upload_at = datetime.now(timezone.utc).replace(tzinfo=None)
            db.commit()
    except Exception as exc:  # noqa: BLE001 — never in the way of an upload
        logger.warning("Could not store the client version of device %s: %s", device_id, exc)


def _newest_laps(db, ids: Optional[List[int]]) -> Dict[int, Tuple[datetime, str]]:
    newest = select(func.max(Lap.id)).where(Lap.client_version.is_not(None)).group_by(Lap.driver_id)
    if ids is not None:
        newest = newest.where(Lap.driver_id.in_(ids))
    rows = db.execute(select(Lap.driver_id, Lap.uploaded_at, Lap.client_version).where(Lap.id.in_(newest))).all()
    return {d: (at, v) for d, at, v in rows if at is not None}


def _newest_events(db, ids: Optional[List[int]]) -> Dict[int, Tuple[datetime, str]]:
    cond = [UploadEvent.client_version.is_not(None), UploadEvent.driver_id.is_not(None)]
    if ids is not None:
        cond.append(UploadEvent.driver_id.in_(ids))
    newest = select(func.max(UploadEvent.id)).where(*cond).group_by(UploadEvent.driver_id)
    rows = db.execute(select(UploadEvent.driver_id, UploadEvent.created_at, UploadEvent.client_version)
                      .where(UploadEvent.id.in_(newest))).all()
    return {d: (at, v) for d, at, v in rows if at is not None}


UPLOADED = ("accepted", "duplicate")   # the outcomes of an attempt that really delivered a lap


def _last_arrived(db, ids: Optional[List[int]]) -> Dict[int, datetime]:
    """V1.0.6 WP-11 (A8): when the driver's last upload ARRIVED (accepted or duplicate) — a rejected attempt
    (e.g. 426 for a client that is too old) is not an upload."""
    cond = [UploadEvent.outcome.in_(UPLOADED), UploadEvent.driver_id.is_not(None)]
    if ids is not None:
        cond.append(UploadEvent.driver_id.in_(ids))
    rows = db.execute(select(UploadEvent.driver_id, func.max(UploadEvent.created_at)).where(*cond)
                      .group_by(UploadEvent.driver_id)).all()
    return {d: at for d, at in rows if at is not None}


def _devices(db, ids: Optional[List[int]]) -> Dict[int, List[DeviceToken]]:
    q = select(DeviceToken).where(DeviceToken.revoked_at.is_(None)).order_by(DeviceToken.id)
    if ids is not None:
        q = q.where(DeviceToken.driver_id.in_(ids))
    out: Dict[int, List[DeviceToken]] = {}
    for d in db.scalars(q).all():
        out.setdefault(d.driver_id, []).append(d)
    return out


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def overview(db, driver_ids: Optional[Iterable[int]] = None) -> Dict[int, dict]:
    """{driver_id: {client_version, last_upload_at, version_status, devices: [...]}} — three queries,
    whatever the number of drivers. Drivers without any known version are left out when
    driver_ids is None; with explicit ids every id has an entry."""
    ids = None if driver_ids is None else list(driver_ids)
    if ids is not None and not ids:
        return {}
    latest, minimum = settings.latest_client_version, settings.min_client_version
    laps, events, devices = _newest_laps(db, ids), _newest_events(db, ids), _devices(db, ids)
    arrived = _last_arrived(db, ids)

    result: Dict[int, dict] = {}
    for did in (ids if ids is not None else set(laps) | set(events) | set(devices)):
        candidates: List[Tuple[datetime, str]] = []   # (time, version): the newest one gives the version shown
        uploads: List[datetime] = []                  # when something really arrived: the "last upload"
        if did in laps:
            candidates.append(laps[did])
            uploads.append(laps[did][0])
        if did in events:
            candidates.append(events[did])            # the version of the newest attempt is wanted, rejected or not
        if did in arrived:
            uploads.append(arrived[did])
        dev_out = []
        for d in devices.get(did, []):
            cv = clean_version(d.client_version)
            if cv and d.last_upload_at:
                candidates.append((d.last_upload_at, cv))
            if d.last_upload_at:
                uploads.append(d.last_upload_at)
            dev_out.append({
                "name": d.name, "client_version": cv, "last_upload_at": _iso(d.last_upload_at),
                "last_used_at": _iso(d.last_used_at), "version_status": classify(cv, latest, minimum),
            })
        candidates = [c for c in candidates if clean_version(c[1])]
        version = clean_version(max(candidates, key=lambda c: c[0])[1]) if candidates else None
        result[did] = {
            "client_version": version, "last_upload_at": _iso(max(uploads) if uploads else None),
            "version_status": classify(version, latest, minimum), "devices": dev_out,
        }
    return result


def known_versions(entry: dict) -> List[str]:
    """Every version of a driver that is known: the one of the last upload and the one of each connected PC
    (V1.0.6 WP-11, A7 — a driver with one current and one old PC is not current)."""
    found = [entry.get("client_version")] + [d.get("client_version") for d in entry.get("devices", [])]
    return [v for v in found if v]


def is_outdated(entry: dict) -> bool:
    """The driver's last upload or ANY connected PC is below the latest client version."""
    return (entry.get("version_status") in (BEHIND, BELOW_MIN)
            or any(d.get("version_status") in (BEHIND, BELOW_MIN) for d in entry.get("devices", [])))


def lockout_summary(db) -> dict:
    """How many drivers a given minimum version would lock out (only drivers with a known version;
    those without are counted apart). A driver with several PCs counts when ANY of them would be locked out
    (the lowest version decides). Over all drivers, not just a page of the list."""
    latest, minimum = settings.latest_client_version, settings.min_client_version
    total = db.scalar(select(func.count()).select_from(Driver)) or 0
    versions = overview(db)
    # V1.0.6 WP-11 (A7): a driver counts with the LOWEST of the versions known for them (last upload and each PC)
    known = [min(parse_version(x) for x in found) for found in (known_versions(v) for v in versions.values()) if found]
    return {
        "latest_client_version": latest,
        "latest_client_source": client_releases.source(),
        "latest_client_problem": client_releases.override_problem(),
        "min_client_version": minimum,
        "drivers_total": int(total),
        "drivers_known": len(known),
        "drivers_unknown": int(total) - len(known),
        "behind_latest": sum(1 for k in known if parse_version(minimum) <= k < parse_version(latest)),
        "locked_out_by_current_minimum": sum(1 for k in known if k < parse_version(minimum)),
        "locked_out_by_latest_as_minimum": sum(1 for k in known if k < parse_version(latest)),
    }
