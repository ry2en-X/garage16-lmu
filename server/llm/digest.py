"""The data an assistant gets — small, pre-computed, readable.

Every function takes the database session and the driver the key belongs to, checks access exactly as
the website does (server/analysis/lap_access.py: own laps always, other drivers' laps only when
valid), and returns a JSON-able dict. Tables are {"columns": [...], "rows": [[...], ...]} or CSV text
(channel samples) — far fewer bytes and tokens than a list of objects. Numbers are rounded to what
the website shows (telemetry_analysis.DECIMALS_BY_UNIT).

Sizes, for orientation (5.4 km lap): overview ~2 KB, one lap ~1.5 KB, the default channel table
(8 channels, 20 m) ~25 KB before gzip / ~8 KB after, a comparison with the corner table ~6 KB.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Sequence

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from server.analysis import corner_list
from server.analysis.analysis_reference import LapContext, resolve_reference
from server.analysis.comparison import _compute_comparison
from server.analysis.corners import CORNER_KEYS
from server.analysis.lap_access import _available_keys, _open_lap
from server.analysis.racing_line import map_mirror
from server.analysis.telemetry_analysis import (
    AnalysisError,
    channel_decimals,
    common_range,
    load_lap,
    logical_columns,
    resample,
)
from server.analysis.telemetry_channels import CATALOG, DEFAULT_CHANNELS
from server.core.models import Driver, Lap
from server.laps.lap_marks import marks_for_laps
from server.laps.official import is_official, official_filter, validity_filter

MAX_ROWS = 600
DEFAULT_STEP_M = 20.0
MAX_LIST = 100
# The car's place in LMU's world (V1.2), as recorded: metres, y is up. Not in the catalog, because the
# website draws them as the track map and not as a graph. Every lap of a track shares one coordinate system.
POSITION_DECIMALS = 2
POSITION_KEYS = {"pos_x": "World position x", "pos_y": "World position y (height)", "pos_z": "World position z"}
REFERENCE_KINDS = {"garage16_best": "wr", "team_best": "team_best", "my_best": "my_best"}


def _sector_text(sector_times) -> Optional[str]:
    """E.g. 32.46/null/null: a missing sector time (stored as None since V1.0.5) is "null", never 0.0."""
    return "/".join("null" if s is None else str(_r(s)) for s in (sector_times or [])) or None


def _r(value, digits: int = 3):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return round(number, digits) if np.isfinite(number) else None


def _table(columns: Sequence[str], rows: Iterable[Sequence]) -> dict:
    return {"columns": list(columns), "rows": [list(row) for row in rows]}


def _when(lap: Lap, timespec: str = "minutes") -> Optional[str]:
    """When the lap was driven (recorded_at: unix seconds from the client), else uploaded, in UTC."""
    if lap.recorded_at:
        return datetime.fromtimestamp(int(lap.recorded_at), tz=timezone.utc).isoformat(timespec=timespec)
    return lap.uploaded_at.isoformat(timespec=timespec) if lap.uploaded_at else None


def _reason(lap: Lap) -> Optional[str]:
    return None if lap.is_valid else (lap.invalid_reason or "invalid")


# V1.1: "valid" alone does not say whether a lap counts for leaderboards and records
_SCORING = {"held": "in review, not counted yet", "pending": "in review, counts meanwhile",
            "not_scored": "not scored: left the track", "quarantined": "set aside, does not count"}


def _scoring(lap: Lap) -> str:
    return _SCORING.get(lap.review_status, "counts") if lap.is_valid else "invalid"


def _why(marks: dict) -> Optional[str]:
    """"beyond the track edge (corner 5, 1234 m); ..." — the reasons of server/laps/lap_marks.py as one text."""
    out = []
    for r in marks["reasons"]:
        where = [f"corner {r['corner']}"] if r.get("corner") else []
        where += [f"{r['at']:.0f} m"] if r.get("at") is not None else []
        out.append(r["text"] + (f" ({', '.join(where)})" if where else ""))
    return "; ".join(out) or None


def _counting_note(*laps: Lap) -> dict:
    """V1.1: said once, clearly, when an answer is about laps that do not count."""
    parts = [f"Lap {lap.id}: {_scoring(lap)}" + (", its time was measured by Garage16, not by LMU" if lap.lap_time_source == "measured" else "")
             for lap in laps if not is_official(lap)]
    return {"not_counting": ". ".join(parts) + ". Its time is no best and no reference."} if parts else {}


def _lap_brief(lap: Lap, driver_name: Optional[str] = None) -> dict:
    out = {
        "id": lap.id,
        "track": lap.track_name,
        "car": lap.car_model or lap.car_name,
        "class": lap.car_class,
        "lap_number": lap.lap_number,
        "lap_time": _r(lap.lap_time),
        "sectors": [_r(s) for s in (lap.sector_times or [])],
        "valid": bool(lap.is_valid),
        "scoring": _scoring(lap),
        "counts": is_official(lap),
        "track_temp": _r(lap.track_temp, 1),
        "air_temp": _r(lap.ambient_temp, 1),
        "date": _when(lap),
        "lap_time_source": lap.lap_time_source or "lmu",
        "lmu_version": lap.game_version if lap.game_version is not None else "unknown",
    }
    if driver_name is not None:
        out["driver"] = driver_name
    if not lap.is_valid:
        out["invalid_reason"] = _reason(lap)
    session = object_session(lap)
    if session is not None and not is_official(lap):
        out["reasons"] = marks_for_laps(session, [lap])[lap.id]["reasons"]
    return out


def _bad_request(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


# ---------------------------------------------------------------------------
# Lists
# ---------------------------------------------------------------------------

def overview(db: Session, viewer: Driver) -> dict:
    """Who the key belongs to and what they have driven: per track and car the best lap that counts."""
    total = db.query(func.count(Lap.id)).filter(Lap.driver_id == viewer.id).scalar() or 0
    valid = db.query(func.count(Lap.id)).filter(Lap.driver_id == viewer.id, Lap.is_valid.is_(True)).scalar() or 0
    car = func.coalesce(Lap.car_model, Lap.car_name)
    rows = db.execute(
        select(Lap.track_name, car, Lap.car_class, func.count(Lap.id), func.max(Lap.uploaded_at))
        .where(Lap.driver_id == viewer.id)
        .group_by(Lap.track_name, car, Lap.car_class)
        .order_by(func.max(Lap.uploaded_at).desc())
        .limit(40)
    ).all()
    # slowest first, so the fastest lap of each track and car is the one the dict keeps
    best = dict(
        ((track, model), (lap_id, time))
        for track, model, lap_id, time in db.execute(
            select(Lap.track_name, car, Lap.id, Lap.lap_time)
            .where(Lap.driver_id == viewer.id, official_filter())
            .order_by(Lap.lap_time.desc())
        ).all()
    )
    combos = []
    for track, model, car_class, count, last in rows:
        lap_id, time = best.get((track, model), (None, None))
        combos.append([track, model, car_class, count, _r(time), lap_id, last.date().isoformat() if last else None])
    return {
        "driver": {"id": viewer.id, "name": viewer.display_name},
        "laps": {"total": int(total), "valid": int(valid)},
        "driven": _table(["track", "car", "class", "laps", "best_valid_lap_time", "best_lap_id", "last_driven"], combos),
        "hint": "Use list_laps for lap ids, lap_summary / lap_telemetry for one lap, compare_laps for two.",
    }


def list_laps(db: Session, viewer: Driver, *, track: Optional[str] = None, car: Optional[str] = None,
              valid_only: bool = False, limit: int = 20, before_id: Optional[int] = None,
              validity: Optional[str] = None) -> dict:
    """The driver's own laps, newest first (V1.1 validity: all, valid or invalid)."""
    limit = max(1, min(int(limit or 20), MAX_LIST))
    stmt = select(Lap).where(Lap.driver_id == viewer.id)
    if track:
        stmt = stmt.where(func.lower(Lap.track_name).contains(track.strip().lower()))
    if car:
        needle = car.strip().lower()
        stmt = stmt.where(func.lower(func.coalesce(Lap.car_model, Lap.car_name)).contains(needle))
    if valid_only:
        stmt = stmt.where(Lap.is_valid.is_(True))
    stmt = stmt.where(*validity_filter(validity))
    if before_id:
        stmt = stmt.where(Lap.id < int(before_id))
    laps = db.execute(stmt.order_by(Lap.id.desc()).limit(limit + 1)).scalars().all()
    more = len(laps) > limit
    laps = laps[:limit]
    marks = marks_for_laps(db, laps)
    rows = [[lap.id, _when(lap),
             lap.track_name, lap.car_model or lap.car_name, lap.lap_number, _r(lap.lap_time),
             _sector_text(lap.sector_times), bool(lap.is_valid),
             _reason(lap), _scoring(lap), _why(marks[lap.id]), _r(lap.track_temp, 1), lap.lap_time_source or "lmu", lap.game_version]
            for lap in laps]
    return {
        **_table(["id", "date", "track", "car", "lap_no", "lap_time", "sectors", "valid", "invalid_reason", "scoring", "why_not_counted", "track_temp",
                  "lap_time_source", "lmu_version"], rows),
        "next_before_id": laps[-1].id if more and laps else None,
    }


