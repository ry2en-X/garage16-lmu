"""
server/api/v1/admin.py — Moderation endpoints.

Auth model, two levels:
  * the head admin: GARAGE16_ADMIN_TOKEN (require_admin). May do everything. Operator access, not a driver identity.
  * V1.2.1.1, an admin: a driver the head admin appointed (Driver.is_admin). He opens the admin area with his own
    account (server/api/v1/admin_accounts.py) and may only decide about laps and reports (require_reviewer), never about
    his own. The audit log names him ("admin:<driver id>").
An endpoint is the head admin's unless it says require_reviewer: a new one is closed to the others by default.

If GARAGE16_ADMIN_TOKEN is unset, every endpoint here 503s rather than
either being silently open or silently protected by a guessable default.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.accounts import client_versions
from server.accounts.driver_lifecycle import delete_driver_rows
from server.accounts.sessions import SESSION_COOKIE_NAME, get_driver_for_session_token
from server.accounts.team_lifecycle import (
    TeamOwnershipConflict,
    resolve_owned_teams_before_driver_deletion,
)
from server.analysis import sample
from server.catalog import car_identity
from server.core.client_ip import client_ip, limit_address
from server.core.config import MIN_ADMIN_TOKEN_LENGTH, settings
from server.core.database import get_db
from server.core.models import CarAlias, Driver, Lap, LapReport, RaceRuleSet, Session as WebSession
from server.core.rate_limit import count_key, key_blocked, key_refusal
from server.core.request_context import current_request_id, set_admin
from server.core.security import hash_token, secret_matches
from server.laps import integrity, review, scoring, track_limits
from server.laps.official import HELD, QUARANTINED
from server.laps.schemas import (
    AdminDriverOut,
    AdminInvalidateRequest,
    AdminLapReportOut,
    AdminLapSummary,
    AdminAutoRelease,
    AdminOwnRules,
    AdminLockRequest,
    AdminReviewBatch,
    AdminReviewCleanup,
    AdminReviewDecision,
    RaceRuleSetIn,
    RaceRuleSetOut,
)
from server.ops import audit
from server.ops.write_lock import RETRY_AFTER_S, MaintenanceActive, writing

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger("garage16.admin")


ADMIN_BUCKET = "admin_token"
_TOO_MANY_TOKENS = "Too many wrong admin tokens from this address. Try again later."


def require_admin(request: Request, x_admin_token: Optional[str] = Header(None)) -> None:
    """V1.0.9: compared in constant time, and WRONG tokens are limited per address (GARAGE16_RATELIMIT_ADMINTOKEN_MAX
    in _WINDOW seconds). Right ones never count.

    Once an address used up its attempts it gets 429. A right token of at least MIN_ADMIN_TOKEN_LENGTH characters
    still gets in: nobody guesses it, and otherwise a stranger behind the same address (or everybody, when the proxy
    hides the visitors' addresses) could keep the owner out. A shorter token has to wait for the end of the window,
    because for a guessable one the limit is only worth something if the right guess waits too."""
    if settings.admin_token is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Admin endpoints are disabled — GARAGE16_ADMIN_TOKEN is not set.",
        )
    address = client_ip(request)
    key = f"ip:{limit_address(address)}"
    right = secret_matches(x_admin_token, settings.admin_token)
    blocked = key_blocked(ADMIN_BUCKET, key)
    if right and (not blocked or settings.admin_token_problem() is None):
        return
    if blocked:
        raise key_refusal(ADMIN_BUCKET, key, _TOO_MANY_TOKENS)
    if x_admin_token:                          # a request without any token is no guess
        count_key(ADMIN_BUCKET, key)
        # Never the token itself, not even a part of it: it may be the right one with a typing error
        logger.warning("Admin access refused: wrong admin token from %s%s", address,
                       " (last attempt, this address now has to wait)" if key_blocked(ADMIN_BUCKET, key) else "",
                       extra={"request_id": current_request_id()})
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid or missing admin token.")


def _opened_by(db: Session, session_cookie: Optional[str]) -> Driver:
    """The appointed admin behind this browser session, or 403. Asked on every request: taking the right away, locking the
    account and signing out work at once."""
    found = db.query(WebSession).filter(WebSession.session_token_hash == hash_token(session_cookie)).one_or_none() if session_cookie else None
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    driver = get_driver_for_session_token(db, session_cookie) if found is not None else None
    if driver is None or not driver.is_admin or found.admin_until is None or found.admin_until <= now:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "admin_closed", "message": "Open the admin area with your account again."})
    return driver


def require_reviewer(request: Request, x_admin_token: Optional[str] = Header(None), x_admin_session: Optional[str] = Header(None),
                     session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME), db: Session = Depends(get_db)) -> None:
    """The head admin, or an appointed admin with an opened browser session. The header X-Admin-Session has to be there:
    another website cannot send it along with somebody's cookie."""
    if x_admin_token or not x_admin_session:
        return require_admin(request, x_admin_token)
    driver = _opened_by(db, session_cookie)
    request.state.driver_id = request.state.admin_id = driver.id
    set_admin(driver.id)


def _not_his_own(request: Request, *driver_ids: Optional[int]) -> None:
    """An appointed admin never decides about his own laps, nor about a report he made or that is about him."""
    admin_id = getattr(request.state, "admin_id", None)
    if admin_id is not None and admin_id in driver_ids:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "own_lap", "message": "Another admin has to decide about your own laps and reports."})


