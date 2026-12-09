"""
review.py — the admin's review of held/pending laps (V1.0.5).

  apply_review      one decision on one lap (clear / invalidate), shared by the single endpoint, the batch
                    endpoint and the automatic release. Writes the verdict's `review` entry and one audit event.
  review_groups     the open laps grouped by session and by the place on the track (for the batch decision).
  auto release      "release after X days" — OFF by default, switched in the admin area (app_settings):
                      review_auto_release       "on" | "off"   (default off)
                      review_auto_release_days  1..90          (default 7)
                    A lap is released only when ALL of these hold:
                      * it waits for a decision (held / pending), is valid, and the client reported it valid
                      * it is at least X days old
                      * LMU itself found nothing: no finding of tier "lmu", no track-limits points
                        (track_limits_points, late_track_limits, ..._previous_lap), no penalty
                      * the only thing that sent it to review is "four_wheels_off" (every finding that is not
                        "info" is that code; at least one)
                      * no fair-play hold, no earlier admin decision
                    (Whether the four wheels were on a kerb is not recorded — LMU's surface 5 "kerb" is not one of
                    the "off" surfaces — so there is no separate kerb condition.)
                    Every release is an audit event with actor "system" and its own reason.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence

import sqlalchemy as sa
from sqlalchemy.orm import Session

from server.core.database import acquire_record_lock
from server.core.models import AppSetting, Driver, Lap
from server.core.request_context import current_request_id
from server.laps import track_limits
from server.laps.official import HELD, QUARANTINED
from server.laps.records import evaluate_and_record
from server.ops import audit

logger = logging.getLogger("garage16.review")

AUTO_KEY = "review_auto_release"
AUTO_DAYS_KEY = "review_auto_release_days"
AUTO_DEFAULT_DAYS = 7
AUTO_MIN_DAYS, AUTO_MAX_DAYS = 1, 90
OPEN_STATES = ("pending", HELD)

SPOT_BIN_M = 150.0               # findings closer than this (by lap distance) are "the same place"
SESSION_GAP_SECONDS = 15 * 60    # a pause longer than this starts a new session (lap_insights.SESSION_GAP_SECONDS)
MAX_BATCH = 300

# codes that mean "LMU itself saw something": never released automatically, whatever their severity
POINT_CODES = frozenset({"track_limits_points", "late_track_limits", "track_limits_points_previous_lap",
                         "penalty_added", "client_invalid", "client_invalid_unexplained"})


class ReviewError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ---------------------------------------------------------------- the decision

def apply_review(db: Session, lap: Lap, decision: str, note: str = "", *, actor: str = "admin",
                 extra: Optional[dict] = None, review_extra: Optional[dict] = None) -> List[str]:
    """clear | invalidate one lap, in the caller's transaction (the caller commits). Returns the
    record types the clearing created. Raises ReviewError for a quarantined lap."""
    if lap.review_status == QUARANTINED:
        raise ReviewError("QUARANTINED", "The lap's file failed its integrity check — verify and release it first.")
    previous = lap.review_status
    records = []
    if decision == "clear":
        lap.review_status = "cleared"
        if previous == HELD and lap.is_valid:
            db.flush()
            acquire_record_lock(db, lap.track_name, lap.car_model or lap.car_name)
            records = evaluate_and_record(db, lap)
    else:
        lap.review_status = "invalidated"
        lap.is_valid = False
        lap.invalid_reason = [f"admin review: {note}" if note else "admin review: track limits"]
    verdict = dict(lap.validation or {})
    verdict["review"] = {"decision": decision, "note": note or None, "at": datetime.now(timezone.utc).isoformat(),
                         **(review_extra or {})}
    lap.validation = verdict
    db.add(lap)
    audit.append(db, "lap.reviewed", actor=actor, lap_id=lap.id, driver_id=lap.driver_id,
                 request_id=current_request_id(),
                 detail={"decision": decision, "previous": previous, "note": note or None,
                         "records": [e.record_type for e in records], **(extra or {})})
    return [e.record_type for e in records]


def decide_many(db: Session, lap_ids: Sequence[int], decision: str, note: str = "") -> dict:
    """The batch decision: every lap gets its own audit event ("batch": true). Laps that do not wait
    for a decision, do not exist or are quarantined are skipped (and listed), not an error."""
    ids = list(dict.fromkeys(int(i) for i in lap_ids))[:MAX_BATCH]
    laps = {lap.id: lap for lap in db.query(Lap).filter(Lap.id.in_(ids)).all()} if ids else {}
    done, skipped, records = [], [], []
    # one fixed order, so concurrent batches take the record locks of PostgreSQL in the same order
    for lap_id in sorted(ids, key=lambda i: (laps[i].track_name, laps[i].car_model or laps[i].car_name, i) if i in laps else ("", "", i)):
        lap = laps.get(lap_id)
        if lap is None:
            skipped.append({"lap_id": lap_id, "reason": "not_found"})
        elif lap.review_status not in OPEN_STATES and not (decision == "clear" and has_whole_seconds_hint(lap)):
            skipped.append({"lap_id": lap_id, "reason": "not_open"})
        else:
            try:
                records += apply_review(db, lap, decision, note, extra={"batch": True, "batch_size": len(ids)})
                done.append(lap_id)
            except ReviewError as exc:
                skipped.append({"lap_id": lap_id, "reason": exc.code.lower()})
    return {"done": done, "skipped": skipped, "records": records}


# ---------------------------------------------------------------- groups

def lap_findings(lap: Lap) -> List[dict]:
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    return [f for f in (validation.get("findings") or []) + (validation.get("linked") or []) if isinstance(f, dict)]


def _reasons(lap: Lap) -> List[dict]:
    """The findings that send the lap to review (not "info"), with their place."""
    return [f for f in lap_findings(lap) if f.get("severity") not in (None, track_limits.INFO)]


def _place(lap: Lap) -> Optional[float]:
    """Where on the lap the first located reason is (metres)."""
    ats = [float(f["at"]) for f in _reasons(lap) if isinstance(f.get("at"), (int, float))]
    return min(ats) if ats else None


def review_groups(db: Session, limit: int = 500) -> dict:
    """Open laps (held + pending) grouped by session, then by place. A lap belongs to ONE group: that
    of its first located reason. Newest session first."""
    laps = (db.query(Lap).filter(Lap.review_status.in_(OPEN_STATES))
            .order_by(Lap.driver_id, Lap.track_name, Lap.car_model, Lap.session_type, Lap.recorded_at, Lap.id)
            .limit(limit).all())
    names = dict(db.query(Driver.id, Driver.display_name).filter(Driver.id.in_({l.driver_id for l in laps})).all()) if laps else {}
    sessions: List[List[Lap]] = []
    for lap in laps:
        if sessions:
            last = sessions[-1][-1]
            if ((last.driver_id, last.track_name, last.car_model, last.session_type)
                    == (lap.driver_id, lap.track_name, lap.car_model, lap.session_type)
                    and (lap.recorded_at or 0) - (last.recorded_at or 0) <= SESSION_GAP_SECONDS):
                sessions[-1].append(lap)
                continue
        sessions.append([lap])
    out = []
    for n, session in enumerate(sessions):
        by_spot: Dict[Optional[int], List[Lap]] = {}
        for lap in session:
            at = _place(lap)
            by_spot.setdefault(None if at is None else int(at // SPOT_BIN_M), []).append(lap)
        first = session[0]
        for spot, members in sorted(by_spot.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
            places = sorted(p for p in (_place(l) for l in members) if p is not None)
            codes = sorted({f.get("code") for l in members for f in _reasons(l) if f.get("code")})
            out.append({
                "key": f"{n}:{'-' if spot is None else spot}",
                "session": {"driver_id": first.driver_id, "driver_name": names.get(first.driver_id, "(deleted driver)"),
                            "track_name": first.track_name, "car_model": first.car_model or first.car_name,
                            "session_type": first.session_type,
                            "started": min(l.recorded_at or 0 for l in session), "ended": max(l.recorded_at or 0 for l in session)},
                "spot_m": None if spot is None else [round(places[0]), round(places[-1])],
                "places_m": [round(p) for p in places],
                "codes": codes,
                "count": len(members),
                "held": sum(1 for l in members if l.review_status == HELD),
                "laps": [{"id": l.id, "lap_number": l.lap_number, "lap_time": l.lap_time, "review_status": l.review_status,
                          "uploaded_at": l.uploaded_at.isoformat() if l.uploaded_at else None,
                          "at": _place(l), "codes": sorted({f.get("code") for f in _reasons(l) if f.get("code")})}
                         for l in members],
            })
    out.sort(key=lambda g: (-g["session"]["ended"], g["key"]))
    return {"groups": out, "laps": len(laps), "limited": len(laps) >= limit}


# ---------------------------------------------------------------- automatic release

def auto_settings(db: Session) -> dict:
    on = db.get(AppSetting, AUTO_KEY)
    days = db.get(AppSetting, AUTO_DAYS_KEY)
    try:
        n = int(days.value) if days is not None else AUTO_DEFAULT_DAYS
    except ValueError:
        n = AUTO_DEFAULT_DAYS
    return {"enabled": bool(on is not None and on.value == "on"), "days": min(max(n, AUTO_MIN_DAYS), AUTO_MAX_DAYS),
            "default_days": AUTO_DEFAULT_DAYS}


def set_auto_settings(db: Session, enabled: bool, days: int) -> dict:
    if not AUTO_MIN_DAYS <= int(days) <= AUTO_MAX_DAYS:
        raise ReviewError("DAYS", f"days must be between {AUTO_MIN_DAYS} and {AUTO_MAX_DAYS}.")
    for key, value in ((AUTO_KEY, "on" if enabled else "off"), (AUTO_DAYS_KEY, str(int(days)))):
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    audit.append(db, "review.auto_release_set", actor="admin", request_id=current_request_id(),
                 detail={"enabled": bool(enabled), "days": int(days)})
    db.commit()
    return auto_settings(db)


def auto_release_reason(lap: Lap) -> Optional[str]:
    """None when the lap qualifies, else why not (for tests and the admin's explanation)."""
    if lap.review_status not in OPEN_STATES or not lap.is_valid:
        return "not_open"
    if lap.client_claimed_valid is False:
        return "client_invalid"
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    if validation.get("review") or validation.get("fair_play"):
        return "decided_or_fair_play"
    findings = lap_findings(lap)
    for f in findings:
        code = f.get("code")
        if (f.get("tier") or track_limits.tier_of(code)) == track_limits.TIER_LMU or code in POINT_CODES:
            return "lmu_finding"
    reasons = [f for f in findings if f.get("severity") not in (None, track_limits.INFO)]
    if not reasons or any(f.get("code") != "four_wheels_off" for f in reasons):
        return "other_reason"
    return None


def auto_release(db: Session, now: Optional[datetime] = None) -> dict:
    """Releases the qualifying laps older than the configured days (does nothing while the setting
    is off). Commits. Returns {"enabled", "days", "released": [lap ids]}."""
    settings = auto_settings(db)
    if not settings["enabled"]:
        return {**settings, "released": []}
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=settings["days"])).replace(tzinfo=None)
    candidates = (db.query(Lap).filter(Lap.review_status.in_(OPEN_STATES), Lap.is_valid.is_(True), Lap.uploaded_at <= cutoff)
                  .order_by(Lap.track_name, Lap.car_model, Lap.id).limit(MAX_BATCH).all())
    released = []
    for lap in candidates:
        if auto_release_reason(lap) is not None:
            continue
        reason = (f"auto release after {settings['days']} days: LMU counted the lap, no track-limits points, "
                  f"only four_wheels_off")
        try:
            apply_review(db, lap, "clear", reason, actor="system",
                         extra={"auto": True, "days": settings["days"]}, review_extra={"auto": True})
            released.append(lap.id)
        except ReviewError:
            continue
    if released:
        db.commit()
        logger.info("Review: %d laps released automatically (after %d days)", len(released), settings["days"])
    return {**settings, "released": released}