# ---------------------------------------------------------------------------
# One lap
# ---------------------------------------------------------------------------

_STAT_SKIP = {"profile", "segments", "fuel_sector_l"}


def lap_summary(db: Session, viewer: Driver, lap_id: int) -> dict:
    """One lap: times, conditions, validity with the findings, the per-lap figures and which channels
    its file holds."""
    lap, path, name = _open_lap(db, int(lap_id), viewer)
    stats = lap.lap_stats if isinstance(lap.lap_stats, dict) else {}
    figures = {}
    for key, value in stats.items():
        if key in _STAT_SKIP:
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            figures[key] = _r(value)
        elif isinstance(value, (str, bool)) or value is None:
            figures[key] = value
        elif isinstance(value, list) and len(value) <= 8 and all(isinstance(v, (int, float, type(None))) for v in value):
            figures[key] = [_r(v) for v in value]
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    findings = [
        {k: f.get(k) for k in ("code", "kind", "message", "distance", "lap_dist", "severity") if f.get(k) is not None}
        for f in (validation.get("findings") or []) if isinstance(f, dict)
    ][:10]
    try:
        channels = _available_keys(path) + sorted(set(POSITION_KEYS) & logical_columns(path))
    except AnalysisError:
        channels = []
    return {
        "lap": _lap_brief(lap, name),
        "own": lap.driver_id == viewer.id,
        **_counting_note(lap),
        "validation": {"status": validation.get("status"), "findings": findings},
        "figures": figures,
        "channels_available": channels,
    }