def _lap_summary(lap: Lap, driver_name: str) -> AdminLapSummary:
    return AdminLapSummary(
        id=lap.id, driver_id=lap.driver_id, driver_name=driver_name,
        track_name=lap.track_name, car_name=lap.car_name, car_class=lap.car_class, car_model=lap.car_model,
        lap_time=lap.lap_time, is_valid=lap.is_valid, invalid_reason=lap.invalid_reason,
        client_claimed_valid=lap.client_claimed_valid, uploaded_at=lap.uploaded_at.isoformat(),
        validation=lap.validation, review_status=lap.review_status,
        car_model_raw=lap.car_model_raw, car_identity_source=lap.car_identity_source,
    )


@router.get("/access", dependencies=[Depends(require_reviewer)])
def admin_access(request: Request) -> dict:
    """V1.0.9: what is weak about the admin access itself, for the notice on every admin page. "short": the token has
    fewer than MIN_ADMIN_TOKEN_LENGTH characters. V1.1 "placeholder_settings": .env lines that still hold a
    placeholder from a guide. Only for somebody who has the token. V1.2.1.1 "role": head | admin (an appointed one, who
    learns nothing about the token)."""
    if getattr(request.state, "admin_id", None) is not None:
        return {"role": "admin", "token_problem": None, "min_length": MIN_ADMIN_TOKEN_LENGTH, "placeholder_settings": []}
    return {"role": "head", "token_problem": settings.admin_token_problem(), "min_length": MIN_ADMIN_TOKEN_LENGTH,
            "placeholder_settings": settings.placeholder_settings}


@router.get("/reports", response_model=List[AdminLapReportOut], dependencies=[Depends(require_reviewer)])
def list_reports(
    unresolved_only: bool = True,
    db: Session = Depends(get_db),
) -> List[AdminLapReportOut]:
    query = db.query(LapReport)
    if unresolved_only:
        query = query.filter(LapReport.resolved_at.is_(None))
    reports = query.order_by(LapReport.created_at.desc()).limit(200).all()

    out = []
    for r in reports:
        lap = db.query(Lap).filter(Lap.id == r.lap_id).one_or_none()
        reporter = db.query(Driver).filter(Driver.id == r.reported_by_driver_id).one_or_none()
        if lap is None or reporter is None:
            continue  # lap or reporter deleted since the report was filed — nothing sensible to show
        lap_driver = db.query(Driver).filter(Driver.id == lap.driver_id).one_or_none()
        out.append(AdminLapReportOut(
            id=r.id,
            lap=_lap_summary(lap, lap_driver.display_name if lap_driver else "(deleted driver)"),
            reported_by_driver_id=r.reported_by_driver_id,
            reported_by_display_name=reporter.display_name,
            reason=r.reason,
            created_at=r.created_at.isoformat(),
            resolved_at=r.resolved_at.isoformat() if r.resolved_at else None,
            resolution=r.resolution,
        ))
    return out


@router.post("/reports/{report_id}/resolve", dependencies=[Depends(require_reviewer)])
def resolve_report(
    request: Request,
    report_id: int,
    resolution: str,
    db: Session = Depends(get_db),
) -> dict:
    report = db.query(LapReport).filter(LapReport.id == report_id).one_or_none()
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    _not_his_own(request, report.reported_by_driver_id, db.query(Lap.driver_id).filter(Lap.id == report.lap_id).scalar())
    report.resolved_at = datetime.now(timezone.utc)
    report.resolution = resolution
    db.add(report)
    audit.append(db, "report.resolved", actor="admin", lap_id=report.lap_id, request_id=current_request_id(),
                 detail={"report": report.id, "resolution": resolution[:100]})
    db.commit()
    return {"status": "ok"}


