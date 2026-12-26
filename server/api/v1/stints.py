"""
server/api/v1/stints.py — the Stint Analyzer: sessions, one session's stints / pit stops /
tyre sets, the comparison with team mates, and the race rule sets.

Lives under /telemetry/analysis/stints so docker/Caddyfile needs no change. Everything comes
from the database (laps.lap_stats, laps.lap_context — see server/analysis/stints.py); no telemetry file
is read.

Who sees what (same rule as the LapTime Analyzer)
  * your own sessions: every lap, valid or not
  * another driver's sessions: their VALID laps only — a session of a team mate therefore has
    gaps where a lap was invalid, and says so ("partial": true)
  * the team comparison: you and the drivers who share a team with you, valid laps only
  * averages (V1.2): medians over official laps of all drivers, without names; your own laps go first
  * rule sets: readable for every signed-in driver, changed by an admin (routers/admin.py)

V1.0.5 (A4) — read only what is needed
  * finding a session needs the lap ids, times and session keys only: the first query reads those
    slim columns (up to MAX_LAPS_READ laps); the full figures (lap_stats, lap_context, sectors …)
    are read in a second query for the laps of the session(s) shown — never validation /
    check_inputs, never the laps of other sessions
  * /session?include=rule_sets,compare,team brings what the page asks for next (the rule sets, your
    sessions on this track and car for the comparison, the team comparison) in the same answer —
    the page needs one request instead of five. Without include the answer is as before.
"""

from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.analysis.lap_insights import consistency, group_sessions
from server.analysis.pit_lane import pit_lane_losses
from server.analysis.session_cut import car_of, lap_dicts, read_cut, read_session
from server.analysis.stints import analyse_session, session_trend
from server.catalog import car_identity
from server.catalog.catalog import canonical_class
from server.core.database import get_db
from server.core.models import Driver, Lap, RaceRuleSet, TeamMembership
from server.core.rate_limit import rate_limit
from server.laps.facets import lap_facets
from server.laps.lap_marks import marks_for_ids
from server.laps.official import (
    VALIDITY_HELP,
    VALIDITY_PATTERN,
    is_official,
    matches_validity,
    official_filter,
    visible_filter,
)

router = APIRouter(prefix="/stints", tags=["stints"])

MAX_LAPS_READ = 1500
AVERAGE_LAPS = 200             # /averages: so many of the newest laps
TEAM_COMPARISON_MAX_DRIVERS = 30
COMPARE_SESSIONS = 30          # the sessions offered for the comparison (include=compare)
INCLUDES = ("rule_sets", "compare", "team", "note")
_ID_CHUNK = 500                # ids per "IN (...)" (SQLite allows 999 parameters on old builds)

# what finding a session needs (no JSON columns)
_SLIM = (Lap.id, Lap.lap_number, Lap.lap_time, Lap.is_valid, Lap.recorded_at, Lap.session_type, Lap.track_name,
         Lap.car_model, Lap.car_name, Lap.review_status)
# what the Stint Analyzer shows of a lap (not validation, check_inputs, file paths …)
_FULL = _SLIM + (Lap.sector_times, Lap.track_temp, Lap.lap_stats, Lap.lap_context, Lap.invalid_reason)


def _team_info(db: Session, viewer: Driver) -> Tuple[bool, List[int]]:
    """(the viewer is in a team, the ids of the drivers who share a team with them) — one query."""
    teams = select(TeamMembership.team_id).where(TeamMembership.driver_id == viewer.id)
    members = {int(r) for r in db.execute(select(TeamMembership.driver_id).where(TeamMembership.team_id.in_(teams))).scalars()}
    return viewer.id in members, sorted(members - {viewer.id})


def _teammate_ids(db: Session, viewer: Driver) -> List[int]:
    return _team_info(db, viewer)[1]


def _lap_dict(lap, with_stats: bool = True) -> dict:
    """lap: a Lap or a row of the _FULL columns."""
    return {"id": lap.id, "lap_number": lap.lap_number, "lap_time": lap.lap_time, "is_valid": lap.is_valid, "counts": is_official(lap),
            "recorded_at": lap.recorded_at, "session_type": lap.session_type, "track_name": lap.track_name,
            "car_model": lap.car_model or lap.car_name, "sector_times": lap.sector_times,
            "track_temp": lap.track_temp, "stats": lap.lap_stats if with_stats else None,
            "context": lap.lap_context,
            # why the lap does not count (another driver's laps are only shown when valid)
            "invalid_reason": lap.invalid_reason if not lap.is_valid else None}