def _parse_channels(channels) -> List[str]:
    """The keys asked for, catalog channels and POSITION_KEYS, in their order and without repeats."""
    if channels is None or channels == "" or channels == []:
        return list(DEFAULT_CHANNELS)
    if isinstance(channels, str):
        channels = [c.strip() for c in channels.split(",")]
    keys = [str(c).strip() for c in channels if str(c).strip()]
    unknown = [k for k in keys if k not in CATALOG and k not in POSITION_KEYS]
    if unknown:
        raise _bad_request(f"Unknown channel(s): {', '.join(unknown[:5])}. list_channels shows the keys.")
    if len(keys) > 16:
        raise _bad_request("At most 16 channels per request.")
    return list(dict.fromkeys(keys))


def _load(lap_id: int, path, keys: Sequence[str], extra_columns: Sequence[str] = ()):
    try:
        return load_lap(path, keys, extra_columns)
    except AnalysisError as exc:
        raise _bad_request(f"Lap {lap_id}: {exc}")


def lap_telemetry(db: Session, viewer: Driver, lap_id: int, *, channels=None, step_m: float = DEFAULT_STEP_M,
                  start_m: Optional[float] = None, end_m: Optional[float] = None, max_rows: int = MAX_ROWS,
                  mode: str = "sample") -> dict:
    """One lap's channels on a distance grid, as CSV text (first columns: distance in m, time in s).
    The step widens by itself so the table never exceeds max_rows; ask for a stretch (start_m/end_m) to
    look closer. mode="minmax" (V1.0.4) adds <key>_min and <key>_max per row: the lowest and highest
    RAW sample (50 Hz) in that row's stretch — peaks between grid points (a damper spike, the lowest
    ride height, a short lock-up) are not lost.
    V1.2: pos_x, pos_y, pos_z are the car's world position. `position` then says whether a map drawn
    with x to the right and z upwards shows the track mirrored (negate x)."""
    if mode not in ("sample", "minmax"):
        raise _bad_request("mode must be sample or minmax.")
    keys = _parse_channels(channels)
    step_m = float(step_m or DEFAULT_STEP_M)
    if not 1.0 <= step_m <= 20.0:
        raise _bad_request("step_m must be between 1 and 20 (the analysis grid's finest and coarsest step).")
    max_rows = max(20, min(int(max_rows or MAX_ROWS), MAX_ROWS))
    lap, path, name = _open_lap(db, int(lap_id), viewer)
    catalog_keys = [k for k in keys if k in CATALOG]
    position_keys = [k for k in keys if k in POSITION_KEYS]
    series = _load(lap.id, path, catalog_keys, position_keys)
    lo, hi = float(series.dist[0]), float(series.dist[-1])
    if start_m is not None:
        lo = max(lo, float(start_m))
    if end_m is not None:
        hi = min(hi, float(end_m))
    if hi - lo < 10.0:
        raise _bad_request("The requested stretch does not overlap the lap (lap length "
                           f"{float(series.dist[-1]):.0f} m).")
    result = _compute_comparison(series, None, lap, None, catalog_keys, lo, hi, step_m, max_rows, whole_lap=False)
    grid = result["grid"]
    count = grid["count"]
    columns = ["dist_m", "time_s"]
    data = [[_r(grid["start"] + i * grid["step"], 1) for i in range(count)], result["time"]["a"]]
    units = {"dist_m": "m", "time_s": "s"}
    missing = []
    for key in keys:
        if key in POSITION_KEYS:
            values = series.raw.get(key)
            if values is None:
                missing.append(key)
                continue
            columns.append(key)
            units[key] = "m"
            at_grid = resample(series, values, grid["start"] + grid["step"] * np.arange(count), discrete=False)
            data.append([_r(v, POSITION_DECIMALS) for v in at_grid])
            continue
        channel = result["channels"].get(key)
        values = channel.get("a") if channel else None
        if values is None:
            missing.append(key)
            continue
        columns.append(key)
        units[key] = CATALOG[key].unit
        decimals = channel_decimals(CATALOG[key].unit, CATALOG[key].discrete)
        fmt = lambda v: None if v is None or not np.isfinite(v) else (int(round(v)) if decimals == 0 else round(float(v), decimals))  # noqa: E731
        data.append([fmt(v) for v in values])
        if mode == "minmax":
            lows, highs = _cell_extremes(series, key, grid["start"], grid["step"], count)
            columns += [f"{key}_min", f"{key}_max"]
            units[f"{key}_min"] = units[f"{key}_max"] = CATALOG[key].unit
            data += [[fmt(v) for v in lows], [fmt(v) for v in highs]]
    buf = io.StringIO()
    buf.write(",".join(columns) + "\n")
    for i in range(count):
        buf.write(",".join("" if col[i] is None else str(col[i]) for col in data) + "\n")
    return {
        "lap": _lap_brief(lap, name),
        **_counting_note(lap),
        "grid": {"start_m": grid["start"], "step_m": grid["step"], "rows": count},
        "units": units,
        "missing_channels": missing,
        **({"position": _position_note(series)} if any(k in units for k in position_keys) else {}),
        "sector_ends_m": [_r(d, 0) for d in (result.get("sectors", {}).get("a") or [])],
        "csv": buf.getvalue(),
    }


