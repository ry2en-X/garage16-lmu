"""
review.py — the admin's review of held/pending laps (V1.0.5).

  apply_review      one decision on one lap (clear / invalidate / further: V1.1.2, counts and stays marked), shared by the single endpoint, the batch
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

import contextlib
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence

import sqlalchemy as sa
from sqlalchemy.orm import Session

from server.core.database import acquire_record_lock
from server.core.models import AppSetting, Driver, Lap
from server.core.request_context import current_request_id
from server.laps import scoring, track_limits
from server.laps.official import HELD, NOT_SCORED, QUARANTINED
from server.laps.records import evaluate_and_record
from server.laps.scoring import OPEN_STATES, lap_findings
from server.ops import audit

logger = logging.getLogger("garage16.review")

AUTO_KEY = "review_auto_release"
AUTO_DAYS_KEY = "review_auto_release_days"
AUTO_DEFAULT_DAYS = 7
AUTO_MIN_DAYS, AUTO_MAX_DAYS = 1, 90

SPOT_BIN_M = 150.0               # findings closer than this (by lap distance) are "the same place"
SESSION_GAP_SECONDS = 15 * 60    # a pause longer than this starts a new session (lap_insights.SESSION_GAP_SECONDS)
MAX_BATCH = 300                  # the admin's batch decision (one request); the automatic release has no such limit

# codes that mean "LMU itself saw something": never released automatically, whatever their severity
POINT_CODES = frozenset({"track_limits_points", "late_track_limits", "track_limits_points_previous_lap",
                         "penalty_added", "client_invalid", "client_invalid_unexplained"})


FURTHER = "further"


def public_validation(validation) -> Optional[dict]:
    """V1.1.2: the stored verdict without what is meant for the admin (his note, why a file was set aside)."""
    if not isinstance(validation, dict):
        return validation
    out = {k: v for k, v in validation.items() if k not in ("quarantine", "quarantine_history")}
    if isinstance(out.get("review"), dict):
        out["review"] = {k: v for k, v in out["review"].items() if k != "note"}
    return out


def note_of(lap: Lap) -> Optional[str]:
    """V1.1.2: the admin's reason, for the driver whose lap it is."""
    entry = lap.validation.get("review") if isinstance(lap.validation, dict) else None
    return entry.get("note") if isinstance(entry, dict) else None


class ReviewError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ---------------------------------------------------------------- the decision

def apply_review(db: Session, lap: Lap, decision: str, note: str = "", *, actor: str = "admin",
                 extra: Optional[dict] = None, review_extra: Optional[dict] = None) -> List[str]:
    """clear | invalidate | further (V1.1.2: the lap counts for now and stays in the queue) one lap, in the caller's transaction (the caller commits). Returns the
    record types the clearing created. Raises ReviewError for a quarantined lap."""
    if lap.review_status == QUARANTINED:
        raise ReviewError("QUARANTINED", "The lap's file failed its integrity check — verify and release it first.")
    previous = lap.review_status
    records = []
    if decision == FURTHER and not lap.is_valid:
        raise ReviewError("INVALID_LAP", "An invalid lap cannot count for now.")
    if decision in ("clear", FURTHER):
        lap.review_status = "cleared" if decision == "clear" else "pending"
        if previous in (HELD, NOT_SCORED) and lap.is_valid:
            db.flush()
            acquire_record_lock(db, lap.track_name, lap.car_model or lap.car_name)
            records = evaluate_and_record(db, lap)
    else:
        lap.review_status = "invalidated"
        lap.is_valid = False
        lap.invalid_reason = [f"admin review: {note}" if note else "admin review: track limits"]
        db.flush()
        acquire_record_lock(db, lap.track_name, lap.car_model or lap.car_name)    # before the audit log's lock
    verdict = dict(lap.validation or {})
    verdict["review"] = {"decision": decision, "note": note or None, "at": datetime.now(timezone.utc).isoformat(),
                         "records": [e.record_type for e in records], **(review_extra or {})}
    lap.validation = verdict
    db.add(lap)
    audit.append(db, "lap.reviewed", actor=actor, lap_id=lap.id, driver_id=lap.driver_id,
                 request_id=current_request_id(),
                 detail={"decision": decision, "previous": previous, "note": note or None,
                         "records": [e.record_type for e in records], **(extra or {})})
    if decision == "invalidate":
        scoring.best_lost(db, lap, "reviewed", actor=actor)
    return [e.record_type for e in records]


