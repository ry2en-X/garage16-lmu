"""
training_history.py — one driver's sessions on one track and car model over time, the set-up
diary notes that belong to them, and the progress towards a lap-time goal (V1.0.5 WP-G).

Everything comes from slim lap columns (no telemetry file, no lap_stats): a session of 3 laps
costs three small rows. Sessions are made exactly like the Stint Analyzer makes them
(lap_insights.group_sessions: same track, car model and session type, no pause > 15 minutes).

Figures per session (valid laps only; another driver's laps are valid ones anyway):
  best         the fastest valid lap (and its id: the page opens the lap analysis with it)
  median       median of the pace laps = valid laps not slower than 107 % of the valid median
  consistency  robust spread (1.4826 * MAD) of the pace laps' times, in the order driven. With
               5 or more pace laps the linear trend is removed first (a driver who gets faster
               through a stint is not "inconsistent"); with 3 or 4 it is not (a trend line through
               so few laps would only fit the noise) and "detrended" says so. Fewer than 3 pace
               laps: no figure at all — better nothing than a number made of one or two laps.
  track_temp   median of the laps' track temperatures that were recorded
  sectors      the fastest valid sector 1/2/3 of the session; a sector that was not recorded
               (null) is left out of the minimum, and is null when no lap has it
  improvement  best / median against the PREVIOUS session of this combination (negative = faster)

The set-up note of a session is found by "the session that contains the note's session_start"
(+ same track, car model and session type): laps that arrive later change the session's end, not
its first lap, so the note stays with its session.
"""

from __future__ import annotations

import statistics
from typing import Dict, Iterable, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.analysis.lap_insights import OUTLIER_FRACTION, SESSION_GAP_SECONDS, group_sessions
from server.core.models import Lap, SessionNote, TrackGoal
from server.laps.official import visible_filter

MIN_PACE_LAPS = 3            # consistency needs at least this many pace laps
MIN_LAPS_TO_DETREND = 5
MAX_ROWS = 5000              # laps of one driver on one track that are read
MAX_SESSIONS = 300           # sessions returned (the newest)


def _num(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def car_key(lap) -> Optional[str]:
    return lap.car_model or lap.car_name


# ------------------------------------------------------------------------------ reading laps

def read_rows(db: Session, driver_id: int, track_name: str, *, valid_only: bool = False) -> List[dict]:
    """The driver's laps on one track as the slim dicts group_sessions reads (all car models — a
    lap of another car between two laps splits a session, as in the Stint Analyzer)."""
    stmt = select(Lap.id, Lap.lap_number, Lap.lap_time, Lap.is_valid, Lap.recorded_at, Lap.session_type,
                  Lap.track_name, Lap.car_model, Lap.car_name, Lap.sector_times, Lap.track_temp)
    stmt = stmt.where(Lap.driver_id == driver_id, Lap.track_name == track_name)
    if valid_only:
        stmt = stmt.where(visible_filter())
    rows = db.execute(stmt.order_by(Lap.id.desc()).limit(MAX_ROWS)).all()
    return [{"id": r.id, "lap_number": r.lap_number, "lap_time": r.lap_time, "is_valid": bool(r.is_valid),
             "recorded_at": r.recorded_at, "session_type": r.session_type, "track_name": r.track_name,
             "car_model": r.car_model or r.car_name, "sector_times": r.sector_times, "track_temp": r.track_temp}
            for r in rows]


def session_of_lap(rows: Sequence[dict], lap_id: int) -> Optional[dict]:
    """The session (group_sessions' dict) that holds this lap, or None."""
    for session in group_sessions(rows):
        if any(item["id"] == lap_id for item in session["laps"]):
            return session
    return None


# ------------------------------------------------------------------------------ notes

def note_dict(note: SessionNote) -> dict:
    return {"setup_name": note.setup_name, "text": note.text,
            "updated_at": note.updated_at.isoformat() if note.updated_at else None}


def note_matches(note, session: dict) -> bool:
    # The note keeps the start of the session over ALL its laps. A team mate's history is built from
    # the valid laps only, so it may start later (an invalid out-lap or first race lap) — up to one
    # session pause earlier still belongs to it. A previous session cannot match: it ended more than
    # a pause before this one began (that is what split them). Review finding W2, V1.0.5.
    return (note.track_name == session["track_name"] and note.car_model == session["car_model"]
            and note.session_type == session["session_type"]
            and (session["started"] or 0) - SESSION_GAP_SECONDS <= note.session_start <= (session["ended"] or 0))


def find_note(notes: Iterable, session: dict):
    """The note of a session (the most recently changed when several match), or None."""
    found = [n for n in notes if note_matches(n, session)]
    return max(found, key=lambda n: (n.updated_at.timestamp() if n.updated_at else 0, n.id)) if found else None


def notes_by_session(sessions: Sequence[dict], notes: Sequence) -> Dict[int, object]:
    """{index in sessions: note}"""
    return {i: n for i, s in enumerate(sessions) if (n := find_note(notes, s)) is not None}


def read_notes(db: Session, driver_id: int, track_name: str) -> List[SessionNote]:
    return db.execute(select(SessionNote).where(SessionNote.driver_id == driver_id,
                                                SessionNote.track_name == track_name)).scalars().all()


# ------------------------------------------------------------------------------ figures

def robust_spread(times: Sequence[float]) -> Optional[dict]:
    """1.4826 * MAD of the times in the order driven, the linear trend removed from 5 laps on."""
    values = [float(x) for x in times if x and x > 0]
    if len(values) < MIN_PACE_LAPS:
        return None
    detrended = len(values) >= MIN_LAPS_TO_DETREND
    if detrended:
        xs = list(range(len(values)))
        mean_x, mean_y = statistics.fmean(xs), statistics.fmean(values)
        slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values)) / sum((x - mean_x) ** 2 for x in xs)
        values = [y - slope * (x - mean_x) for x, y in zip(xs, values)]
    centre = statistics.median(values)
    mad = statistics.median([abs(v - centre) for v in values])
    return {"spread": round(1.4826 * mad, 3), "laps": len(values), "detrended": detrended}