def _position_note(series) -> dict:
    """How to draw pos_x/pos_z: the same mirror decision as the website's track map."""
    mirrored, decided = map_mirror(series)
    return {"mirrored": bool(mirrored), "mirror_from_data": bool(decided)}


def _cell_extremes(series, key: str, start: float, step: float, count: int):
    """Lowest and highest native sample within [d - step/2, d + step/2) of every grid point d."""
    from server.analysis.telemetry_analysis import channel_values

    values = channel_values(series, key)
    lows, highs = [None] * count, [None] * count
    if values is None:
        return lows, highs
    edges = start - step / 2.0 + step * np.arange(count + 1)
    idx = np.searchsorted(series.dist, edges)
    for i in range(count):
        chunk = values[idx[i]:idx[i + 1]]
        chunk = chunk[np.isfinite(chunk)]
        if chunk.size:
            lows[i], highs[i] = float(chunk.min()), float(chunk.max())
    return lows, highs


def setup_data(db: Session, viewer: Driver, lap_ids) -> dict:
    """Setup figures of one lap or a stint from every sample (see server/llm/setup_data.py)."""
    from server.llm.setup_data import setup_data as compute

    if isinstance(lap_ids, (int, str)):
        lap_ids = [lap_ids]
    try:
        ids = [int(i) for i in lap_ids]
    except (TypeError, ValueError):
        raise _bad_request("lap_ids must be lap ids (numbers).")
    return compute(db, viewer, ids)


