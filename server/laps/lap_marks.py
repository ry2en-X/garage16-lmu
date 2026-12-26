"""
lap_marks.py — how an answer says what a lap is worth and why (V1.1, B1).

Every list and analysis answer with a driver's laps carries the same five fields:

  is_valid         the server's verdict
  review_status    null | pending | held | cleared | not_scored | quarantined
  lap_time_source  "lmu" | "measured" (LMU gave no time, the client measured it)
  counts           official (server/laps/official.py): only these laps count for bests, consistency, goals, forecasts
  reasons          why it does not (or may not) count, the most telling first; [] for a normal lap:
                   {code, kind, severity, text, [at], [until], [corner]} — at / until in metres from the line

Corners are numbered on the fastest official lap of the layout and car model (as stored at upload), so a lap that spun
or stopped early does not shift the numbers; without one, on the lap itself.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from server.core.models import Lap
from server.laps import track_limits
from server.laps.official import QUARANTINED, is_official, official_filter

MAX_REASONS = 20
CORNER_REACH_M = 300.0       # further than this behind an apex a place belongs to no corner
_ID_CHUNK = 500

TRACK_LIMITS, LMU, NO_TIME, PIT, DATA, ADMIN = "track_limits", "lmu", "no_lap_time", "pit_lane", "data", "admin"
_KINDS = {
    **dict.fromkeys(("four_wheels_off", "edge_exceeded", "track_limits_points", "late_track_limits", "wheels_off"), TRACK_LIMITS),
    **dict.fromkeys(("game_invalidated", "game_time_not_counted", "game_lap_not_counted", "game_last_lap_time_withdrawn",
                     "game_lap_time_changed", "penalty_added", "client_invalid", "client_invalid_unexplained"), LMU),
    "no_lap_time": NO_TIME, "pit_lane": PIT, "admin": ADMIN, "new_driver_record": ADMIN,
}
_GENERIC = ("client_invalid", "client_invalid_unexplained")      # says nothing the other reasons do not say better
# laps.invalid_reason texts (server/laps/lap_check.py, server/laps/validation.py) that have a code of their own
_TEXT_CODES = (
    ("client flagged this lap as invalid", "client_invalid"),
    ("telemetry file could not be parsed", "telemetry_unreadable"),
    ("validation error", "telemetry_unreadable"),
    ("telemetry file has no samples", "telemetry_too_few_samples"),
    ("telemetry is missing required columns", "telemetry_incomplete"),
    ("telemetry duration (", "telemetry_duration_mismatch"),
)
_CODE_OF_MESSAGE = {message: code for code, message in track_limits.MESSAGES.items()}
_AT = re.compile(r" at (\d+) m$")


def kind_of(code: str) -> str:
    return _KINDS.get(code, DATA)


def corner_at(corners: Optional[Sequence], at) -> Optional[int]:
    """The number (1..n) of the corner a place on the lap belongs to: from its braking point (else half way from the
    corner before) to the next corner's. `corners`: laps.lap_stats["corners"], [[apex, braking point | null, ...], ...]."""
    if not isinstance(at, (int, float)) or not isinstance(corners, list):
        return None
    found = previous = None
    for number, corner in enumerate(corners, start=1):
        apex, brake = corner[0], corner[1]
        if not isinstance(apex, (int, float)):
            return None
        start = brake if isinstance(brake, (int, float)) else (apex + previous) / 2.0 if previous is not None else apex - CORNER_REACH_M / 2
        if at < start:
            break
        found, previous = number, apex
    return found if found is not None and at - previous <= CORNER_REACH_M else None


def _from_text(text) -> dict:
    text = str(text)
    if text.startswith("admin:"):
        return {"code": "admin", "text": text[len("admin:"):].strip()}
    if text.startswith("track limits: "):
        body = text[len("track limits: "):]
        where = _AT.search(body)
        code = _CODE_OF_MESSAGE.get(body[:where.start()] if where else body)
        if code:
            return {"code": code, "text": track_limits.MESSAGES[code], **({"at": float(where.group(1))} if where else {})}
    code = next((code for prefix, code in _TEXT_CODES if text.startswith(prefix)), "telemetry_implausible")
    return {"code": code, "text": text}