def _valid_sectors(lap: dict) -> Optional[List[Optional[float]]]:
    sectors = lap.get("sector_times")
    if not isinstance(sectors, list) or len(sectors) != 3:
        return None
    return [round(float(s), 3) if _num(s) and s > 0 else None for s in sectors]


def best_sectors(laps: Iterable[dict]) -> List[Optional[float]]:
    """Fastest valid sector 1..3 (None where no valid lap has that sector)."""
    best: List[Optional[float]] = [None, None, None]
    for lap in laps:
        if not lap.get("is_valid"):
            continue
        for i, value in enumerate(_valid_sectors(lap) or []):
            if value is not None and (best[i] is None or value < best[i]):
                best[i] = value
    return best


def session_figures(session: dict, by_id: Dict[int, dict]) -> dict:
    laps = [by_id[item["id"]] for item in session["laps"] if item["id"] in by_id]
    valid = [lap for lap in laps if lap["is_valid"] and _num(lap["lap_time"]) and lap["lap_time"] > 0]
    best_lap = min(valid, key=lambda lap: (lap["lap_time"], lap["id"])) if valid else None
    pace = []
    if valid:
        limit = statistics.median([lap["lap_time"] for lap in valid]) * OUTLIER_FRACTION
        pace = [lap["lap_time"] for lap in valid if lap["lap_time"] <= limit]
    temps = [float(lap["track_temp"]) for lap in laps if _num(lap.get("track_temp"))]
    return {
        "started": session["started"],
        "ended": session["ended"],
        "session_type": session["session_type"],
        "laps": len(laps),
        "valid_laps": len(valid),
        "key_lap_id": laps[-1]["id"] if laps else None,
        "best": round(best_lap["lap_time"], 3) if best_lap else None,
        "best_lap_id": best_lap["id"] if best_lap else None,
        "best_lap_number": best_lap["lap_number"] if best_lap else None,
        "median": round(statistics.median(pace), 3) if pace else None,
        "consistency": robust_spread(pace),
        "track_temp": round(statistics.median(temps), 1) if temps else None,
        "sectors": best_sectors(laps),
    }


def goal_status(target: Optional[float], sector_targets: Optional[Sequence[float]], best: Optional[float],
                start: Optional[float], sectors: Sequence[Optional[float]]) -> dict:
    """Where a driver stands against a goal.

    gap          best - target (positive: still to find; <= 0: reached)
    progress_pct from the first session's best (start) to the goal, 0..100
    sectors      per sector the distance to the goal: from the goal's own sector times when it has
                 them, otherwise the total gap shared out in proportion to the best sector times
                 and marked "estimated" — only while the goal is not reached and all three best
                 sectors are known
    ideal        the sum of the best sectors (calculated, not a lap that was driven)"""
    out = {"target": round(target, 3) if target else None, "best": best, "start": start, "gap": None,
           "reached": None, "progress_pct": None, "sectors": None, "ideal": None, "ideal_gap": None}
    if not target:
        return out
    ideal = round(sum(sectors), 3) if len(sectors) == 3 and all(s is not None for s in sectors) else None
    out["ideal"] = ideal
    out["ideal_gap"] = round(ideal - target, 3) if ideal is not None else None
    if best is None:
        return out
    gap = round(best - target, 3)
    out["gap"], out["reached"] = gap, gap <= 0
    if gap <= 0:
        out["progress_pct"] = 100.0
    elif start is not None and start > target:
        out["progress_pct"] = round(max(0.0, min(100.0, (start - best) / (start - target) * 100.0)), 1)
    else:
        out["progress_pct"] = 0.0
    if sector_targets and len(sector_targets) == 3 and len(sectors) == 3 and all(s is not None for s in sectors):
        out["sectors"] = [{"sector": i + 1, "best": sectors[i], "target": round(float(sector_targets[i]), 3),
                           "gap": round(sectors[i] - float(sector_targets[i]), 3), "estimated": False}
                          for i in range(3)]
    elif gap > 0 and ideal:
        out["sectors"] = [{"sector": i + 1, "best": sectors[i], "target": None,
                           "gap": round(gap * sectors[i] / ideal, 3), "estimated": True} for i in range(3)]
    return out