# ---------------------------------------------------------------------------
# Two laps
# ---------------------------------------------------------------------------

_CORNER_SIDE = ("entry", "min", "exit", "brake", "brake_max", "turn_in", "throttle_on", "coast_s", "trail_s", "time")


def _reference_lap(db: Session, viewer: Driver, lap: Lap, reference: str, scope: str) -> Lap:
    kind = REFERENCE_KINDS.get(reference)
    if kind is None:
        raise _bad_request(f"reference must be one of {', '.join(REFERENCE_KINDS)}.")
    from server.api.v1.analysis import REASON_MESSAGES, _analysable

    found = resolve_reference(db, viewer, kind, LapContext.of(lap), scope=scope, exclude_lap_id=lap.id,
                              analysable=_analysable)
    if found.lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            REASON_MESSAGES.get(found.reason) or "No suitable reference lap.")
    return found.lap


def compare_laps(db: Session, viewer: Driver, lap_a: int, *, lap_b: Optional[int] = None,
                 reference: Optional[str] = None, scope: str = "model", segment_m: float = 100.0) -> dict:
    """Lap A against lap B (or against a reference: garage16_best, team_best, my_best).
    Positive delta = A is behind. Gives the sector deltas, the corner table (speeds in km/h, points
    in m from the line, times in s), where the most time is gained and lost, and the delta every
    `segment_m` metres."""
    if scope not in ("model", "class"):
        raise _bad_request("scope must be model or class.")
    row_a, path_a, name_a = _open_lap(db, int(lap_a), viewer)
    if lap_b is None:
        if not reference:
            raise _bad_request("Give lap_b or a reference (garage16_best, team_best, my_best).")
        lap_b = _reference_lap(db, viewer, row_a, reference, scope).id
    row_b, path_b, name_b = _open_lap(db, int(lap_b), viewer)
    if row_b.track_name != row_a.track_name:
        raise _bad_request(f"The laps are from different tracks ({row_a.track_name} / {row_b.track_name}).")
    segment_m = max(25.0, min(float(segment_m or 100.0), 1000.0))
    keys = [k for k in ("speed", "throttle", "brake", "gear") if k in CATALOG]
    load_keys = keys + [k for k in CORNER_KEYS if k in CATALOG and k not in keys]
    series_a = _load(row_a.id, path_a, load_keys)
    series_b = _load(row_b.id, path_b, load_keys)
    lo, hi = common_range(series_a, series_b)
    result = _compute_comparison(series_a, series_b, row_a, row_b, keys, lo, hi, 5.0, 8000, whole_lap=True,
                                 known_corners=corner_list.known(db, row_a.track_name))

    grid = result["grid"]
    delta = result.get("delta") or []
    every = max(1, int(round(segment_m / grid["step"])))
    segments = []
    previous = 0.0
    for i in range(every, len(delta), every):
        value = delta[i]
        if value is None:
            continue
        segments.append([_r(grid["start"] + (i - every) * grid["step"], 0), _r(grid["start"] + i * grid["step"], 0),
                         _r(value - previous, 3), _r(value, 3)])
        previous = value

    corners = []
    for corner in result.get("corners") or []:
        a, b = corner.get("a") or {}, corner.get("b") or {}
        corners.append([corner.get("n"), _r(corner.get("start"), 0), _r(corner.get("apex"), 0), _r(corner.get("end"), 0),
                        _r(corner.get("delta"), 3)]
                       + [_r(a.get(k), 2) for k in _CORNER_SIDE] + [_r(b.get(k), 2) for k in _CORNER_SIDE])
    sector_a, sector_b = row_a.sector_times or [], row_b.sector_times or []
    sectors = [[i + 1, _r(sa), _r(sb), _r(sa - sb)] for i, (sa, sb) in enumerate(zip(sector_a, sector_b))
               if sa is not None and sb is not None]
    facts = result.get("delta_facts") or {}
    other_version = row_a.game_version is not None and row_b.game_version is not None and row_a.game_version != row_b.game_version
    return {
        "lap_a": _lap_brief(row_a, name_a),
        "lap_b": _lap_brief(row_b, name_b),
        **_counting_note(row_a, row_b),
        # V1.1: an LMU update can change cars and tracks
        **({"lmu_version_note": "The laps were driven in different LMU versions; part of the difference may come from the game."} if other_version else {}),
        "lap_time_delta": _r((row_a.lap_time or 0) - (row_b.lap_time or 0)),
        "sign": "positive = lap A slower than lap B",
        "sectors": _table(["sector", "a", "b", "delta"], sectors),
        "biggest_gain_and_loss": facts,
        "corners": _table(["n", "start_m", "apex_m", "end_m", "delta_s"]
                          + [f"a_{k}" for k in _CORNER_SIDE] + [f"b_{k}" for k in _CORNER_SIDE], corners),
        "corner_columns": {"entry/min/exit": "km/h", "brake/turn_in/throttle_on": "m from the line",
                           "brake_max": "%", "coast_s/trail_s/time": "s"},
        "delta_by_segment": _table(["from_m", "to_m", "segment_delta_s", "cumulative_delta_s"], segments),
        # V1.0.5: the delta (and corner deltas) are calibrated to the official lap-time difference;
        # residual_s = what the telemetry alone measured differently (measurement uncertainty)
        "delta_calibration": result.get("delta_calibration"),
        "recording_start": {side: result.get("start", {}).get(side) for side in ("a", "b")},
    }