@router.get("/laps/{lap_id}", response_model=AdminLapSummary, dependencies=[Depends(require_reviewer)])
def get_lap(lap_id: int, db: Session = Depends(get_db)) -> AdminLapSummary:
    """The "View" action on a report, or standalone lap lookup for direct
    moderation outside of any report (§15's "Lap moderation: View,
    Invalidate")."""
    lap = db.query(Lap).filter(Lap.id == lap_id).one_or_none()
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found.")
    driver = db.query(Driver).filter(Driver.id == lap.driver_id).one_or_none()
    return _lap_summary(lap, driver.display_name if driver else "(deleted driver)")


@router.patch("/laps/{lap_id}/invalidate", dependencies=[Depends(require_reviewer)])
def invalidate_lap(
    request: Request,
    lap_id: int,
    body: AdminInvalidateRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Soft-invalidate a lap: flips is_valid to False with a recorded
    reason. Deliberately does NOT delete the row or its RecordEvents —
    per the architecture decision (see records.py), leaderboards and
    records are derived live from Lap.is_valid, so this alone removes the
    lap from leaderboards/records on the next query. No CurrentRecord
    table to reconcile, no re-computation step needed."""
    lap = db.query(Lap).filter(Lap.id == lap_id).one_or_none()
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found.")
    _not_his_own(request, lap.driver_id)
    lap.is_valid = False
    lap.invalid_reason = [f"admin: {body.reason}"]
    db.add(lap)
    scoring.best_lost(db, lap, "invalidated", actor="admin")
    audit.append(db, "lap.invalidated", actor="admin", lap_id=lap.id, driver_id=lap.driver_id,
                 request_id=current_request_id(), detail={"reason": body.reason})
    db.commit()
    return {"status": "ok", "lap_id": lap_id}


# ---------------------------------------------------------------- V0.9.3: track-limits review

@router.get("/review", response_model=List[AdminLapSummary], dependencies=[Depends(require_reviewer)])
def review_queue(
    status_filter: str = Query(default="pending", alias="status",
                               pattern="^(pending|held|quarantined|cleared|invalidated|not_scored)$"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> List[AdminLapSummary]:
    """Laps the check (server/laps/track_limits.py, server/laps/lap_decision.py) flagged for a human look.
    Each entry carries the verdict with every finding (what, where on the lap, which signal).

    "pending" lists every lap waiting for a decision — "held" (REVIEW: not official until
    cleared) and the older "pending" ones (counting provisionally, flagged before V0.9.9).
    "held" / "quarantined" (integrity failures, see GET /admin/integrity) list only those, "not_scored" the laps nobody has to
    look at (server/laps/scoring.py)."""
    wanted = ("pending", HELD) if status_filter == "pending" else (status_filter,)
    laps = (
        db.query(Lap).filter(Lap.review_status.in_(wanted))
        .order_by(Lap.uploaded_at.desc()).limit(limit).all()
    )
    names = dict(db.query(Driver.id, Driver.display_name).filter(Driver.id.in_({lap.driver_id for lap in laps})).all()) if laps else {}
    return [_lap_summary(lap, names.get(lap.driver_id, "(deleted driver)")) for lap in laps]


@router.post("/laps/{lap_id}/review", dependencies=[Depends(require_reviewer)])
def review_lap(request: Request, lap_id: int, body: AdminReviewDecision, db: Session = Depends(get_db)) -> dict:
    """clear: the lap stays valid and leaves the queue. further (V1.1.2): the lap counts for now and
    stays in the queue, marked. invalidate: same effect as
    PATCH /laps/{id}/invalidate (leaderboards and records follow live), with the
    review's findings as the reason.

    Clearing a HELD lap makes it official — its record events (PR / WR / TEAM_BEST,
    Discord) are evaluated now, against the laps that count at this moment, under the same lock
    as an upload. A quarantined lap cannot be cleared here: its file must verify first
    (POST /admin/laps/{id}/integrity). Every decision is written to the audit log."""
    # V1.0.6 (A6): the row is locked first and read again (populate_existing), like the automatic release does — an
    # admin who read the lap before a release finished would otherwise decide on stale data (record events twice)
    lap = db.query(Lap).filter(Lap.id == lap_id).with_for_update().populate_existing().one_or_none()
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found.")
    _not_his_own(request, lap.driver_id)
    try:
        records = review.apply_review(db, lap, body.decision, (body.note or "").strip())
    except review.ReviewError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": exc.code, "message": exc.message})
    db.commit()
    return {"status": "ok", "lap_id": lap_id, "review_status": lap.review_status, "records": records}


# ---------------------------------------------------------------- V1.0.5: review in bulk, map, automatic release

@router.get("/review/groups", dependencies=[Depends(require_reviewer)])
def review_groups(db: Session = Depends(get_db)) -> dict:
    """The open laps (held + pending) grouped by session and by the place on the track, with the
    automatic-release setting. Opening this list also runs one block of the automatic release when it is
    switched on (it is off by default) — `auto_released` lists the laps it released just now. V1.0.6: the
    release itself is a background task of the server (server/ops/background.py) that goes through all
    candidates; this is only the quick look when the admin comes by."""
    auto = review.auto_release(db, max_blocks=1)
    return {**review.review_groups(db), "auto_release": {"enabled": auto["enabled"], "days": auto["days"],
                                                         "default_days": review.AUTO_DEFAULT_DAYS},
            "auto_released": auto["released"], "data_hints": review.whole_second_laps(db), "own_rules": _own_rules(db)}


def _own_rules(db: Session) -> dict:
    on = scoring.own_rules_on(db)
    return {"enabled": on, "laps": len(scoring.own_rules_laps(db, not on))}


@router.get("/review/own-rules", dependencies=[Depends(require_admin)])
def review_own_rules_get(db: Session = Depends(get_db)) -> dict:
    """V1.2: are Garage16's own track-limits measurements (four wheels off, beyond the edge) on, and how many laps would the
    switch change (`laps`)? LMU's own signals always apply."""
    return _own_rules(db)


@router.put("/review/own-rules", dependencies=[Depends(require_admin)])
def review_own_rules_set(body: AdminOwnRules, db: Session = Depends(get_db)) -> dict:
    """Switches them and judges the laps concerned again, at once. `changed`: how many."""
    changed = scoring.set_own_rules(db, body.enabled) if body.enabled != scoring.own_rules_on(db) else []
    db.commit()
    return {**_own_rules(db), "changed": len(changed)}


@router.post("/review/batch", dependencies=[Depends(require_reviewer)])
def review_batch(request: Request, body: AdminReviewBatch, db: Session = Depends(get_db)) -> dict:
    """One decision (clear | invalidate) for a list of laps, e.g. a group of the groups view. Each lap
    gets its own audit event (detail.batch = true). Laps that do not wait for a decision are skipped."""
    _not_his_own(request, *db.execute(select(Lap.driver_id).where(Lap.id.in_(body.lap_ids)).distinct()).scalars())
    out = review.decide_many(db, body.lap_ids, body.decision, (body.note or "").strip())
    db.commit()
    return {"status": "ok", **out}


@router.get("/review/cleanup", dependencies=[Depends(require_admin)])
def review_cleanup_preview(db: Session = Depends(get_db)) -> dict:
    """V1.1: the waiting laps that only left the track and are no best of their driver (server/laps/scoring.py).
    Changes nothing; `lap_ids` is what the POST then takes."""
    return scoring.cleanup_preview(db)


@router.post("/review/cleanup", dependencies=[Depends(require_admin)])
def review_cleanup_apply(body: AdminReviewCleanup, db: Session = Depends(get_db)) -> dict:
    """Takes the previewed laps out of the queue ("not_scored"). Only ever run by an admin."""
    out = scoring.cleanup_apply(db, body.lap_ids)
    db.commit()
    return {"status": "ok", **out}


@router.get("/review/auto-release", dependencies=[Depends(require_admin)])
def review_auto_release_get(db: Session = Depends(get_db)) -> dict:
    return review.auto_settings(db)


@router.put("/review/auto-release", dependencies=[Depends(require_admin)])
def review_auto_release_set(body: AdminAutoRelease, db: Session = Depends(get_db)) -> dict:
    try:
        return review.set_auto_settings(db, body.enabled, body.days)
    except review.ReviewError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.message)