def read_goal(db: Session, driver_id: int, track_name: str, car_model: str) -> Optional[TrackGoal]:
    return db.execute(select(TrackGoal).where(TrackGoal.driver_id == driver_id, TrackGoal.track_name == track_name,
                                              TrackGoal.car_model == car_model)).scalar_one_or_none()


def goal_dict(goal: TrackGoal) -> dict:
    return {"track_name": goal.track_name, "car_model": goal.car_model, "target_time": goal.target_time,
            "sector_times": goal.sector_times, "start_time": goal.start_time,
            "updated_at": goal.updated_at.isoformat() if goal.updated_at else None}


# ------------------------------------------------------------------------------ the history

def build_history(rows: Sequence[dict], car_model: str, notes: Sequence = (), goal: Optional[TrackGoal] = None,
                  *, with_notes: bool = True) -> dict:
    """rows: read_rows() of the track. Sessions of `car_model`, oldest first, with the figures above."""
    by_id = {row["id"]: row for row in rows}
    sessions = [s for s in group_sessions(rows) if s["car_model"] == car_model]
    sessions.reverse()                                   # group_sessions: newest first
    sessions = sessions[-MAX_SESSIONS:]
    found = notes_by_session(sessions, notes) if with_notes else {}
    out: List[dict] = []
    previous = None
    best_so_far = None
    for i, session in enumerate(sessions):
        row = session_figures(session, by_id)
        row["improvement"] = None
        if previous is not None and row["best"] is not None and previous["best"] is not None:
            row["improvement"] = {
                "best": round(row["best"] - previous["best"], 3),
                "median": round(row["median"] - previous["median"], 3)
                if row["median"] is not None and previous["median"] is not None else None,
            }
        row["personal_best"] = row["best"] is not None and (best_so_far is None or row["best"] < best_so_far)
        if row["best"] is not None:
            best_so_far = row["best"] if best_so_far is None else min(best_so_far, row["best"])
        row["note"] = note_dict(found[i]) if i in found else None
        out.append(row)
        previous = row if row["best"] is not None else previous
    firsts = [r["best"] for r in out if r["best"] is not None]
    overall = min(firsts) if firsts else None
    combined = best_sectors(row for row in rows if row["car_model"] == car_model)
    best_row = next((r for r in out if r["best"] == overall), None) if overall is not None else None
    return {
        "car_model": car_model,
        "sessions": out,
        "summary": {"sessions": len(out), "laps": sum(r["laps"] for r in out), "best": overall,
                    "best_lap_id": best_row["best_lap_id"] if best_row else None,
                    "first_best": firsts[0] if firsts else None, "sectors": combined,
                    "ideal": round(sum(combined), 3) if all(s is not None for s in combined) else None},
        "goal": ({**goal_dict(goal), **goal_status(goal.target_time, goal.sector_times, overall,
                                                    goal.start_time or (firsts[0] if firsts else None), combined)}
                 if goal else None),
    }


# ------------------------------------------------------------------------------ for the LLM interface

def notes_for_laps(db: Session, viewer_id: int, teammate_ids: Iterable[int], laps: Sequence[Lap]) -> List[dict]:
    """The sessions the given laps belong to, each {"lap_ids": [...], "note": {setup_name, text} | None}.
    A note is only given for the viewer's own sessions and a team mate's (the circle that may read
    it on the website); everybody else's sessions come with note None."""
    allowed = {viewer_id, *teammate_ids}
    out: List[dict] = []
    seen: Dict[tuple, dict] = {}
    cache: Dict[tuple, tuple] = {}
    for lap in laps:
        key = (lap.driver_id, lap.track_name)
        if key not in cache:
            rows = read_rows(db, lap.driver_id, lap.track_name)
            sessions = group_sessions(rows)
            notes = read_notes(db, lap.driver_id, lap.track_name) if lap.driver_id in allowed else []
            cache[key] = (sessions, notes)
        sessions, notes = cache[key]
        session = next((s for s in sessions if any(item["id"] == lap.id for item in s["laps"])), None)
        if session is None:
            continue
        ident = (lap.driver_id, session["track_name"], session["car_model"], session["session_type"], session["started"])
        if ident not in seen:
            note = find_note(notes, session)
            seen[ident] = {"lap_ids": [], "note": {"setup_name": note.setup_name, "text": note.text} if note else None}
            out.append(seen[ident])
        seen[ident]["lap_ids"].append(lap.id)
    return out