def decide_many(db: Session, lap_ids: Sequence[int], decision: str, note: str = "") -> dict:
    """The batch decision: every lap gets its own audit event ("batch": true). Laps that do not wait
    for a decision, do not exist or are quarantined are skipped (and listed), not an error."""
    ids = list(dict.fromkeys(int(i) for i in lap_ids))[:MAX_BATCH]
    # V1.0.6 (A6): lock the rows first (in id order) and read them again: a lap that the automatic release decided
    # a moment ago is then "not open" here instead of being decided twice
    laps = ({lap.id: lap for lap in db.query(Lap).filter(Lap.id.in_(ids)).order_by(Lap.id).with_for_update()
             .populate_existing().all()} if ids else {})
    # every record lock before the first audit event: an upload takes them in this order too
    for track, car in sorted({(lap.track_name, lap.car_model or lap.car_name) for lap in laps.values()}):
        acquire_record_lock(db, track, car)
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


# ---------------------------------------------------------------- the driver's own news (desktop client)

NEWS_LAG_S = 60          # a decision gets its time shortly before its commit: only what is older than this is told
NEWS_LAPS = 1000         # decided laps looked at, newest first


def _moment(text) -> Optional[datetime]:
    try:
        at = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def review_news(db: Session, driver_id: int, since: Optional[str], now: Optional[datetime] = None) -> dict:
    """V1.0.7: the driver's open laps (their number) and the decisions in (since, until]. Without a usable `since`
    only the starting point `until` is given, so that a new client is not told months of old decisions."""
    until = (now or datetime.now(timezone.utc)) - timedelta(seconds=NEWS_LAG_S)
    waiting = db.query(sa.func.count(Lap.id)).filter(Lap.driver_id == driver_id, Lap.review_status.in_(OPEN_STATES)).scalar() or 0
    start = _moment(since) if since else None
    decisions = []
    if start is not None:
        rows = (db.query(Lap.id, Lap.lap_number, Lap.track_name, Lap.lap_time, Lap.validation)
                .filter(Lap.driver_id == driver_id, Lap.review_status.in_(("cleared", "invalidated")))
                .order_by(Lap.id.desc()).limit(NEWS_LAPS).all())
        for row in rows:
            entry = row.validation.get("review") if isinstance(row.validation, dict) else None
            at = _moment(entry.get("at")) if isinstance(entry, dict) else None
            if at is not None and start < at <= until:
                records = entry.get("records") if isinstance(entry.get("records"), list) else []
                decisions.append((at, {"lap_id": row.id, "decision": entry.get("decision"), "at": at.isoformat(),
                                       "lap_number": row.lap_number, "track_name": row.track_name, "lap_time": row.lap_time,
                                       "garage16_best": "WR" in records, "personal_best": "PR" in records}))
        until = max(until, start)        # never backwards
    return {"waiting": waiting, "until": until.isoformat(), "decisions": [d for _, d in sorted(decisions, key=lambda x: (x[0], x[1]["lap_id"]))]}


# ---------------------------------------------------------------- groups

def _reasons(lap: Lap) -> List[dict]:
    """The findings that send the lap to review (not "info"), with their place."""
    return [f for f in lap_findings(lap) if f.get("severity") not in (None, track_limits.INFO)]


def is_further(lap: Lap) -> bool:
    entry = lap.validation.get("review") if isinstance(lap.validation, dict) else None
    return lap.review_status == "pending" and isinstance(entry, dict) and entry.get("decision") == FURTHER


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
                          "further": is_further(l), "at": _place(l), "codes": sorted({f.get("code") for f in _reasons(l) if f.get("code")})}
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


AUTO_BLOCK = 200                 # candidates read per block (V1.0.6: block after block, until all are checked)
AUTO_LOCK_ID = 0x47313606        # PostgreSQL advisory lock "an automatic release is running" (any worker, manual run)

_local_run = threading.Lock()    # the same for SQLite / one process (a single file database has one writer anyway)