@router.post("/review/auto-release/run", dependencies=[Depends(require_admin)])
def review_auto_release_run(db: Session = Depends(get_db)) -> dict:
    """Runs the automatic release now, over ALL candidates (nothing happens while it is switched off). Another
    run going on right now (the background task, a second admin) is not doubled: `busy` is then true."""
    return review.auto_release(db)


@router.get("/review/outline", dependencies=[Depends(require_reviewer)])
def review_outline(track_name: str = Query(min_length=1, max_length=200), db: Session = Depends(get_db)) -> dict:
    """The outline of a layout for the map of a review group (the one the circuit library draws)."""
    from server.api.v1.circuits import circuit_outline
    return circuit_outline(track_name=track_name, viewer=None, db=db, _rl=None)


# ---------------------------------------------------------------- V0.9.9: integrity + audit

@router.get("/integrity", dependencies=[Depends(require_admin)])
def integrity_overview(limit: int = Query(default=200, ge=1, le=1000), db: Session = Depends(get_db)) -> dict:
    """Quarantined laps (what was found, when, with which request id), how many laps are signed
    with the current key, and the audit chain head. A full check of every file:
    scripts/ops/integrity_check.py (docs/RUNBOOKS.md)."""
    rows = (db.query(Lap).filter(Lap.review_status == QUARANTINED)
            .order_by(Lap.id.desc()).limit(limit).all())
    names = dict(db.query(Driver.id, Driver.display_name).filter(Driver.id.in_({r.driver_id for r in rows})).all()) if rows else {}
    total = db.query(func.count(Lap.id)).scalar() or 0
    unsigned = db.query(func.count(Lap.id)).filter(Lap.integrity_mac.is_(None)).scalar() or 0
    return {
        "quarantined": [{"lap_id": r.id, "driver_id": r.driver_id, "driver_name": names.get(r.driver_id),
                         "track_name": r.track_name, "lap_time": r.lap_time,
                         "quarantine": (r.validation or {}).get("quarantine")} for r in rows],
        "laps": total, "unsigned": unsigned, "audit_head": audit.head(db),
    }