def _slim_dict(row) -> dict:
    return lap_dicts([row])[0]


def _same_car(row, car_model: str) -> bool:
    return (row.car_model or row.car_name) == car_model


def _slim_rows(db: Session, driver_id: int, viewer: Driver, track_name=None, car_model=None) -> list:
    """Stage 1: the driver's laps (another driver's: visible ones only), newest first (recorded_at, id), slim
    columns, each with `starts` — where a session begins, decided over ALL the driver's laps before the track /
    car filter acts (V1.0.6 A2, server/analysis/session_cut.py)."""
    return read_cut(db, (), driver_id, visible_only=driver_id != viewer.id, track_name=track_name,
                    car_model=car_model, limit=MAX_LAPS_READ)


def _slim_page(db: Session, driver_id: int, viewer: Driver, track_name=None, car_model=None, kind=None,
               before_id=None, until_day=None) -> Optional[list]:
    """V1.0.6 WP-3: one block of the driver's laps for the session list, newest first IN THE ORDER THE
    SESSIONS ARE CUT (recorded_at, id — server/analysis/lap_insights.group_sessions). A session is a run of
    laps in that order, so reading "everything before the first lap of the oldest session shown" never
    splits a session and never repeats one, even when the ids of a session's laps are interleaved with
    others (laps uploaded late). Filters (track, car, kind) act in SQL, so they reach laps of any age.
    V1.0.6 WP-11 (A2): they act AFTER the cut (server/analysis/session_cut.py), so the sessions are the ones
    the session page opens, whatever the filter.
    before_id: the id of that first lap; a lap that is not the driver's (or not visible to the viewer)
    gives None — the caller answers with an empty page."""
    before = None
    if before_id is not None:
        anchor = select(Lap.recorded_at).where(Lap.id == before_id, Lap.driver_id == driver_id)
        if driver_id != viewer.id:
            anchor = anchor.where(visible_filter())
        at = db.execute(anchor).scalar()
        if at is None:
            return None
        before = (at, before_id)
    elif until_day is not None:       # V1.0.7: one day more, so that a session driven past midnight stays whole
        end = datetime.combine(until_day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(days=2)
        before = (int(end.timestamp()), 0)
    return read_cut(db, (), driver_id, visible_only=driver_id != viewer.id, track_name=track_name,
                    car_model=car_model, kind=kind, before=before, limit=MAX_LAPS_READ)


def _full_rows(db: Session, ids: List[int]) -> dict:
    """Stage 2: the full figures of exactly these laps (ids from stage 1, so already visible)."""
    out = {}
    for k in range(0, len(ids), _ID_CHUNK):
        for row in db.execute(select(*_FULL).where(Lap.id.in_(ids[k:k + _ID_CHUNK]))).all():
            out[row.id] = row
    return out


def _combination_best(db: Session, rows, driver_id: int, viewer: Driver, track_name: str,
                      car_model: Optional[str]) -> Optional[float]:
    """V1.0.5: the driver's best official lap on this track with this car — the floor of the stint
    forecast (a forecast faster than that is not believable). From the laps already read for the
    session (rows: the driver's laps on this track, newest first); only when that read stopped at
    MAX_LAPS_READ one aggregate query asks the database (driver + track index)."""
    if not car_model:
        return None
    if len(rows) >= MAX_LAPS_READ:
        stmt = select(func.min(Lap.lap_time)).where(
            Lap.driver_id == driver_id, Lap.track_name == track_name, official_filter(), Lap.lap_time > 0,
            car_of(Lap.car_model, Lap.car_name) == car_model)
        best = db.execute(stmt).scalar()
    else:
        times = [r.lap_time for r in rows if is_official(r) and r.lap_time and r.lap_time > 0 and _same_car(r, car_model)]
        best = min(times) if times else None
    return round(float(best), 3) if best else None


def _check_driver(db: Session, viewer: Driver, driver_id: Optional[int]) -> int:
    if driver_id is None or driver_id == viewer.id:
        return viewer.id
    if driver_id not in _teammate_ids(db, viewer):
        # same answer whether the driver exists or not
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found among your team mates.")
    return driver_id


def _add_figures(db: Session, sessions: List[dict]) -> None:
    """Stage 2 of the session list: consumption, wear and (V1.0.5) the lap-time trend of the
    sessions shown, from the full figures of their laps only."""
    full = _full_rows(db, [item["id"] for session in sessions for item in session["laps"]])
    for session in sessions:
        laps = [_lap_dict(full[item["id"]]) for item in session["laps"] if item["id"] in full]
        again = group_sessions(laps)   # the laps of one session form that one session again
        if len(again) == 1:
            for key in ("fuel_per_lap_l", "energy_per_lap_pct", "wear_per_lap_pct"):
                session[key] = again[0][key]
        # V1.0.5: the trend by the same rule as the session page (without the warm-up laps,
        # "significant" only when its 95 % range does not contain 0)
        session["trend"] = session_trend(analyse_session(laps, session_type=session["session_type"])["laps"])


def _sessions_payload(db: Session, viewer: Driver, target: int, rows, mates: List[int], limit: int,
                      figures: bool = True, paged: bool = False, validity=None) -> dict:
    sessions = group_sessions([_slim_dict(r) for r in rows])
    for session in sessions:
        session["key_lap_id"] = session["laps"][-1]["id"]
    window_full = len(rows) >= MAX_LAPS_READ
    if paged and window_full and len(sessions) > 1:
        sessions = sessions[:-1]   # the oldest session of a full block may continue beyond it: it comes whole with the next block
    oldest = sessions[-1]["laps"][0]["id"] if sessions else None
    # V1.1: the filter acts on whole sessions AFTER the cut (their figures stay), then narrows the laps listed
    sessions = [s for s in sessions if any(matches_validity(lap, validity) for lap in s["laps"])]
    shown = sessions[:limit]
    if figures:
        _add_figures(db, shown)
    else:   # the list for the comparison picker: no consumption figures (not read, so not sent)
        for session in shown:
            for key in ("fuel_per_lap_l", "energy_per_lap_pct", "wear_per_lap_pct"):
                session.pop(key, None)
    next_id = shown[-1]["laps"][0]["id"] if shown else oldest
    marks = marks_for_ids(db, [lap["id"] for s in shown for lap in s["laps"]]) if target == viewer.id and figures else {}
    for session in shown:
        session["lap_count"], session["valid_count"] = len(session["laps"]), sum(1 for lap in session["laps"] if lap["is_valid"])
        session["laps"] = [{**lap, **marks.get(lap["id"], {})} for lap in session["laps"] if matches_validity(lap, validity)]
    names = dict(db.execute(select(Driver.id, Driver.display_name).where(Driver.id.in_([viewer.id, *mates]))).all())
    out = {
        "driver_id": target,
        "own": target == viewer.id,
        "sessions": shown,
        "total": len(sessions),
        "drivers": [{"id": i, "name": names.get(i), "own": i == viewer.id} for i in [viewer.id, *mates] if i in names],
    }
    if paged:
        # V1.0.6 WP-3: more = older sessions beyond the ones shown (this block's rest, or a further block).
        # next_before_id = the id of the first lap of the oldest session shown: send it back as before_id.
        more = next_id is not None and (len(sessions) > len(shown) or window_full)
        out["has_more"] = more
        out["next_before_id"] = next_id if more else None
    return out


def _team_payload(db: Session, viewer: Driver, track_name: str, car_model: Optional[str], in_team: bool,
                  mates: List[int]) -> dict:
    ids = [viewer.id, *mates][:TEAM_COMPARISON_MAX_DRIVERS]
    names = dict(db.execute(select(Driver.id, Driver.display_name).where(Driver.id.in_(ids))).all())
    stmt = select(Lap.id, Lap.driver_id, Lap.lap_time, Lap.recorded_at, Lap.car_model, Lap.car_name, Lap.lap_stats).where(
        Lap.driver_id.in_(ids), Lap.track_name == track_name, official_filter())
    if car_model:
        stmt = stmt.where(car_of(Lap.car_model, Lap.car_name) == car_model)
    laps = db.execute(stmt.order_by(Lap.id.desc()).limit(MAX_LAPS_READ * 2)).all()
    out = []
    for driver_id in ids:
        own = [lap for lap in laps if lap.driver_id == driver_id]
        if not own:
            continue
        own.sort(key=lambda lap: (lap.recorded_at or 0, lap.id))
        stats = [lap.lap_stats if isinstance(lap.lap_stats, dict) else {} for lap in own]

        def median(key):
            values = [s.get(key) for s in stats if isinstance(s.get(key), (int, float)) and s.get(key) >= 0]
            return round(statistics.median(values), 2) if values else None

        wear = []
        for s in stats:
            used = [w.get("wear_used_pct") for w in (s.get("wheels") or {}).values()
                    if isinstance(w, dict) and isinstance(w.get("wear_used_pct"), (int, float)) and w["wear_used_pct"] >= 0]
            if used:
                wear.append(sum(used) / len(used))
        out.append({
            "driver_id": driver_id,
            "name": names.get(driver_id),
            "own": driver_id == viewer.id,
            "car_models": sorted({lap.car_model or lap.car_name for lap in own}),
            "consistency": consistency([lap.lap_time for lap in own]),
            "fuel_per_lap_l": median("fuel_used_l"),
            "energy_per_lap_pct": median("energy_used_pct"),
            "wear_per_lap_pct": round(statistics.median(wear), 3) if wear else None,
            "last_recorded_at": own[-1].recorded_at,
        })
    # V1.0.5 (E3): whether the viewer is in a team at all ("join a team" only when not)
    return {"track_name": track_name, "car_model": car_model, "drivers": out, "valid_laps_only": True, "in_team": in_team}


def _rule_sets_payload(db: Session, track_name: Optional[str]) -> List[dict]:
    stmt = select(RaceRuleSet)
    if track_name:
        stmt = stmt.where(or_(RaceRuleSet.track_name == track_name, RaceRuleSet.track_name.is_(None)))
    rows = db.execute(stmt.order_by(RaceRuleSet.name)).scalars().all()
    return [{"id": r.id, "name": r.name, "description": r.description, "track_name": r.track_name,
             "car_class": r.car_class, "rules": r.rules} for r in rows]


def _includes(include) -> set:
    """"rule_sets,compare,team" -> the known names. Anything else (also the Query default when the
    endpoint is called as a function, e.g. by server/llm/digest.py) -> nothing extra."""
    if not isinstance(include, str):
        return set()
    return {part.strip() for part in include.split(",")} & set(INCLUDES)


def _page_args(kind, before_id, facets):
    """The V1.0.6 query parameters as plain values (the endpoint may also be called as a function, where
    an omitted parameter is a Query object — the same guard as _includes)."""
    return (kind if isinstance(kind, str) else None,
            before_id if isinstance(before_id, int) else None,
            facets is True)


def _figure(rows, key: str) -> Optional[float]:
    """The median of a lap figure (server/analysis/lap_insights.py) over laps, None when no lap has it."""
    values = [row.lap_stats.get(key) for row in rows if isinstance(row.lap_stats, dict)]
    values = [value for value in values if isinstance(value, (int, float)) and value > 0]
    return round(statistics.median(values), 3) if values else None


@router.get("/averages")
def stint_averages(
    track_name: str = Query(min_length=1, max_length=200),
    car_name: str = Query(default="", max_length=120, description="LMU's vehicle name"),
    veh_file: Optional[str] = Query(default=None, max_length=100, description="LMU's veh_filename, as in the upload's car_model"),
    vehicle_model: Optional[str] = Query(default=None, max_length=100, description="LMU's model name, as in the upload"),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """V1.2, for the client's stint and energy calculator on a track that was not driven on that PC yet: the median lap time
    and fuel per lap of your own official laps with this car (without any: of all drivers), the tank, what the pit lane costs
    (stops in races of all drivers, without the standing), and the rule sets of the track. No virtual energy: per lap it
    differs by a third between races on the same track; `has_energy` only says that this car uses it."""
    car = car_identity.resolve(vehicle_model, veh_file, lambda key: car_identity.lookup_alias(db, key)).key or car_name
    rows = db.execute(
        select(Lap.id, Lap.driver_id, Lap.lap_time, Lap.lap_stats, Lap.lap_context)
        .where(Lap.track_name == track_name, car_of(Lap.car_model, Lap.car_name) == car, official_filter(), Lap.lap_time > 0)
        .order_by((Lap.driver_id == viewer.id).desc(), Lap.id.desc()).limit(AVERAGE_LAPS)).all()
    own = [row for row in rows if row.driver_id == viewer.id]
    used = own or rows
    times = [row.lap_time for row in used]
    if times:                                             # as everywhere: laps slower than 107 % of the median are no pace
        limit = statistics.median(times) * 1.07
        times = [lap_time for lap_time in times if lap_time <= limit]
    tanks = [row.lap_context.get("fuel_capacity_l") for row in rows if isinstance(row.lap_context, dict)]
    tanks = [tank for tank in tanks if isinstance(tank, (int, float)) and tank > 0]
    losses = pit_lane_losses(db, track_name)
    return {
        "track_name": track_name, "car_model": car or None, "laps": len(used), "own": bool(own),
        "lap_time": round(statistics.median(times), 3) if times else None,
        "fuel_per_lap_l": _figure(used, "fuel_used_l"),
        "fuel_capacity_l": round(max(tanks), 1) if tanks else None,
        "has_energy": _figure(rows, "energy_used_pct") is not None,
        "pit_lane_s": round(statistics.median(losses), 1) if losses else None, "pit_stops": len(losses),
        "rule_sets": _rule_sets_payload(db, track_name),
    }


@router.get("/sessions")
def stint_sessions(
    driver_id: Optional[int] = Query(default=None, ge=1),
    track_name: Optional[str] = Query(default=None, max_length=200),
    car_model: Optional[str] = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=50),
    session_kind: Optional[str] = Query(default=None, pattern="^(practice|qualifying|race|other)$",
                                        description="V1.0.6: only sessions of this kind"),
    before_id: Optional[int] = Query(default=None, ge=1,
                                     description="V1.0.6: the next older block — next_before_id of the last answer"),
    facets: bool = Query(default=False, description="V1.0.6: also list what the driver has driven (track, car, type)"),
    until_day: Optional[date] = Query(default=None, ge=date(2020, 1, 1), le=date(2100, 1, 1),
                                      description="V1.0.7: only sessions up to this day (UTC) and the one after it"),
    validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """The sessions of a driver (you, or a team mate: valid laps only), newest first, each with
    the id of its last lap (the key to open it), and the drivers you may look at.

    V1.0.6: without session_kind / before_id / facets the answer is as before plus has_more and
    next_before_id (older sessions exist; pass next_before_id as before_id for them). The filters
    (track_name, car_model, session_kind) act in the database, so they find sessions of any age;
    facets=true adds "facets": [{track_name, car_model, session_type, laps}] of ALL the driver's laps.

    V1.1 validity=valid|invalid: only sessions with such laps, and of each only those laps in `laps`; the session's
    figures, lap_count and valid_count stay those of the whole session. Your own laps carry the marks of
    server/laps/lap_marks.py (is_valid, review_status, lap_time_source, counts, reasons)."""
    target = _check_driver(db, viewer, driver_id)
    kind, before, want_facets = _page_args(session_kind, before_id, facets)
    rows = _slim_page(db, target, viewer, track_name, car_model, kind, before, until_day if isinstance(until_day, date) else None)
    if rows is None:   # the cursor is not a lap of this driver: nothing older to show
        rows = []
    out = _sessions_payload(db, viewer, target, rows, _teammate_ids(db, viewer), limit, paged=True, validity=validity)
    if want_facets:
        out["facets"] = lap_facets(db, target, target == viewer.id, validity)
    return out


@router.get("/session")
def stint_session(
    lap_id: int = Query(ge=1),
    include: Optional[str] = Query(default=None, max_length=100,
                                   description="Comma-separated: rule_sets, compare, team (V1.0.5)"),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """One session (the one this lap belongs to): every lap with its flags, the stints, the pit
    stops, the tyre sets and the session's figures — see server/analysis/stints.py. With include:
    rule_sets (the strategy calculator), compare (your sessions on this track and car, and the
    drivers you may look at — as /sessions, without consumption figures), team (as /drivers)."""
    lap = db.execute(select(Lap.id, Lap.driver_id, Lap.is_valid, Lap.track_name, Lap.car_class).where(Lap.id == lap_id)).first()
    if lap is None or (lap.driver_id != viewer.id and not lap.is_valid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {lap_id} not found.")
    # V1.0.6 (A2): the session is cut over ALL the driver's laps (not only the ones on this track), as in the list
    cut = read_session(db, (), lap.driver_id, lap.id, visible_only=lap.driver_id != viewer.id)
    if not cut:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {lap_id} not found.")
    session = group_sessions(lap_dicts(cut))[0]
    rows = _slim_rows(db, lap.driver_id, viewer, lap.track_name)
    ids = [item["id"] for item in session["laps"]]
    full = _full_rows(db, ids)
    result = analyse_session([_lap_dict(full[i]) for i in ids if i in full], session_type=session["session_type"])
    result.setdefault("summary", {})["combination_best"] = _combination_best(
        db, rows, lap.driver_id, viewer, lap.track_name, session["car_model"])
    if lap.driver_id == viewer.id:       # V1.1: all laps of your own session, each saying what it is worth and why
        marks = marks_for_ids(db, ids)
        for row in result["laps"]:
            row.update(marks[row["id"]])
    driver = db.get(Driver, lap.driver_id)
    result.update({
        "driver": {"id": lap.driver_id, "name": driver.display_name if driver else None, "own": lap.driver_id == viewer.id},
        "partial": lap.driver_id != viewer.id,
        "track_name": session["track_name"],
        "car_model": session["car_model"],
        "car_class": canonical_class(lap.car_class),     # V1.1: what the reference times are chosen by
        "session_type": session["session_type"],
        "started": session["started"],
        "ended": session["ended"],
    })
    wanted = _includes(include)
    if "rule_sets" in wanted:
        result["rule_sets"] = _rule_sets_payload(db, session["track_name"])
    if wanted & {"compare", "team"}:
        in_team, mates = _team_info(db, viewer)
        car = session["car_model"]
        if "compare" in wanted:
            if lap.driver_id == viewer.id and len(rows) < MAX_LAPS_READ:
                own = [row for row in rows if not car or _same_car(row, car)]   # already read: no query
            else:
                own = _slim_rows(db, viewer.id, viewer, session["track_name"], car)
            result["compare"] = _sessions_payload(db, viewer, viewer.id, own, mates, COMPARE_SESSIONS, figures=False)
        if "team" in wanted:
            result["team"] = _team_payload(db, viewer, session["track_name"], car, in_team, mates)
    if "note" in wanted:
        # V1.0.5 (C1): the set-up diary note of this session (null when none or not readable for you:
        # your own sessions and your team mates'). The session is already known — no second read of the laps.
        from server.analysis import training_history as th
        readable = lap.driver_id == viewer.id or lap.driver_id in _teammate_ids(db, viewer)
        note = th.find_note(th.read_notes(db, lap.driver_id, session["track_name"]), session) if readable else None
        result["session_note"] = {"setup_name": note.setup_name, "text": note.text} if note else None
    return result


@router.get("/drivers")
def team_comparison(
    track_name: str = Query(min_length=1, max_length=200),
    car_model: Optional[str] = Query(default=None, max_length=100),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """You and your team mates on one track (and car model): valid laps only, robust figures
    (median of the clean laps, spread, best), consumption and wear per lap (medians)."""
    in_team, mates = _team_info(db, viewer)
    return _team_payload(db, viewer, track_name, car_model, in_team, mates)


@router.get("/rule-sets")
def rule_sets(
    track_name: Optional[str] = Query(default=None, max_length=200),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> dict:
    """The race rule sets an admin defined; with track_name, the ones for that track and the
    general ones (no track) — for the strategy calculator."""
    return {"rule_sets": _rule_sets_payload(db, track_name)}