# ---------------------------------------------------------------------------
# Sessions, leaderboards, catalog
# ---------------------------------------------------------------------------

_SESSION_LAP_KEYS = ("id", "lap_number", "lap_time", "is_valid", "counts", "review_status", "lap_time_source", "why_not_counted", "clean", "stint", "fuel_used_l", "fuel_end_l",
                     "tyre_wear_avg_pct", "track_temp", "position", "in_pit")


def stint_session(db: Session, viewer: Driver, lap_id: int) -> dict:
    """The session a lap belongs to: stints, pit stops, tyre sets, summary and every lap (compact)."""
    from server.api.v1.stints import stint_session as session_endpoint

    result = session_endpoint(lap_id=int(lap_id), viewer=viewer, db=db, _rl=None)
    laps = [{**lap, "why_not_counted": _why(lap)} if lap.get("reasons") else lap for lap in result.get("laps") or []]
    present = [k for k in _SESSION_LAP_KEYS if any(k in lap for lap in laps)]
    rows = [[_r(lap.get(k)) if isinstance(lap.get(k), float) else lap.get(k) for k in present] for lap in laps]

    def slim(items, limit=40):
        out = []
        for item in (items or [])[:limit]:
            if isinstance(item, dict):
                out.append({k: (_r(v) if isinstance(v, float) else v) for k, v in item.items()
                            if not isinstance(v, (list, dict)) or (isinstance(v, list) and len(v) <= 12)})
        return out

    return {
        "driver": result.get("driver"),
        "track": result.get("track_name"),
        "car": result.get("car_model"),
        "started": str(result.get("started")) if result.get("started") else None,
        "ended": str(result.get("ended")) if result.get("ended") else None,
        "reference_lap_time": result.get("reference_lap_time"),
        "summary": {k: (_r(v) if isinstance(v, float) else v) for k, v in (result.get("summary") or {}).items()
                    if not isinstance(v, (dict, list))},
        "stints": slim(result.get("stints")),
        "pit_stops": slim(result.get("pit_stops")),
        "tyre_sets": slim(result.get("tyre_sets")),
        "laps": _table(present, rows),
        # V1.0.5 WP-G: the driver's own words about the set-up of this session (set-up diary)
        "session_note": _session_note(db, viewer, lap_id),
    }