@router.post("/laps/{lap_id}/integrity", dependencies=[Depends(require_admin)])
def verify_lap_integrity(lap_id: int, release: bool = Query(False), note: Optional[str] = Query(None, max_length=500),
                         db: Session = Depends(get_db)) -> dict:
    """Checks one lap's file now (full hash, no cache). A failure quarantines the lap (if it is
    not yet); with release=true a quarantined lap whose file verifies again returns to the state it
    had before (review status kept from then)."""
    lap = db.query(Lap).filter(Lap.id == lap_id).one_or_none()
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found.")
    result = integrity.verify(lap)
    request_id = current_request_id()
    released = False
    if result.quarantine:
        integrity.quarantine(db, lap, result, actor="admin", request_id=request_id)
    elif release and lap.review_status == QUARANTINED and result.ok:
        integrity.release(db, lap, actor="admin", note=note, request_id=request_id)
        released = True
    db.commit()
    return {"lap_id": lap_id, "result": result.as_dict(), "review_status": lap.review_status, "released": released}


class SampleIn(BaseModel):
    laps: List[int] = Field(max_length=2)


@router.get("/sample", dependencies=[Depends(require_admin)])
def sample_get(db: Session = Depends(get_db)) -> dict:
    return {"laps": list(sample.sample_laps(db))}


@router.put("/sample", dependencies=[Depends(require_admin)])
def sample_set(body: SampleIn, db: Session = Depends(get_db)) -> dict:
    """V1.2.1.1: the two laps visitors may open without an account (server/analysis/sample.py); [] takes them away."""
    ids = sample.set_sample(db, tuple(body.laps))
    audit.append(db, "sample.set", actor="admin", request_id=current_request_id(), detail={"laps": list(ids)})
    db.commit()
    return {"laps": list(ids)}


