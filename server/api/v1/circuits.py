"""The circuit library and a driver's history at a track: circuit cards and outlines, a driver's laps, theoretical best, sessions, corner history and best sectors."""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from typing import Dict, List, Optional, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.analysis.lap_access import StorageNotReadable, _lap_for_viewer, _telemetry_file, read_only_access
from server.analysis.lap_insights import (
    condition_class,
    conditions_summary,
    group_sessions,
    theoretical_best,
)
from server.analysis.racing_line import resolve_mirror, track_xy
from server.analysis.sample import lap_viewer
from server.analysis.session_cut import lap_dicts, read_cut, read_session
from server.analysis.telemetry_analysis import (
    AnalysisError,
    json_series,
    load_lap,
    make_grid,
    sector_distances,
)
from server.catalog.catalog import (
    canonical_class,
    class_sort_key,
    known_class_names,
    known_venue_names,
    venue_for,
    venue_full_name,
    venue_matches_query,
)
from server.core.database import get_db
from server.core.models import Driver, Lap
from server.core.rate_limit import rate_limit
from server.core.versioning import data_level_for_client_version
from server.laps.lap_marks import marks_for_ids, marks_for_laps
from server.laps.best_laps import fastest_ids, remember
from server.laps.official import (
    VALIDITY_HELP,
    VALIDITY_PATTERN,
    is_official,
    matches_validity,
    official_filter,
    validity_filter,
    visible_filter,
)

router = APIRouter(tags=["analysis"])
logger = logging.getLogger("garage16.circuits")



OUTLINE_POINTS = 600


OUTLINE_CANDIDATES = 5


def _lap_row(lap: Lap) -> dict:
    return {
        "id": lap.id, "lap_number": lap.lap_number, "lap_time": lap.lap_time,
        "sector_times": lap.sector_times, "is_valid": lap.is_valid,
        "track_name": lap.track_name, "car_name": lap.car_name, "car_model": lap.car_model,
        "car_class": lap.car_class, "uploaded_at": lap.uploaded_at.isoformat() if lap.uploaded_at else None,
        "data_level": data_level_for_client_version(lap.client_version),
        "lap_time_source": lap.lap_time_source or "lmu", "game_version": lap.game_version,      # V1.1
    }