def reasons_of(lap, corners: Optional[Sequence] = None) -> List[dict]:
    """`lap`: a Lap or a row with is_valid, review_status, invalid_reason and validation."""
    if lap.is_valid and lap.review_status in (None, "cleared"):
        return []
    validation = lap.validation if isinstance(lap.validation, dict) else {}
    found = []
    for f in (validation.get("findings") or []) + (validation.get("linked") or []):
        if isinstance(f, dict) and f.get("code") and f.get("severity") not in (None, track_limits.INFO):
            found.append({"code": f["code"], "severity": f["severity"], "text": track_limits.MESSAGES.get(f["code"], f["code"]),
                          **{k: f[k] for k in ("at", "until") if isinstance(f.get(k), (int, float))}})
    known = {f["code"] for f in found if f["severity"] == track_limits.INVALID}
    if not lap.is_valid:
        texts = lap.invalid_reason if isinstance(lap.invalid_reason, list) else [lap.invalid_reason] if lap.invalid_reason else []
        said = [{"severity": track_limits.INVALID, **_from_text(text)} for text in texts]
        found += [f for f in said if f["code"] not in known]
    fair_play = validation.get("fair_play")
    if lap.is_valid and isinstance(fair_play, dict) and fair_play.get("reason"):
        found.append({"code": fair_play["reason"], "severity": track_limits.REVIEW, "text": "a new driver's fastest lap on Garage16"})
    if lap.review_status == QUARANTINED:
        found.append({"code": "integrity_failed", "severity": track_limits.INVALID, "text": "the telemetry file no longer matches what was uploaded"})
    placed = {f["code"] for f in found if "at" in f}
    out, seen = [], set()
    for f in found:
        key = (f["code"], f.get("at"))
        if key in seen or ("at" not in f and f["code"] in placed):       # the client's report without the place the file shows
            continue
        seen.add(key)
        corner = corner_at(corners, f.get("at"))
        out.append({"code": f["code"], "kind": kind_of(f["code"]), "severity": f["severity"], "text": f["text"],
                    **{k: round(float(f[k]), 1) for k in ("at", "until") if k in f}, **({"corner": corner} if corner else {})})
    out.sort(key=lambda f: (f["severity"] != track_limits.INVALID, f["code"] in _GENERIC, f["kind"] != TRACK_LIMITS))
    return out[:MAX_REASONS]


def _marks(lap, corners=None) -> dict:
    return {"is_valid": bool(lap.is_valid), "review_status": lap.review_status, "lap_time_source": lap.lap_time_source or "lmu",
            "counts": is_official(lap), "reasons": reasons_of(lap, corners)}


def _own_corners(lap):
    if isinstance(lap, Lap):
        return lap.lap_stats.get("corners") if isinstance(lap.lap_stats, dict) else None
    return lap.corners


def _layout_corners(db: Session, laps: Iterable) -> Dict[tuple, list]:
    """{(track, car): the stored corners of its fastest official lap} — two queries, none when no lap needs it."""
    wanted = {(lap.track_name, lap.car_model or lap.car_name) for lap in laps
              if not (lap.is_valid and lap.review_status in (None, "cleared"))}
    if not wanted:
        return {}
    car = func.coalesce(func.nullif(Lap.car_model, ""), Lap.car_name)
    ranked = (select(Lap.id, Lap.track_name, car.label("car"),
                     func.row_number().over(partition_by=(Lap.track_name, car), order_by=(Lap.lap_time, Lap.id)).label("rank"))
              .where(official_filter(), Lap.lap_stats.is_not(None), Lap.track_name.in_({t for t, _c in wanted}),
                     car.in_({c for _t, c in wanted})).subquery())
    best = {r.id: (r.track_name, r.car) for r in db.execute(select(ranked).where(ranked.c.rank == 1)).all()}
    if not best:
        return {}
    rows = db.execute(select(Lap.id, Lap.lap_stats["corners"].label("corners")).where(Lap.id.in_(best))).all()
    return {best[r.id]: r.corners for r in rows if isinstance(r.corners, list) and r.corners}


def _fixed_corners(db: Session, laps: Iterable) -> Dict[str, list]:
    """V1.2: {track: its fixed corners} (server/analysis/corner_list.py), in the shape corner_at() takes."""
    from server.analysis.corner_list import known_of

    wanted = {lap.track_name for lap in laps if not (lap.is_valid and lap.review_status in (None, "cleared"))}
    return {track: [[apex, None] for apex in corners] for track, corners in known_of(db, sorted(wanted)).items()}


def marks_for_laps(db: Session, laps: Sequence) -> Dict[int, dict]:
    """{lap id: the five fields} for loaded Lap rows."""
    fixed = _fixed_corners(db, laps)
    layouts = _layout_corners(db, [lap for lap in laps if lap.track_name not in fixed])
    return {lap.id: _marks(lap, fixed.get(lap.track_name) or layouts.get((lap.track_name, lap.car_model or lap.car_name)) or _own_corners(lap)) for lap in laps}


def marks_for_ids(db: Session, ids: Iterable[int]) -> Dict[int, dict]:
    """The same for lap ids the caller already may show. The large columns are read only for laps that are not normal
    (a measured lap is never valid, server/laps/lap_check.py)."""
    ids = list(dict.fromkeys(ids))
    out = {i: {"is_valid": True, "review_status": None, "lap_time_source": "lmu", "counts": True, "reasons": []} for i in ids}
    special = []
    for k in range(0, len(ids), _ID_CHUNK):
        special += db.execute(select(Lap.id).where(Lap.id.in_(ids[k:k + _ID_CHUNK]),
                                                   or_(Lap.is_valid.is_(False), Lap.review_status.is_not(None)))).scalars()
    rows = []
    for k in range(0, len(special), _ID_CHUNK):
        rows += db.execute(
            select(Lap.id, Lap.track_name, Lap.car_model, Lap.car_name, Lap.is_valid, Lap.review_status, Lap.lap_time_source,
                   Lap.invalid_reason, Lap.validation, Lap.lap_stats["corners"].label("corners"))
            .where(Lap.id.in_(special[k:k + _ID_CHUNK]))).all()
    out.update(marks_for_laps(db, rows))
    return out