@router.get("/audit", dependencies=[Depends(require_admin)])
def audit_events(lap_id: Optional[int] = Query(None), kind: Optional[str] = Query(None, max_length=40),
                 request_id: Optional[str] = Query(None, max_length=64),
                 limit: int = Query(default=200, ge=1, le=2000), db: Session = Depends(get_db)) -> dict:
    """The audit log, newest first, filtered by lap, kind or request id."""
    from server.core.models import AuditEvent

    query = db.query(AuditEvent)
    if lap_id is not None:
        query = query.filter(AuditEvent.lap_id == lap_id)
    if kind:
        query = query.filter(AuditEvent.kind == kind)
    if request_id:
        query = query.filter(AuditEvent.request_id == request_id)
    rows = query.order_by(AuditEvent.id.desc()).limit(limit).all()
    who = {int(r.actor[6:]) for r in rows if r.actor.startswith("admin:") and r.actor[6:].isdigit()}
    names = {f"admin:{i}": name for i, name in db.execute(select(Driver.id, Driver.display_name).where(Driver.id.in_(who)))} if who else {}
    return {"events": [{"id": r.id, "at": r.created_at.isoformat() if r.created_at else None, "kind": r.kind,
                        "actor": r.actor, "actor_name": names.get(r.actor), "lap_id": r.lap_id, "driver_id": r.driver_id, "request_id": r.request_id,
                        "detail": r.detail} for r in rows],
            "head": audit.head(db)}


@router.get("/audit/verify", dependencies=[Depends(require_admin)])
def audit_verify(db: Session = Depends(get_db)) -> dict:
    """Recomputes the whole audit chain (server/ops/audit.py). ok=false names the first broken row."""
    return audit.verify_db(db)


@router.get("/track-limits/rules", dependencies=[Depends(require_reviewer)])
def track_limits_rules() -> dict:
    """Every track-limits rule with its tier (LMU verdict / Garage16 rule /
    heuristic), its effect and whether its meaning is confirmed — plus which heuristics this
    server lets invalidate (GARAGE16_TRACK_LIMITS_INVALIDATING; default: none)."""
    from server.laps.lap_check import promoted_codes

    promoted = promoted_codes()
    rules = track_limits.rules_table()
    for rule in rules:
        rule["effect"] = track_limits.severity_of(rule["code"], promoted)
    return {"version": track_limits.TRACK_LIMITS_VERSION, "rules": rules, "invalidating_heuristics": sorted(promoted)}


@router.get("/car-identity", dependencies=[Depends(require_admin)])
def car_identity_overview(db: Session = Depends(get_db)) -> dict:
    """What the server has learned about car models (server/catalog/car_identity.py): every
    alias with how often the game confirmed it, conflicts (two models reported for one
    veh_filename group — never used), and how the laps' identities were decided."""
    aliases = db.query(CarAlias).order_by(CarAlias.canonical, CarAlias.alias_key).all()
    sources = dict(db.query(Lap.car_identity_source, func.count()).group_by(Lap.car_identity_source).all())
    # Identities real data must decide on (cut names, two veh models or classes)
    combos = (
        db.query(Lap.car_model, Lap.car_model_raw, Lap.car_class, func.count())
        .filter(Lap.car_model.is_not(None))
        .group_by(Lap.car_model, Lap.car_model_raw, Lap.car_class).all()
    )
    suspects = car_identity.identity_suspects(
        {"identity": model, "veh_file": raw, "car_class": cls, "laps": count} for model, raw, cls, count in combos)
    return {
        "aliases": [
            {"key": a.alias_key, "model": a.canonical, "source": a.source, "seen": a.seen_count,
             "conflict": bool(a.conflict), "conflict_with": a.conflict_with,
             "used": car_identity.alias_usable(a),
             "last_seen": a.last_seen.isoformat() if a.last_seen else None}
            for a in aliases
        ],
        "laps_by_source": {str(k): v for k, v in sources.items()},
        "suspects": suspects,
        "rules_version": car_identity.IDENTITY_RULES_VERSION,
    }


# ---------------------------------------------------------------------------
# Race rule sets for the Stint Analyzer's strategy calculator
# ---------------------------------------------------------------------------

MAX_RULE_SETS = 200