@router.get("/drivers/{driver_id}/laps")
def driver_laps(
    driver_id: int,
    track_name: Optional[str] = Query(default=None, max_length=200),
    car_model: Optional[str] = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000, description="V1.0.6: skip the fastest laps already shown"),
    validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """The driver's laps, fastest first — the valid ones, plus invalid ones when
    the driver asks about themselves. Optionally for one track and car model."""
    target = db.get(Driver, driver_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    stmt = select(Lap).where(Lap.driver_id == driver_id, *validity_filter(validity))
    if driver_id != viewer.id:
        stmt = stmt.where(visible_filter())
    if track_name:
        stmt = stmt.where(Lap.track_name == track_name)
    if car_model:
        stmt = stmt.where(Lap.car_model == car_model)
    off = offset if isinstance(offset, int) else 0
    laps = db.execute(stmt.order_by(Lap.lap_time.asc(), Lap.id.asc()).offset(off).limit(limit + 1)).scalars().all()
    marks = marks_for_laps(db, laps[:limit]) if driver_id == viewer.id else {}      # V1.1: your own laps say why they do not count
    return {
        "driver_id": driver_id,
        "driver_name": target.display_name,
        "laps": [{**_lap_row(lap), **marks.get(lap.id, {})} for lap in laps[:limit]],
        "has_more": len(laps) > limit,   # V1.0.6: the next page starts at offset + limit
    }


@router.get("/public/circuits")
def circuits(q: Optional[str] = Query(default=None, max_length=100), db: Session = Depends(get_db)) -> dict:
    """Track cards: every venue with all its layouts, lap/driver counts, the
    fastest valid lap, the classes driven there and (V1.0.7) the record of every class. Built entirely from uploads
    (plus the seeded venue list) — nobody enters a track by hand. Public: it only
    contains what the leaderboards show anyway. The outline of a layout is a
    separate call (it has to read a telemetry file)."""
    records = class_records(db)
    totals = {
        track: (laps, drivers)
        for track, laps, drivers in remember("circuits", lambda: db.execute(
            select(Lap.track_name, func.count(Lap.id), func.count(func.distinct(Lap.driver_id)))
            .where(official_filter()).group_by(Lap.track_name)
        ).all())
    }

    by_venue: Dict[str, List[dict]] = {}
    for track, (lap_count, driver_count) in totals.items():
        found = records.get(track, [])
        by_class = sorted((r for r in found if r["car_class"]), key=lambda r: class_sort_key(r["car_class"]))
        by_venue.setdefault(venue_for(track), []).append({
            "track_name": track,
            "lap_count": lap_count,
            "driver_count": driver_count,
            "classes": sorted(r["car_class"] for r in by_class),
            "fastest": min(found, key=lambda r: (r["lap_time"], r["lap_id"]), default=None),
            "records": by_class,        # V1.0.7: the fastest lap of EVERY class, in the leaderboard's order
        })
    for known in known_venue_names():
        by_venue.setdefault(known, [])

    cards = []
    for venue in sorted(by_venue, key=str.lower):
        layouts = sorted(by_venue[venue], key=lambda item: item["track_name"].lower())
        if q and not venue_matches_query(venue, [layout["track_name"] for layout in layouts], q):
            continue
        cards.append({
            "venue": venue,
            "venue_full": venue_full_name(venue),
            "lap_count": sum(item["lap_count"] for item in layouts),
            "layouts": layouts,
        })
    return {"venues": cards, "classes": known_class_names()}


def _best_per_class(*columns, where) -> Select:
    """The fastest lap of every track and class among the laps matching `where` (the earlier upload wins a tie, as on
    the leaderboards)."""
    ranked = (
        select(Lap.id.label("id"), func.row_number().over(
            partition_by=(Lap.track_name, Lap.car_class), order_by=(Lap.lap_time.asc(), Lap.id.asc())).label("rn"))
        .where(*where).subquery()
    )
    return select(*columns).join(ranked, ranked.c.id == Lap.id).where(ranked.c.rn == 1)


def class_records(db: Session) -> Dict[str, List[dict]]:
    """V1.0.7: {track: [the fastest official lap of each class]} — one query. A lap without a class (a client before
    0.6.3) is in the list with car_class None: it may be the fastest of the track, but it is no class record. Two
    spellings of one class count as one."""
    out: Dict[str, Dict[Optional[str], dict]] = {}
    rows = db.execute(
        select(Lap.id, Lap.track_name, Lap.lap_time, Lap.car_model, Lap.car_class, Lap.driver_id, Driver.display_name)
        .join(Driver, Driver.id == Lap.driver_id).where(Lap.id.in_(fastest_ids(db))).order_by(Lap.lap_time.asc(), Lap.id.asc())
    ).all()
    for row in rows:
        name = canonical_class(row.car_class)
        out.setdefault(row.track_name, {}).setdefault(name, {
            "lap_id": row.id, "lap_time": row.lap_time, "driver_id": row.driver_id, "driver_name": row.display_name,
            "car_model": row.car_model, "car_class": name,
        })
    return {track: list(found.values()) for track, found in out.items()}


# Outlines are derived from one lap file; reading it is the expensive part, so the
# result is cached in this process, keyed by the lap it came from (a new fastest
# lap automatically produces a new key). Small LRU: a handful of layouts at most.
_OUTLINE_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()


_OUTLINE_CACHE_LOCK = threading.Lock()


_OUTLINE_CACHE_SIZE = 64


def _outline_from_lap(lap: Lap, points: int = OUTLINE_POINTS) -> dict:
    path = _telemetry_file(lap)
    series = load_lap(path, ["speed"])
    if "pos_x" not in series.raw or "pos_z" not in series.raw:
        raise AnalysisError("This lap has no position data.", "no_position_data")
    grid, step = make_grid(float(series.dist[0]), float(series.dist[-1]), series.length / (points - 1))
    mirror, info = resolve_mirror(series)
    xy = track_xy(series, grid, mirror)
    sectors = sector_distances(series, lap.sector_times or [])
    return {
        "track_name": lap.track_name,
        "source_lap_id": lap.id,
        "length_m": round(series.length, 1),
        "x": json_series(xy[0], 1),
        "y": json_series(xy[1], 1),
        "grid": {"start": round(float(grid[0]), 3), "step": round(float(step), 4), "count": int(len(grid))},
        "sectors": sectors,
        "mirrored": mirror,
        **info,
    }


class _Flight:
    """One outline being computed right now (V1.0.6): everybody else who needs it waits for this one."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.outline: Optional[dict] = None
        self.error: Optional[BaseException] = None


_OUTLINE_FLIGHTS: Dict[tuple, _Flight] = {}
OUTLINE_WAIT_S = 120.0


def _outline_once(key: tuple, lap: Lap, points: int) -> dict:
    """The outline of `lap` for the cache key `key` — computed by ONE caller however many ask at the same
    time (the first call after a restart used to read the same lap file once per request); the others wait
    for that result. An error goes to everybody who waited for it. A waiter that hears nothing for
    OUTLINE_WAIT_S computes it itself (never a deadlock)."""
    with _OUTLINE_CACHE_LOCK:
        cached = _OUTLINE_CACHE.get(key)
        if cached is not None:
            _OUTLINE_CACHE.move_to_end(key)
            return cached
        flight = _OUTLINE_FLIGHTS.get(key)
        leader = flight is None
        if leader:
            flight = _OUTLINE_FLIGHTS[key] = _Flight()
    if not leader:
        if flight.done.wait(OUTLINE_WAIT_S):
            if isinstance(flight.error, StorageNotReadable):   # the warm-up (read only) failed, an ordinary call may not
                return _outline_from_lap(lap, points)
            if flight.error is not None:
                raise flight.error
            return flight.outline
        return _outline_from_lap(lap, points)
    try:
        outline = _outline_from_lap(lap, points)
        with _OUTLINE_CACHE_LOCK:
            _OUTLINE_CACHE[key] = outline
            while len(_OUTLINE_CACHE) > _OUTLINE_CACHE_SIZE:
                _OUTLINE_CACHE.popitem(last=False)
        flight.outline = outline
        return outline
    except BaseException as exc:
        flight.error = exc
        raise
    finally:
        with _OUTLINE_CACHE_LOCK:
            _OUTLINE_FLIGHTS.pop(key, None)
        flight.done.set()


def _outline_for_track(db: Session, track_name: str, points: int = OUTLINE_POINTS) -> dict:
    """The outline of a layout from its fastest valid lap that has position data; HTTPException 404
    when there is none."""
    candidates = db.execute(
        select(Lap).where(visible_filter(), Lap.track_name == track_name)
        .order_by(Lap.lap_time.asc(), Lap.id.asc()).limit(OUTLINE_CANDIDATES)
    ).scalars().all()
    if not candidates:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No valid lap on this track yet.")
    last_error = "No lap with usable position data."
    for lap in candidates:
        key = (lap.track_name, lap.id) if points == OUTLINE_POINTS else (lap.track_name, lap.id, points)
        try:
            return _outline_once(key, lap, points)
        except HTTPException as exc:  # file gone / outside storage: try the next lap
            last_error = str(exc.detail)
            continue
        except AnalysisError as exc:
            last_error = str(exc)
            continue
    raise HTTPException(status.HTTP_404_NOT_FOUND, last_error)


def prewarm_outlines(stop: Optional[threading.Event] = None, limit: int = _OUTLINE_CACHE_SIZE,
                     pause_s: float = 0.0) -> dict:
    """V1.0.6: the outlines the circuit cards ask for (CARD_POINTS), computed after the start in the
    background — the first /circuits/cards after a restart read one lap file per layout and was slow.
    Busiest layouts first, at most `limit` (what the cache holds), one after the other in their own short
    session; `stop` ends it between two layouts. A layout that fails is skipped and logged, never an error.
    V1.0.6 WP-11 (A3): read only — it never puts a lap into quarantine — and it stops at the first file that is missing or
    unreadable (the storage is not there). Returns {"warmed", "failed", "layouts", "aborted"}."""
    from server.core.database import SessionLocal

    with SessionLocal() as db:
        names = [name for (name,) in db.execute(
            select(Lap.track_name).where(visible_filter()).group_by(Lap.track_name)
            .order_by(func.count(Lap.id).desc(), Lap.track_name).limit(limit)).all()]
    warmed = failed = 0
    aborted = False
    for name in names:
        if stop is not None and stop.is_set():
            break
        try:
            with SessionLocal() as db, read_only_access():   # V1.0.6 (A3): only reads, never a quarantine
                _outline_for_track(db, name, CARD_POINTS)
            warmed += 1
        except StorageNotReadable as exc:
            logger.error("Warming the circuit outlines stopped at %s: a telemetry file is %s (is the storage "
                         "folder mounted?). No lap was changed.", name, exc)
            aborted = True
            break
        except HTTPException:   # no lap with position data: the cards say so themselves
            failed += 1
        except Exception:  # noqa: BLE001 — warming is an optimisation, never a reason to stop
            logger.exception("Warming the outline of %s failed", name)
            failed += 1
        if pause_s:
            time.sleep(pause_s)
    logger.info("Circuit outlines warmed: %d of %d layouts (%d without an outline)", warmed, len(names), failed)
    return {"warmed": warmed, "failed": failed, "layouts": len(names), "aborted": aborted}


@router.get("/circuits/outline")
def circuit_outline(
    track_name: str = Query(min_length=1, max_length=200),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """The shape of a layout, taken from its fastest valid lap that has position
    data (no stored track files to maintain; a layout nobody has driven has no
    outline). Includes the lap length and, when known, the sector boundaries."""
    return _outline_for_track(db, track_name)


CARD_POINTS = 240
CARD_MAX_TRACKS = 30


@router.get("/circuits/cards")
def circuit_cards(
    track_name: List[str] = Query(min_length=1, max_length=CARD_MAX_TRACKS),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """V1.0.5: what the circuit cards need for several layouts in ONE answer (before: two requests per
    layout) — the outline (a small one, 240 points) and the signed-in driver's own best official lap there.
    {"tracks": {track_name: {"outline": {...} | null, "error": str | null, "status": int | null,
    "my_best": lap row | null, "my_class_bests": {class: lap row}}}}. V1.0.7: my_class_bests is the driver's best OFFICIAL
    lap per class (what the class records are compared with; a lap held for review is not in it)."""
    names = list(dict.fromkeys(n for n in track_name if 0 < len(n) <= 200))
    mine: Dict[str, Lap] = {}
    if names:
        fastest = (
            select(Lap.track_name.label("track_name"), func.min(Lap.lap_time).label("best"))
            .where(Lap.driver_id == viewer.id, official_filter(), Lap.track_name.in_(names))
            .group_by(Lap.track_name).subquery()
        )
        rows = db.execute(
            select(Lap).join(fastest, (Lap.track_name == fastest.c.track_name) & (Lap.lap_time == fastest.c.best))
            .where(Lap.driver_id == viewer.id, official_filter()).order_by(Lap.id.desc())
        ).scalars().all()
        for lap in rows:   # newest first, so the earliest of equal times wins
            mine[lap.track_name] = lap
    by_class: Dict[str, Dict[str, dict]] = {}
    if names:
        for lap in db.execute(
            _best_per_class(Lap, where=(Lap.driver_id == viewer.id, official_filter(), Lap.track_name.in_(names), Lap.car_class.is_not(None)))
            .order_by(Lap.lap_time.asc(), Lap.id.asc())
        ).scalars():
            by_class.setdefault(lap.track_name, {}).setdefault(canonical_class(lap.car_class), _lap_row(lap))
    tracks: Dict[str, dict] = {}
    for name in names:
        entry = {"outline": None, "error": None, "status": None, "my_best": _lap_row(mine[name]) if name in mine else None,
                 "my_class_bests": by_class.get(name, {})}
        try:
            entry["outline"] = _outline_for_track(db, name, CARD_POINTS)
        except HTTPException as exc:
            entry["error"], entry["status"] = str(exc.detail), exc.status_code
        tracks[name] = entry
    return {"tracks": tracks}


def _driver_laps_for(db: Session, driver_id: int, track_name: str, car_model: Optional[str]):
    """Official laps only: what a theoretical best may be made of."""
    stmt = select(Lap).where(Lap.driver_id == driver_id, Lap.track_name == track_name, official_filter())
    if car_model:
        stmt = stmt.where(Lap.car_model == car_model)
    return db.execute(stmt.order_by(Lap.id.asc()).limit(2000)).scalars().all()


@router.get("/analysis/theoretical-best")
def theoretical_best_lap(
    track_name: str = Query(min_length=1, max_length=200),
    # Required — a theoretical best only makes sense for ONE car model
    car_model: str = Query(min_length=1, max_length=100),
    driver_id: Optional[int] = Query(default=None, ge=1),
    conditions: str = Query(default="auto", pattern="^(auto|dry|mixed|wet|unknown|all)$"),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """A driver's theoretical best on a layout with one car model: the sector-based ideal (best
    S1 + S2 + S3 of their OFFICIAL laps, the main figure since V1.0.5) and the finer figure over 10–25
    mini-sectors at the corners — per mini-sector the second-best time of the fastest laps (within
    1.5 % of the best, at most 10; server/analysis/lap_insights.py theoretical_best), shown as an upper
    bound. A CALCULATED figure: stretches of different laps, never driven as one lap.

    Track conditions are not mixed silently: laps are grouped as dry / mixed /
    wet (share of the lap on a wet surface, server/analysis/lap_insights.py) or unknown (older laps
    without that signal). `conditions=auto` uses the group of the driver's fastest lap;
    every other group is reported with its lap count, never folded in. `all` mixes them on
    request (and says so). Grip level and track temperature are reported as a spread.

    From the database only (the per-lap profiles are stored at upload), so it costs no
    file reads. Another driver's figure uses their valid laps only, like everything else."""
    target_id = driver_id or viewer.id
    target = db.get(Driver, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    laps = _driver_laps_for(db, target_id, track_name, car_model)
    described = []
    for lap in laps:
        stats = lap.lap_stats if isinstance(lap.lap_stats, dict) else {}
        session = stats.get("session") if isinstance(stats.get("session"), dict) else {}
        described.append({"lap": lap, "lap_time": lap.lap_time, "conditions": condition_class(stats),
                          "grip": session.get("track_grip_level"), "track_temp": lap.track_temp})
    summary = conditions_summary(described)
    if conditions == "auto":
        fastest = min(described, key=lambda d: (d["lap_time"], d["lap"].id)) if described else None
        selected = fastest["conditions"] if fastest else None
    else:
        selected = conditions
    chosen = described if selected == "all" else [d for d in described if d["conditions"] == selected]
    used_summary = conditions_summary(chosen) if chosen else None
    # V1.0.5: + the stored corners (the mini-sectors follow them), lap number and date (the views
    # named the database id as "lap #1915")
    result = theoretical_best([
        {"id": d["lap"].id, "lap_time": d["lap"].lap_time, "sector_times": d["lap"].sector_times,
         "lap_number": d["lap"].lap_number, "recorded_at": d["lap"].recorded_at,
         "profile": (d["lap"].lap_stats or {}).get("profile") if isinstance(d["lap"].lap_stats, dict) else None,
         "corners": (d["lap"].lap_stats or {}).get("corners") if isinstance(d["lap"].lap_stats, dict) else None}
        for d in chosen
    ])
    return {
        "driver_id": target_id, "driver_name": target.display_name, "track_name": track_name,
        "car_model": car_model, "found": result is not None, "result": result, "calculated": True,
        "conditions": {
            "selected": selected,
            "groups": summary["groups"],
            "excluded_laps": len(described) - len(chosen),
            "laps_without_conditions": summary["groups"].get("unknown", {}).get("laps", 0),
            "mixed_on_request": selected == "all" and len(summary["groups"]) > 1,
            "grip_levels": used_summary["grip_levels"] if used_summary else [],
            "track_temp_c": used_summary["track_temp_c"] if used_summary else None,
            "varying": bool(used_summary and used_summary["varying"]),
        },
        "laps_without_profile": sum(
            1 for d in chosen if not (isinstance(d["lap"].lap_stats, dict) and d["lap"].lap_stats.get("profile"))),
    }


@router.get("/analysis/sessions")
def driving_sessions(
    track_name: Optional[str] = Query(default=None, max_length=200),
    car_model: Optional[str] = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
    viewer: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """Your sessions (stints): consecutive laps on one track, car and session type
    without a pause longer than 15 minutes — with robust consistency figures (median,
    spread of the clean laps, how many within 0.5 s of the best), the lap-time trend over
    the stint, and fuel / virtual energy / tyre wear per lap. Your own laps only."""
    # V1.0.6 (A2): the sessions are cut over all of your laps, then the track / car filter acts
    rows = read_cut(db, (Lap.lap_stats,), viewer.id, track_name=track_name, car_model=car_model, limit=1500)
    sessions = group_sessions([{**lap, "stats": row.lap_stats} for lap, row in zip(lap_dicts(rows), rows)])
    sessions = [s for s in sessions if any(matches_validity(lap, validity) for lap in s["laps"])]
    marks = marks_for_ids(db, [lap["id"] for s in sessions[:limit] for lap in s["laps"]])
    for session in sessions[:limit]:
        session["laps"] = [{**lap, **marks[lap["id"]]} for lap in session["laps"] if matches_validity(lap, validity)]
    return {"sessions": sessions[:limit], "total": len(sessions)}


CORNER_HISTORY_MAX = 20


@router.get("/analysis/corner-history")
def corner_history(
    lap_id: int = Query(ge=1),
    limit: int = Query(default=10, ge=1, le=CORNER_HISTORY_MAX),
    viewer: Driver = Depends(lap_viewer),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """The corners of the same driver's EARLIER laps that count (official_filter) on the same layout with the same car
    model, as stored at upload (server/analysis/lap_insights.py "corners": [apex, braking point, min
    speed, full-throttle point, exit speed] per corner). From the database only — the coach
    compares a corner of Lap 1 with how the driver usually drives it ("in 4 of your last 5
    laps ..."). A lap in review or not scored says nothing about how he usually drives."""
    return corner_history_data(db, _lap_for_viewer(db, lap_id, viewer), limit)


def corner_history_data(db: Session, lap: Lap, limit: int = 10) -> dict:
    """The answer of /analysis/corner-history for an already authorised lap.

    V1.0.5: each earlier lap also carries `session_type` and the day it was driven
    (`recorded_at`), so the page can say "8 Dec · lap 3 · Race" instead of a bare lap number
    that repeats from session to session."""
    stmt = (
        select(Lap).where(Lap.driver_id == lap.driver_id, Lap.track_name == lap.track_name,
                          Lap.car_model == lap.car_model, official_filter(), Lap.id != lap.id,
                          Lap.lap_stats.is_not(None))
        .where((Lap.recorded_at < lap.recorded_at) | ((Lap.recorded_at == lap.recorded_at) & (Lap.id < lap.id)))
        .order_by(Lap.recorded_at.desc(), Lap.id.desc()).limit(limit * 3)
    )
    rows = []
    for other in db.execute(stmt).scalars():
        corners = (other.lap_stats or {}).get("corners") if isinstance(other.lap_stats, dict) else None
        if corners:
            rows.append(other)
        if len(rows) >= limit:
            break
    own = (lap.lap_stats or {}).get("corners") if isinstance(lap.lap_stats, dict) else None
    return {
        "lap_id": lap.id,
        "corners": own or [],
        "laps": [{"id": r.id, "lap_number": r.lap_number, "lap_time": r.lap_time, "recorded_at": r.recorded_at,
                  "session_type": r.session_type, "corners": r.lap_stats["corners"]} for r in rows],
    }


def corner_history_body(db: Session, lap: Lap, limit: int = 10) -> bytes:
    """The same as JSON bytes, for /analysis/compare?include=corner_history."""
    import json
    from fastapi.encoders import jsonable_encoder
    return json.dumps(jsonable_encoder(corner_history_data(db, lap, limit)), separators=(",", ":")).encode("utf-8")


def _best_sectors(laps: Sequence[Lap]) -> Optional[List[dict]]:
    usable = [lap for lap in laps if is_official(lap) and isinstance(lap.sector_times, list) and len(lap.sector_times) == 3
              and all(isinstance(s, (int, float)) and s > 0 for s in lap.sector_times)]
    if not usable:
        return None
    out = []
    for i in range(3):
        pick = min(usable, key=lambda lap: (lap.sector_times[i], lap.id))
        out.append({"sector": i + 1, "time": round(float(pick.sector_times[i]), 3), "lap_id": pick.id,
                    "lap_number": pick.lap_number})
    return out


@router.get("/analysis/lap-sectors")
def lap_sectors(
    lap_id: int = Query(ge=1),
    viewer: Driver = Depends(lap_viewer),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """Sector times of every lap of the SESSION this lap belongs to (same grouping as the Stint
    Analyzer), the fastest DRIVEN sector of the session and of all the driver's official laps on this
    layout and car model — each with the lap it comes from — and this lap's potential per sector
    (its sector minus the best). The sum of best sectors is a calculated figure, labelled so."""
    lap = _lap_for_viewer(db, lap_id, viewer)
    stmt = select(Lap).where(Lap.driver_id == lap.driver_id, Lap.track_name == lap.track_name,
                             Lap.car_model == lap.car_model)
    if lap.driver_id != viewer.id:
        stmt = stmt.where(visible_filter())
    laps = db.execute(stmt.order_by(Lap.id.desc()).limit(1500)).scalars().all()
    # V1.0.6 (A2): the session is cut over ALL the driver's laps, not only the ones of this track and car
    cut = read_session(db, (Lap.sector_times,), lap.driver_id, lap.id, visible_only=lap.driver_id != viewer.id)
    session_rows = cut or [lap]
    marks = marks_for_ids(db, [row.id for row in session_rows]) if lap.driver_id == viewer.id else {}
    session_best = _best_sectors(session_rows)
    personal_best = _best_sectors(laps)

    def potential(best):
        if not best or not (isinstance(lap.sector_times, list) and len(lap.sector_times) == 3
                            and all(isinstance(s, (int, float)) and s > 0 for s in lap.sector_times)):
            return None
        return [round(float(lap.sector_times[i]) - best[i]["time"], 3) for i in range(3)]

    ideal = lambda best: round(sum(b["time"] for b in best), 3) if best else None  # noqa: E731
    return {
        "lap_id": lap.id,
        "laps": [{"id": row.id, "lap_number": row.lap_number, "lap_time": row.lap_time, "is_valid": row.is_valid,
                  "sector_times": row.sector_times, **marks.get(row.id, {})} for row in session_rows],
        "session_best": session_best, "session_ideal": ideal(session_best),
        "personal_best": personal_best, "personal_ideal": ideal(personal_best),
        "potential_session": potential(session_best), "potential_personal": potential(personal_best),
        "calculated": True,
    }