def _session_note(db: Session, viewer: Driver, lap_id: int):
    from server.analysis.training_history import notes_for_laps
    from server.api.v1.stints import _teammate_ids
    from server.core.models import Lap

    lap = db.get(Lap, int(lap_id))
    if lap is None:
        return None
    found = notes_for_laps(db, viewer.id, _teammate_ids(db, viewer), [lap])
    return found[0]["note"] if found else None


def leaderboard(db: Session, *, track: str, car_class: Optional[str] = None, car: Optional[str] = None,
                limit: int = 10) -> dict:
    """The public leaderboard of a track (best valid lap per driver), by class or by car model."""
    from server.api.v1.leaderboard import car_leaderboard, class_leaderboard

    limit = max(1, min(int(limit or 10), 50))
    track = _match_track(db, track)
    if car:
        entries = car_leaderboard(track, car, limit=limit, days=None, team_id=None, db=db)
    elif car_class:
        entries = class_leaderboard(track, car_class, limit=limit, days=None, team_id=None, db=db)
    else:
        raise _bad_request("Give car_class (e.g. Hypercar, GT3, LMP2) or car (a car model).")
    rows = []
    for rank, e in enumerate(entries, start=1):
        d = e.model_dump() if hasattr(e, "model_dump") else dict(e)
        rows.append([rank, d.get("driver_name"), _r(d.get("lap_time")),
                     _sector_text(d.get("sector_times")), d.get("lap_id")])
    return {"track": track, "car_class": car_class, "car": car,
            **_table(["rank", "driver", "lap_time", "sectors", "lap_id"], rows)}


def _match_track(db: Session, track: str) -> str:
    """The stored track name for what the assistant typed ("spa" -> the full name)."""
    track = (track or "").strip()
    if not track:
        raise _bad_request("track is required.")
    names = [n for (n,) in db.execute(select(Lap.track_name).distinct()).all() if n]
    if track in names:
        return track
    hits = [n for n in names if track.lower() in n.lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No track matches '{track}'. Known: {', '.join(sorted(names)[:30])}")
    raise _bad_request(f"'{track}' matches several tracks: {', '.join(sorted(hits)[:10])}")


def channels() -> dict:
    """Every channel key with label and unit — for lap_telemetry's `channels`."""
    rows = [[key, ch.label, ch.unit, ch.group] for key, ch in CATALOG.items()]
    rows += [[key, label, "m", "Position"] for key, label in POSITION_KEYS.items()]
    return {"default": list(DEFAULT_CHANNELS), **_table(["key", "label", "unit", "group"], rows)}


def tracks(db: Session) -> dict:
    """Every track and class with valid laps on this server."""
    rows = db.execute(
        select(Lap.track_name, Lap.car_class, func.count(Lap.id))
        .where(Lap.is_valid.is_(True)).group_by(Lap.track_name, Lap.car_class).order_by(Lap.track_name)
    ).all()
    return _table(["track", "class", "valid_laps"], [list(r) for r in rows])