def _rule_set_or_404(db: Session, rule_set_id: int) -> RaceRuleSet:
    row = db.get(RaceRuleSet, rule_set_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule set not found.")
    return row


def _name_taken(db: Session, name: str, except_id: Optional[int] = None) -> bool:
    stmt = select(RaceRuleSet.id).where(func.lower(RaceRuleSet.name) == name.lower())
    if except_id is not None:
        stmt = stmt.where(RaceRuleSet.id != except_id)
    return db.execute(stmt).first() is not None


@router.get("/rule-sets", response_model=List[RaceRuleSetOut], dependencies=[Depends(require_admin)])
def list_rule_sets(db: Session = Depends(get_db)) -> list:
    return db.query(RaceRuleSet).order_by(RaceRuleSet.name).all()


@router.post("/rule-sets", response_model=RaceRuleSetOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def create_rule_set(body: RaceRuleSetIn, db: Session = Depends(get_db)) -> RaceRuleSet:
    if db.query(func.count(RaceRuleSet.id)).scalar() >= MAX_RULE_SETS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"At most {MAX_RULE_SETS} rule sets.")
    if _name_taken(db, body.name):
        raise HTTPException(status.HTTP_409_CONFLICT, "A rule set with this name exists already.")
    row = RaceRuleSet(name=body.name, description=body.description, track_name=body.track_name,
                      car_class=body.car_class, rules=body.rules.model_dump(exclude_none=True))
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/rule-sets/{rule_set_id}", response_model=RaceRuleSetOut, dependencies=[Depends(require_admin)])
def update_rule_set(rule_set_id: int, body: RaceRuleSetIn, db: Session = Depends(get_db)) -> RaceRuleSet:
    row = _rule_set_or_404(db, rule_set_id)
    if _name_taken(db, body.name, except_id=row.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "A rule set with this name exists already.")
    row.name, row.description, row.track_name, row.car_class = body.name, body.description, body.track_name, body.car_class
    row.rules = body.rules.model_dump(exclude_none=True)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/rule-sets/{rule_set_id}", dependencies=[Depends(require_admin)])
def delete_rule_set(rule_set_id: int, db: Session = Depends(get_db)) -> dict:
    row = _rule_set_or_404(db, rule_set_id)
    db.delete(row)
    db.commit()
    return {"status": "deleted", "id": rule_set_id}


@router.get("/drivers", response_model=List[AdminDriverOut], dependencies=[Depends(require_admin)])
def list_drivers(
    search: Optional[str] = Query(default=None, max_length=100),
    limit: int = 50,
    outdated: bool = Query(default=False, description="V1.0.6: only drivers whose last client version is below the latest"),
    db: Session = Depends(get_db),
) -> List[AdminDriverOut]:
    """§15 driver moderation needs a way to find a driver at all — there
    was no listing/search endpoint anywhere in the API before this one.
    Substring, case-insensitive (unlike GET /drivers/lookup's exact-match
    requirement — that endpoint is reachable by any signed-in driver and
    deliberately can't become a searchable directory; this one is gated
    by the operator admin token, a categorically different trust level).
    Includes email — see AdminDriverOut's docstring for why that's fine
    here specifically."""
    query = db.query(Driver)
    if search:
        query = query.filter(Driver.display_name.ilike(f"%{search.strip()}%"))
    if outdated:
        # V1.0.6 WP-2: decided before the limit, so the filter finds every outdated driver
        # (V1.0.6 WP-11, A7: also a driver whose last upload is current but who has an old PC connected)
        stale = [i for i, v in client_versions.overview(db).items() if client_versions.is_outdated(v)]
        query = query.filter(Driver.id.in_(stale or [0]))
    drivers = query.order_by(Driver.id).limit(min(limit, 200)).all()
    versions = client_versions.overview(db, [d.id for d in drivers])

    lap_counts = dict(
        db.execute(
            select(Lap.driver_id, func.count()).where(
                Lap.driver_id.in_([d.id for d in drivers])
            ).group_by(Lap.driver_id)
        ).all()
    ) if drivers else {}

    return [
        AdminDriverOut(
            driver_id=d.id, display_name=d.display_name, email=d.email,
            is_locked=d.is_locked, locked_reason=d.locked_reason,
            total_laps=lap_counts.get(d.id, 0), llm_access=bool(d.llm_access), is_admin=bool(d.is_admin),
            **versions.get(d.id, {}),
        )
        for d in drivers
    ]


@router.get("/client-versions", dependencies=[Depends(require_admin)])
def client_version_summary(db: Session = Depends(get_db)) -> dict:
    """V1.0.6 WP-2: who would be locked out if the minimum version were raised — by the current
    minimum and by the latest client version. Only drivers with a known version are counted;
    the others are listed apart (drivers_unknown)."""
    return client_versions.lockout_summary(db)


@router.post("/drivers/{driver_id}/lock", dependencies=[Depends(require_admin)])
def lock_driver(
    driver_id: int,
    body: AdminLockRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Blocks all future authenticated requests from this driver
    (get_current_driver checks is_locked) without touching their existing
    data or revoking+losing the token the way self-service revoke does —
    reversible via /unlock."""
    driver = db.query(Driver).filter(Driver.id == driver_id).one_or_none()
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    driver.is_locked = True
    driver.locked_reason = body.reason
    db.add(driver)
    db.commit()
    return {"status": "ok", "driver_id": driver_id}


@router.post("/drivers/{driver_id}/unlock", dependencies=[Depends(require_admin)])
def unlock_driver(driver_id: int, db: Session = Depends(get_db)) -> dict:
    driver = db.query(Driver).filter(Driver.id == driver_id).one_or_none()
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    driver.is_locked = False
    driver.locked_reason = None
    db.add(driver)
    db.commit()
    return {"status": "ok", "driver_id": driver_id}


@router.delete("/drivers/{driver_id}", dependencies=[Depends(require_admin)])
def delete_driver(
    driver_id: int,
    force: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    """Same cascade as the self-service DELETE /accounts/me — see that
    endpoint's docstring for the FK-ordering reasoning. This is the admin
    equivalent for e.g. GDPR/DSGVO erasure requests submitted outside the
    web UI (support email, etc.), or removing a banned cheater's data.

    Same team-ownership guard as the self-service endpoint —
    blocked (409) by default if this driver owns a team with other
    members. Unlike self-service, an admin can pass ?force=true to
    auto-transfer ownership to the next-earliest-joined member instead: a
    banned cheater won't come back to transfer it themselves, and an
    admin acting on a support/GDPR request needs a way to actually finish
    the deletion."""
    driver = db.query(Driver).filter(Driver.id == driver_id).one_or_none()
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")

    try:
        resolve_owned_teams_before_driver_deletion(db, driver_id, force=force)
    except TeamOwnershipConflict as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This driver owns a team with other members — retry with ?force=true to "
            f"auto-transfer ownership, or resolve manually first: {', '.join(t.name for t in exc.teams)}",
        ) from exc

    # Rows and files go together under the shared write lock (server/ops/write_lock.py) —
    # a backup running right now must not catch the rows deleted but the files still there
    try:
        with writing():
            telemetry_paths = delete_driver_rows(db, driver)

            for path_str in telemetry_paths:
                try:
                    Path(path_str).unlink(missing_ok=True)
                except OSError:
                    pass
    except MaintenanceActive:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "MAINTENANCE", "message": "A backup is running — try again in a few minutes."},
                            headers={"Retry-After": str(RETRY_AFTER_S)})

    return {"status": "ok", "driver_id": driver_id}


# ---------------------------------------------------------------------------
# Operations: upload outcomes and the database/file consistency
# ---------------------------------------------------------------------------

@router.get("/operations", dependencies=[Depends(require_admin)])
def operations(hours: int = Query(24, ge=1, le=24 * 30),
               client_version: Optional[str] = Query(None, max_length=32),
               outcome: Optional[str] = Query(None, pattern="^(accepted|duplicate|rejected|error)$"),
               request_id: Optional[str] = Query(None, max_length=64),
               db: Session = Depends(get_db)) -> dict:
    """Uploads of the last `hours`: per outcome, failure rate, the most common reasons, durations,
    per client version, the latest failures (each with its request id — the same id is in the
    server log and the client's X-Request-ID response header). Plus the analysis cache."""
    from server.analysis.analysis_cache import ANALYSIS_CACHE_VERSION, analysis_cache
    from server.analysis.lap_insights import INSIGHTS_VERSION
    from server.main import VERSION
    from server.ops import alerts
    from server.ops.upload_log import find, summary
    from server.references import ohne_speed

    stats = analysis_cache.stats()
    return {
        "server_version": VERSION,
        # Drill-down by request id (the id in the client's error message / the log)
        **({"request": find(db, request_id)} if request_id else {}),
        "analysis_cache_version": ANALYSIS_CACHE_VERSION,
        "insights_version": INSIGHTS_VERSION,
        "uploads": summary(db, hours=hours, client_version=client_version, outcome=outcome),
        "alerts": alerts.status(),      # V1.0.9: is the Discord alarm on, what is open (never the address)
        "references": ohne_speed.status(db),    # V1.1: did the last fetch of the reference times work
        "analysis_cache": {"entries": stats.entries, "bytes": stats.bytes, "hits": stats.hits, "misses": stats.misses},
    }


@router.get("/consistency", dependencies=[Depends(require_admin)])
def consistency(deep: bool = Query(False), db: Session = Depends(get_db)) -> dict:
    """Database vs telemetry files (server/ops/consistency.py). Read-only: the repairs are
    scripts/ops/consistency_check.py's, behind explicit flags."""
    from server.ops.consistency import check

    return check(db, deep=deep)