@contextlib.contextmanager
def _single_run():
    """One automatic release at a time, across workers: a PostgreSQL session advisory lock on its own
    connection (released when the run ends or the process dies), else a process lock. Yields False
    when another run holds it — that run does the work. The lock only saves duplicate work: the per-lap
    check (SELECT ... FOR UPDATE, then the rules again) is what makes a double release impossible."""
    from server.core.database import engine

    if engine.dialect.name != "postgresql":
        got = _local_run.acquire(blocking=False)
        try:
            yield got
        finally:
            if got:
                _local_run.release()
        return
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        got = bool(conn.execute(sa.text("SELECT pg_try_advisory_lock(:k)"), {"k": AUTO_LOCK_ID}).scalar())
        try:
            yield got
        finally:
            if got:
                conn.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": AUTO_LOCK_ID})


def _release_one(db: Session, lap_id: int, settings: dict) -> Optional[bool]:
    """One lap in its own short transaction. True = released, False = no longer qualifies (an admin
    decided meanwhile, the lap changed), None = failed (rolled back). The row is locked FIRST and the
    rules are checked on what the lock returns, so a decision committed by an admin in the meantime is
    never overwritten, and two runs can never release (and audit) the same lap twice."""
    try:
        lap = (db.query(Lap).filter(Lap.id == lap_id).with_for_update().populate_existing().one_or_none())
        if lap is None or auto_release_reason(lap) is not None:
            db.rollback()
            return False
        reason = (f"auto release after {settings['days']} days: LMU counted the lap, no track-limits points, "
                  f"only four_wheels_off")
        apply_review(db, lap, "clear", reason, actor="system",
                     extra={"auto": True, "days": settings["days"]}, review_extra={"auto": True})
        db.commit()
        return True
    except Exception as exc:  # noqa: BLE001 — one lap must not end the run
        db.rollback()
        logger.warning("Review: automatic release of lap %s failed: %s", lap_id, exc)
        return None


def auto_release(db: Session, now: Optional[datetime] = None, *, max_blocks: Optional[int] = None,
                 stop: Optional[threading.Event] = None, pause_s: float = 0.0,
                 block_size: int = AUTO_BLOCK) -> dict:
    """Releases the qualifying laps older than the configured days (does nothing while the setting is off —
    then not even the laps are read). V1.0.6: ALL candidates are checked, in blocks of `block_size` by lap id
    (a lap that does not qualify is passed over, it never holds up the ones behind it), every lap in its own
    short transaction. `max_blocks` limits one call (the admin list uses one block), `stop` ends the run
    between two laps (shutdown), `pause_s` leaves room for the server between blocks.
    Returns {"enabled", "days", "released": [lap ids], "checked", "failed", "complete", "busy"}:
    `complete` False = stopped early or cut by max_blocks (more candidates may be waiting), `busy` True =
    another run is going on right now (nothing was done here)."""
    settings = auto_settings(db)
    out = {**settings, "released": [], "checked": 0, "failed": 0, "complete": True, "busy": False}
    if not settings["enabled"]:
        return out
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=settings["days"])).replace(tzinfo=None)
    db.rollback()   # the settings read is over; the laps below each get their own transaction
    def stopping() -> bool:
        return stop is not None and stop.is_set()

    with _single_run() as mine:
        if not mine:
            return {**out, "busy": True}
        last_id = blocks = 0
        while True:
            if stopping() or (max_blocks is not None and blocks >= max_blocks):
                out["complete"] = False
                break
            if blocks and not auto_settings(db)["enabled"]:    # switched off while the run is going
                db.rollback()
                out["complete"] = False
                break
            rows = (db.query(Lap.id, Lap.review_status, Lap.is_valid, Lap.client_claimed_valid, Lap.validation)
                    .filter(Lap.id > last_id, Lap.review_status.in_(OPEN_STATES), Lap.is_valid.is_(True),
                            Lap.uploaded_at <= cutoff)
                    .order_by(Lap.id).limit(block_size).all())
            db.rollback()
            if not rows:
                break
            blocks += 1
            last_id = rows[-1].id
            for row in rows:
                if stopping():
                    out["complete"] = False
                    break
                out["checked"] += 1
                if auto_release_reason(row) is not None:   # cheap pre-check on what was read; the real one is locked
                    continue
                result = _release_one(db, row.id, settings)
                if result:
                    out["released"].append(row.id)
                elif result is None:
                    out["failed"] += 1
            if not out["complete"] or len(rows) < block_size:
                break
            if pause_s:
                time.sleep(pause_s)
    if out["released"]:
        logger.info("Review: %d laps released automatically (after %d days)%s", len(out["released"]),
                    settings["days"], "" if out["complete"] else " — more candidates are waiting")
    return out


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
