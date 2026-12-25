"""
server/api/v1/dashboard.py — the dashboard's "My Sessions" and the session report (V1.0.5 WP-F).

  GET  /dashboard/sessions        the signed-in driver's sessions, newest first, one slim row each
                                  (figures + a slim lap list), paged with limit/offset; page one also
                                  carries the report of the newest session
  GET  /dashboard/session-report  report of the newest session (or of ?key_lap_id=) and whether it
                                  can be shared to a team's Discord channel
  POST /dashboard/session-report/share   put the report in the Discord outbox of the driver's teams

Sessions are cut exactly like the Stint Analyzer's (server/analysis/session_report.py → group_sessions).
No lap_stats and no telemetry are read: five columns of the laps table per lap.

Discord outbox — without a new table: an AppSetting row per (driver, team, session) with the key
"sr:<driver>:<team>:<key lap id>" and the value "pending <unix>" → the bot (discord_bot/bot.py
_post_session_reports) posts it to the team's channel and sets "sent <unix>". The key is unique, so the
same report cannot be shared twice; a driver may share at most SHARE_PER_HOUR reports an hour. Nothing is
ever posted without this explicit request.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.analysis.session_report import build_report, read_slim_laps, sessions_of, summarize
from server.core.database import get_db
from server.core.models import AppSetting, DiscordChannel, Driver, Team, TeamMembership
from server.core.rate_limit import rate_limit
from server.laps.lap_marks import marks_for_ids
from server.laps.official import VALIDITY_HELP, VALIDITY_PATTERN, matches_validity

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

SHARE_PER_HOUR = 5
KEY_PREFIX = "sr"


def outbox_key(driver_id: int, team_id: int, key_lap_id: int) -> str:
    return f"{KEY_PREFIX}:{driver_id}:{team_id}:{key_lap_id}"


def shareable_teams(db: Session, driver_id: int) -> List[Team]:
    """Teams of the driver with a connected Discord channel whose announcements are not switched off."""
    teams = db.execute(
        select(Team).join(TeamMembership, TeamMembership.team_id == Team.id)
        .where(TeamMembership.driver_id == driver_id, Team.discord_announcements_enabled.is_(True))
        .order_by(Team.name)
    ).scalars().all()
    if not teams:
        return []
    with_channel = set(db.execute(
        select(DiscordChannel.team_id).where(DiscordChannel.team_id.in_([t.id for t in teams]))).scalars())
    return [t for t in teams if t.id in with_channel]


def _report_block(db: Session, viewer: Driver, laps: List[dict], sessions: List[dict], key_lap_id: Optional[int] = None) -> dict:
    session = sessions[0] if key_lap_id is None and sessions else next(
        (s for s in sessions if s["key_lap_id"] == key_lap_id), None)
    if session is None:
        return {"report": None, "share": {"teams": [], "shared": []}}
    report = build_report(session, laps)
    teams = shareable_teams(db, viewer.id)
    shared = []
    if teams:
        keys = {outbox_key(viewer.id, t.id, report["key_lap_id"]): t.id for t in teams}
        shared = [keys[k] for k in db.execute(select(AppSetting.key).where(AppSetting.key.in_(list(keys)))).scalars()]
    return {"report": report, "share": {"teams": [{"id": t.id, "name": t.name} for t in teams], "shared": shared}}


@router.get("/sessions")
def my_sessions(
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """Newest sessions first. The first page (offset 0) also carries the report of the newest session
    and the share state — the dashboard needs it, and the laps are read once.

    V1.1: every lap carries the marks of server/laps/lap_marks.py. validity=valid|invalid: only sessions with such
    laps, and only those in `laps`; figures, counts, key_lap_id and the report stay those of the whole session."""
    laps = read_slim_laps(db, viewer.id)
    sessions = sessions_of(laps)
    wanted = [s for s in sessions if any(matches_validity(lap, validity) for lap in s["laps"])]
    rows = [summarize(s) for s in wanted[offset:offset + limit]]
    marks = marks_for_ids(db, [lap["id"] for row in rows for lap in row["laps"]])
    for row in rows:
        row["laps"] = [{**lap, **marks[lap["id"]]} for lap in row["laps"] if matches_validity(marks[lap["id"]], validity)]
    out = {"total": len(wanted), "offset": offset, "sessions": rows}
    if offset == 0:
        out.update(_report_block(db, viewer, laps, sessions))
    return out


@router.get("/session-report")
def session_report(
    key_lap_id: Optional[int] = Query(default=None, ge=1),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    laps = read_slim_laps(db, viewer.id)
    return _report_block(db, viewer, laps, sessions_of(laps), key_lap_id)


class ShareIn(BaseModel):
    key_lap_id: int = Field(ge=1)


@router.post("/session-report/share")
def share_session_report(
    body: ShareIn,
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """Queue the report of the session whose last lap is key_lap_id for the Discord channel of every
    team of yours that has one. Posting happens in the bot, within seconds."""
    laps = read_slim_laps(db, viewer.id)
    session = next((s for s in sessions_of(laps) if s["key_lap_id"] == body.key_lap_id), None)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found.")
    if build_report(session, laps)["best"] is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A session without a valid lap has no report to share.")
    teams = shareable_teams(db, viewer.id)
    if not teams:
        raise HTTPException(status.HTTP_409_CONFLICT, "None of your teams has a connected Discord channel.")
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    recent = db.execute(select(AppSetting.key).where(
        AppSetting.key.like(f"{KEY_PREFIX}:{viewer.id}:%"), AppSetting.updated_at >= cutoff)).scalars().all()
    queued, already = [], []
    now = int(time.time())
    for team in teams:
        key = outbox_key(viewer.id, team.id, body.key_lap_id)
        if db.get(AppSetting, key) is not None:
            already.append(team.id)
        elif len(recent) + len(queued) >= SHARE_PER_HOUR:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "You shared several reports in the last hour. Try again later.")
        else:
            db.add(AppSetting(key=key, value=f"pending {now}"))
            queued.append(team.id)
    if not queued:
        raise HTTPException(status.HTTP_409_CONFLICT, "This report was already shared.")
    try:
        db.commit()
    except IntegrityError:   # the same report shared twice at the same moment (review finding K6)
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This report was already shared.")
    return {"queued": queued, "already_shared": already}