# ---------------------------------------------------------------- data hints (V1.0.5)

HINT_CODE = "lap_time_whole_seconds"


def has_whole_seconds_hint(lap: Lap) -> bool:
    """The lap carries the whole-seconds warning and no admin has looked at it yet."""
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    return (not validation.get("review") and lap.review_status not in (QUARANTINED, "invalidated")
            and any(f.get("code") == HINT_CODE for f in lap_findings(lap)))


def whole_second_laps(db: Session, limit: int = 200) -> List[dict]:
    """Valid laps with the warning "lap time exactly whole seconds" (lap_decision._whole_seconds) that no
    admin decided yet. The database pre-selects by the lap time; the finding decides."""
    rows = (db.query(Lap).filter(Lap.is_valid.is_(True),
                                 sa.func.abs(Lap.lap_time - sa.func.round(Lap.lap_time)) < 0.0006)
            .order_by(Lap.id.desc()).limit(2000).all())
    laps = [lap for lap in rows if has_whole_seconds_hint(lap)][:limit]
    names = dict(db.query(Driver.id, Driver.display_name).filter(Driver.id.in_({l.driver_id for l in laps})).all()) if laps else {}
    out = []
    for lap in laps:
        finding = next(f for f in lap_findings(lap) if f.get("code") == HINT_CODE)
        out.append({"id": lap.id, "driver_name": names.get(lap.driver_id), "track_name": lap.track_name,
                    "car_model": lap.car_model or lap.car_name, "lap_time": lap.lap_time,
                    "review_status": lap.review_status, "detail": finding.get("detail") or {}})
    return out
