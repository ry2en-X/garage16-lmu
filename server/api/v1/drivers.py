"""
server/api/v1/drivers.py — Driver identity lookups, the driver search and public profiles.

GET /drivers/lookup: name -> driver_id resolution team invitations need
. GET /drivers/{id}/public: the public driver profile (§4) —
statistics, personal records, recent activity, team memberships. Neither
endpoint ever touches email, password_hash, auth_token, client_secret,
session data, or is_locked — see DriverProfileOut's docstring.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.accounts.names import name_key
from server.accounts.schemas import (
    DriverActivityItem,
    DriverLookupOut,
    DriverPersonalRecordOut,
    DriverProfileOut,
    DriverSearchHit,
    DriverSearchOut,
    DriverSearchTeam,
    DriverTeamOut,
)
from server.catalog.catalog import class_sort_key
from server.catalog.display import track_display_map
from server.core.database import get_db
from server.core.rate_limit import rate_limit
from server.core.models import Driver, Lap, RecordEvent, Team, TeamMembership
from server.laps.official import HELD, official_filter

router = APIRouter(tags=["drivers"])


@router.get("/drivers/lookup", response_model=List[DriverLookupOut])
def lookup_driver_by_display_name(
    display_name: str = Query(min_length=1, max_length=100),
    driver: Driver = Depends(get_current_driver),  # signed-in only — not a public, unauthenticated directory
    db: Session = Depends(get_db),
) -> List[DriverLookupOut]:
    """Exact, case-insensitive match only — deliberately never a fuzzy or
    partial-substring search, which would make this a de facto searchable
    driver directory (a bigger privacy/product surface than "resolve a
    name I already know exactly"). display_name has no uniqueness
    constraint (see models.py), so this can return more than one match —
    that's the caller's (or the inviting UI's) problem to disambiguate,
    not something to silently pick the "first" of.
    """
    rows = (
        db.query(Driver)
        .filter(func.lower(Driver.display_name) == display_name.strip().lower(), Driver.is_locked.is_not(True))
        .order_by(Driver.id)
        .all()
    )
    return [DriverLookupOut(driver_id=d.id, display_name=d.display_name) for d in rows]


@router.get("/drivers/search", response_model=DriverSearchOut)
def search_drivers(
    q: str = Query(default="", max_length=60),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10000),
    driver: Driver = Depends(get_current_driver),           # signed-in only (before the limit: it needs the driver)
    _rl: None = Depends(rate_limit("driver_search", per_driver=True)),
    db: Session = Depends(get_db),
) -> DriverSearchOut:
    """V1.0.9: find drivers by name.

    * `q` empty: the drivers who drove last (by their newest official lap).
    * `q` of two or more characters: names starting with it, then names containing it (any case, umlauts
      too: the stored comparison form of the name, server/accounts/names.py).
    * Who is found: drivers with at least one official lap. Everybody else only by the exact name (as
      /drivers/lookup). Locked accounts never; deleted ones are gone. Email addresses are neither searched
      nor sent.
    A fixed number of queries, however many drivers match."""
    drove = select(Lap.id).where(Lap.driver_id == Driver.id, official_filter()).exists()
    key = name_key(q)
    if not q.strip():
        last = (select(Lap.driver_id.label("driver_id"), func.max(Lap.uploaded_at).label("last"))
                .where(official_filter()).group_by(Lap.driver_id).subquery())
        stmt = (select(Driver.id, Driver.display_name).join(last, last.c.driver_id == Driver.id)
                .where(Driver.is_locked.is_not(True)).order_by(last.c.last.desc(), Driver.id))
    elif len(key) < 2:
        return DriverSearchOut(results=[])
    else:
        # display_name_key is NULL only for names taken twice before V1.0.1: their lower-case name then
        compared = func.coalesce(Driver.display_name_key, func.lower(Driver.display_name))
        pattern = key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")   # typed wildcards are plain characters
        exact = compared == key
        starts = compared.like(f"{pattern}%", escape="\\")
        contains = compared.like(f"%{pattern}%", escape="\\")
        # the same order on every server: PostgreSQL otherwise sorts by the language the database was created with
        in_order = compared.collate("C") if db.get_bind().dialect.name == "postgresql" else compared
        stmt = (select(Driver.id, Driver.display_name)
                .where(Driver.is_locked.is_not(True), or_(exact, contains & drove))
                .order_by(case((exact, 0), (starts, 1), else_=2), in_order, Driver.id))
    rows = db.execute(stmt.offset(offset).limit(limit + 1)).all()
    has_more, rows = len(rows) > limit, rows[:limit]
    ids = [driver_id for driver_id, _name in rows]
    if not ids:
        return DriverSearchOut(results=[])

    ranked = (select(Lap.driver_id, Lap.track_name,
                     func.row_number().over(partition_by=Lap.driver_id, order_by=(Lap.uploaded_at.desc(), Lap.id.desc())).label("rank"))
              .where(Lap.driver_id.in_(ids), official_filter()).subquery())
    tracks = dict(db.execute(select(ranked.c.driver_id, ranked.c.track_name).where(ranked.c.rank == 1)).all())
    displays = track_display_map(db, set(tracks.values()))
    teams: Dict[int, List[DriverSearchTeam]] = {}
    for member, team_id, team_name in db.execute(
            select(TeamMembership.driver_id, Team.id, Team.name).join(Team, Team.id == TeamMembership.team_id)
            .where(TeamMembership.driver_id.in_(ids)).order_by(func.lower(Team.name), Team.id)).all():
        teams.setdefault(member, []).append(DriverSearchTeam(team_id=team_id, name=team_name))
    return DriverSearchOut(has_more=has_more, results=[
        DriverSearchHit(driver_id=driver_id, display_name=name, teams=teams.get(driver_id, []),
                        last_track=tracks.get(driver_id), last_track_display=displays.get(tracks.get(driver_id)))
        for driver_id, name in rows
    ])


@router.get("/public/drivers/{driver_id}", response_model=DriverProfileOut)
def driver_public_profile(
    driver_id: int,
    include: Optional[str] = Query(default=None, max_length=40),
    track: Optional[str] = Query(default=None, min_length=1, max_length=120),
    car_model: Optional[str] = Query(default=None, min_length=1, max_length=120),
    db: Session = Depends(get_db),
) -> DriverProfileOut:
    """Public, unauthenticated — same trust level as the leaderboard
    itself (which already names this driver on every lap they've set).
    Every field here is something already visible elsewhere in the
    public API (leaderboards, team member lists); this just collects it
    into one place per driver, per §4.

    V1.0.5 WP-E: `?include=progress` adds the progress overview (the answer of .../progress, optionally
    for `track` + `car_model`) — the driver page needs one request instead of two in a row.
    """
    driver = db.query(Driver).filter(Driver.id == driver_id).one_or_none()
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")

    # V1.0.5 WP-E: one query for all five figures (before: three). total_laps = official laps; laps_all and
    # laps_valid say how many more the driver uploaded (held, quarantined, invalid) so the page can explain
    # why its number is smaller than the one in the API.
    official = official_filter()
    # V1.0.9: the profile's four figures (uploaded = valid + invalid + in review). "In review" is held or pending;
    # such a lap is in neither of the other two, even a "pending" one that still counts on the leaderboards.
    # A quarantined lap is "invalid" — the public page does not name quarantine.
    in_review = func.coalesce(Lap.review_status, "").in_((HELD, "pending"))
    counts = db.execute(
        select(
            func.count(Lap.id),
            func.coalesce(func.sum(case((Lap.is_valid.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(case((official, 1), else_=0)), 0),
            func.count(func.distinct(case((official, Lap.track_name)))),
            func.count(func.distinct(case((official & Lap.car_model.is_not(None), Lap.car_model)))),
            func.coalesce(func.sum(case((in_review, 1), else_=0)), 0),
            func.coalesce(func.sum(case((in_review, 0), (official, 1), else_=0)), 0),
        ).where(Lap.driver_id == driver_id)
    ).one()
    laps_all, laps_valid, total_laps, tracks_driven, cars_driven, laps_review, laps_accepted = (int(v or 0) for v in counts)

    # Personal records: this driver's own best valid lap per (track,
    # car_model) — same car-identity grouping as records.py's PR/WR logic
    # (car_model, not car_name — ignores livery/team/number). Laps with no
    # car_model (pre-V0.6.3 clients) are excluded here, same as the
    # leaderboard itself already excludes them.
    ranked = (
        select(
            Lap.track_name, Lap.car_name, Lap.car_class, Lap.car_model, Lap.lap_time, Lap.uploaded_at,
            func.row_number()
            .over(partition_by=(Lap.track_name, Lap.car_model), order_by=(Lap.lap_time.asc(), Lap.id.asc()))
            .label("rank"),
        )
        .where(Lap.driver_id == driver_id, official_filter(), Lap.car_model.is_not(None))
        .subquery()
    )
    pr_rows = db.execute(
        select(ranked.c.track_name, ranked.c.car_name, ranked.c.car_class, ranked.c.car_model, ranked.c.lap_time, ranked.c.uploaded_at)
        .where(ranked.c.rank == 1)
    ).all()
    # V1.0.5 WP-E: grouped by track, the track driven last first (the newest official lap there, not only the
    # newest record); inside a track by class, then lap time
    last_driven = {
        track: when for track, when in db.execute(
            select(Lap.track_name, func.max(Lap.uploaded_at))
            .where(Lap.driver_id == driver_id, official_filter()).group_by(Lap.track_name)
        ).all()
    }
    pr_rows = sorted(pr_rows, key=lambda r: (
        -(last_driven.get(r[0]) or r[5]).timestamp(), r[0], class_sort_key(r[2] or ""), r[4]))
    # The Garage16 Best of each (track, class) these records are in — "Your Best" shows one
    # row per class, so a GT3 lap is measured against the GT3 record, never against a Hypercar.
    # One query for every pair (no request per row); same lap set as the class leaderboard.
    class_best = _class_bests(db, {(t, cc) for t, _c, cc, _cm, _lt, _up in pr_rows if cc})
    personal_records = []
    for t, c, cc, cm, lt, up in pr_rows:
        best = class_best.get((t, cc))
        personal_records.append(DriverPersonalRecordOut(
            track_name=t, car_name=c, car_class=cc, car_model=cm, lap_time=lt, set_at=up.isoformat(),
            class_best_time=best[0] if best else None,
            class_best_driver_id=best[1] if best else None,
            class_best_driver_name=best[2] if best else None,
        ))

    activity_rows = db.execute(
        select(RecordEvent, Lap.car_model)
        .outerjoin(Lap, Lap.id == RecordEvent.lap_id)
        .where(RecordEvent.driver_id == driver_id)
        .order_by(RecordEvent.created_at.desc())
        .limit(30)
    ).all()
    displays = track_display_map(db, {r[0] for r in pr_rows} | {ev.track_name for ev, _cm in activity_rows})
    for record in personal_records:
        record.track_display = displays.get(record.track_name)
    recent_activity = [
        DriverActivityItem(
            record_type=ev.record_type, track_name=ev.track_name, car_name=ev.car_name,
            lap_time=ev.lap_time, previous_best=ev.previous_best, created_at=ev.created_at.isoformat(),
            lap_id=ev.lap_id, car_model=car_model, track_display=displays.get(ev.track_name),
        )
        for ev, car_model in activity_rows
    ]

    memberships = (
        db.query(TeamMembership)
        .filter(TeamMembership.driver_id == driver_id)
        .all()
    )
    teams = [
        DriverTeamOut(team_id=m.team_id, team_name=m.team.name, role=m.role)
        for m in memberships
    ]

    return DriverProfileOut(
        driver_id=driver.id, display_name=driver.display_name,
        total_laps=total_laps or 0, tracks_driven=tracks_driven or 0, cars_driven=cars_driven or 0,
        personal_records=personal_records, recent_activity=recent_activity, teams=teams,
        laps_all=laps_all, laps_valid=laps_valid,
        laps_accepted=laps_accepted, laps_invalid=laps_all - laps_accepted - laps_review, laps_review=laps_review,
        progress=_progress(db, driver_id, track, car_model) if include == "progress" else None,
    )


@router.get("/public/drivers/{driver_id}/progress")
def driver_progress(
    driver_id: int,
    track: Optional[str] = Query(default=None, min_length=1, max_length=120),
    car_model: Optional[str] = Query(default=None, min_length=1, max_length=120),
    db: Session = Depends(get_db),
) -> dict:
    """Public, unauthenticated — how a driver's best lap developed per track and car model (V1.0.3).

    Same rules as the public profile: the driver must exist (404), only official laps count
    (official_filter: valid, not held/quarantined) and laps without a car_model are left out.
    {"combos": [{track_name, car_model, car_name, car_class, laps, last_day}] — combinations with at
     least 2 laps, most recently driven first; "selected": {track_name, car_model} | null;
     "days": [{day: "YYYY-MM-DD" (UTC), best}] oldest first, for the selected combination}.
    Deliberately only the best lap per day: no lap counts or medians per day, so the public page
    shows the progress, not how long and how evenly somebody practised on which day (that stays
    in the Stint Analyzer, for the driver and team mates). Without `track` and `car_model` the most recent combination is selected; with
    them an unknown combination gives an empty list. Giving only one of the two is a 422.
    """
    if (track is None) != (car_model is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "track and car_model go together.")
    if db.query(Driver.id).filter(Driver.id == driver_id).one_or_none() is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    return _progress(db, driver_id, track, car_model)


def _progress(db: Session, driver_id: int, track: Optional[str], car_model: Optional[str]) -> dict:
    """The progress overview of a driver (also part of the profile with ?include=progress)."""
    if (track is None) != (car_model is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "track and car_model go together.")
    rows = db.execute(
        select(
            Lap.track_name, Lap.car_model, func.max(Lap.car_name), func.max(Lap.car_class),
            func.count(Lap.id), func.max(Lap.recorded_at),
        )
        .where(Lap.driver_id == driver_id, official_filter(), Lap.car_model.is_not(None))
        .group_by(Lap.track_name, Lap.car_model)
        .having(func.count(Lap.id) >= 2)
    ).all()
    rows = sorted(rows, key=lambda r: (-(r[5] or 0), r[0], r[1]))
    displays = track_display_map(db, {r[0] for r in rows})   # V1.0.5 WP-E
    combos = [
        {"track_name": t, "track_display": displays.get(t), "car_model": cm, "car_name": cn, "car_class": cc,
         "laps": n, "last_day": _day(last)}
        for t, cm, cn, cc, n, last in rows
    ]
    if track is None:
        selected = {"track_name": combos[0]["track_name"], "car_model": combos[0]["car_model"]} if combos else None
    else:
        selected = {"track_name": track, "car_model": car_model}

    days: List[dict] = []
    if selected is not None:
        laps = db.execute(
            select(Lap.recorded_at, Lap.lap_time).where(
                Lap.driver_id == driver_id, official_filter(),
                Lap.track_name == selected["track_name"], Lap.car_model == selected["car_model"],
            )
        ).all()
        per_day: Dict[str, List[float]] = {}
        for recorded_at, lap_time in laps:
            per_day.setdefault(_day(recorded_at), []).append(lap_time)
        days = [{"day": d, "best": min(v)} for d, v in sorted(per_day.items())]
    return {"combos": combos, "selected": selected, "days": days}


def _day(recorded_at: Optional[int]) -> str:
    """The session day (UTC date) of a lap's recording time. The time comes from the client: one
    that cannot be a date (milliseconds, far future) counts as unknown instead of failing the page."""
    try:
        return datetime.fromtimestamp(recorded_at or 0, tz=timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return "1970-01-01"


def _class_bests(db: Session, pairs: set) -> dict:
    """{(track_name, car_class): (lap_time, driver_id, display_name)} — the fastest official lap
    of anybody per pair, i.e. the class leaderboard's P1 (ties: the older lap id, as there)."""
    if not pairs:
        return {}
    tracks = sorted({track for track, _cls in pairs})
    ranked = (
        select(
            Lap.track_name, Lap.car_class, Lap.lap_time, Lap.driver_id,
            func.row_number()
            .over(partition_by=(Lap.track_name, Lap.car_class), order_by=(Lap.lap_time.asc(), Lap.id.asc()))
            .label("rank"),
        )
        .where(official_filter(), Lap.track_name.in_(tracks), Lap.car_class.is_not(None))
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.track_name, ranked.c.car_class, ranked.c.lap_time, ranked.c.driver_id, Driver.display_name)
        .join(Driver, Driver.id == ranked.c.driver_id)
        .where(ranked.c.rank == 1)
    ).all()
    return {(t, cc): (lt, did, name) for t, cc, lt, did, name in rows if (t, cc) in pairs}
