"""
session_report.py — the dashboard's "My Sessions" and the session report (V1.0.5 WP-F).

One driver's laps are read with a handful of slim columns (no lap_stats, no telemetry) and cut into
sessions by exactly the function the Stint Analyzer uses (server/analysis/lap_insights.py
group_sessions, SESSION_GAP_SECONDS) — so "a session" on the dashboard and in the Stint Analyzer is the
same set of laps, and the key lap (the last lap of the session) opens the same session there.

The report of a session says how it went against the driver's own history on that track and car:
best lap and gap to the personal best, median and spread, whether it is a new personal best and in
which sector the session came closest to (or beat) the best sector time before it. Sector times can be
missing (null): a sector with no figure is left out, never guessed.

The same report is built by the API (dashboard) and by the Discord bot (server/api/v1/dashboard.py,
discord_bot/bot.py), so both always say the same.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.analysis.lap_insights import group_sessions
from server.catalog.catalog import short_track_name as _short
from server.core.models import Lap
from server.laps.official import NOT_OFFICIAL

MAX_LAPS_READ = 8000       # slim rows; far more than a driver drives in a season of this platform so far


# LMU mSession: 0..4 practice / test day, 5..8 qualifying, 9 warm-up (and anything unknown: "other"), 10..13 race
KIND_RANGES = {"practice": (0, 4), "qualifying": (5, 8), "race": (10, 13)}


def session_kind(session_type: Optional[int]) -> str:
    """LMU mSession: 0..4 practice / test day, 5..8 qualifying, 9 warm-up, 10..13 race."""
    if session_type is None:
        return "other"
    for kind, (low, high) in KIND_RANGES.items():
        if low <= session_type <= high:
            return kind
    return "other"


def _sectors(raw) -> Optional[List[float]]:
    if isinstance(raw, list) and len(raw) == 3 and all(isinstance(s, (int, float)) and not isinstance(s, bool) and s > 0 for s in raw):
        return [float(s) for s in raw]
    return None


def read_slim_laps(db: Session, driver_id: int) -> List[dict]:
    """Every lap of the driver as a slim dict (newest ids first are read; group_sessions orders them)."""
    rows = db.execute(
        select(Lap.id, Lap.lap_number, Lap.lap_time, Lap.is_valid, Lap.recorded_at, Lap.session_type,
               Lap.track_name, Lap.car_model, Lap.car_name, Lap.sector_times, Lap.review_status)
        .where(Lap.driver_id == driver_id).order_by(Lap.id.desc()).limit(MAX_LAPS_READ)
    ).all()
    return [{"id": r.id, "lap_number": r.lap_number, "lap_time": r.lap_time, "is_valid": bool(r.is_valid),
             "recorded_at": r.recorded_at, "session_type": r.session_type, "track_name": r.track_name,
             "car_model": r.car_model or r.car_name, "sector_times": r.sector_times, "stats": None,
             # official = counts on the leaderboards (not held for review, not quarantined)
             "official": bool(r.is_valid) and r.review_status not in NOT_OFFICIAL} for r in rows]


def sessions_of(laps: List[dict]) -> List[dict]:
    """Newest first; each with key_lap_id (its last lap) and the kind of session."""
    sessions = group_sessions(laps)
    for session in sessions:
        session["key_lap_id"] = session["laps"][-1]["id"]
        session["kind"] = session_kind(session["session_type"])
    return sessions


def summarize(session: dict) -> dict:
    """The row of "My Sessions": figures over the valid laps only (the same rule as the Stint Analyzer)."""
    valid = [lap for lap in session["laps"] if lap["is_valid"] and lap["lap_time"]]
    best = min(valid, key=lambda lap: lap["lap_time"]) if valid else None
    cons = session.get("consistency") or {}
    return {
        "key_lap_id": session["key_lap_id"],
        "track_name": session["track_name"],
        "car_model": session["car_model"],
        "session_type": session["session_type"],
        "kind": session["kind"],
        "started": session["started"],
        "ended": session["ended"],
        "lap_count": len(session["laps"]),
        "valid_count": len(valid),
        "best": round(best["lap_time"], 3) if best else None,
        "best_lap_id": best["id"] if best else None,
        "median": cons.get("median"),
        "stdev": cons.get("stdev"),
        "clean_laps": cons.get("clean_laps"),
        # lap list, slim: opened on demand in the browser, no second request
        "laps": [{"id": lap["id"], "n": lap["lap_number"], "t": lap["lap_time"], "v": lap["is_valid"]}
                 for lap in session["laps"]],
    }


def _best_sectors(laps: List[dict]) -> List[Optional[float]]:
    best: List[Optional[float]] = [None, None, None]
    for lap in laps:
        if not lap.get("is_valid"):
            continue
        sectors = _sectors(lap.get("sector_times"))
        if sectors is None:
            continue
        for i, value in enumerate(sectors):
            if best[i] is None or value < best[i]:
                best[i] = value
    return best


def build_report(session: dict, all_laps: List[dict]) -> dict:
    """The report of one session (from sessions_of) against the driver's history (all slim laps)."""
    row = summarize(session)
    ids = {lap["id"] for lap in session["laps"]}
    in_session = [lap for lap in all_laps if lap["id"] in ids]
    before = [lap for lap in all_laps if lap["id"] not in ids and lap["track_name"] == session["track_name"]
              and lap["car_model"] == session["car_model"] and lap["is_valid"] and lap["lap_time"]
              and (lap["recorded_at"] or 0) <= (session["started"] or 0)]
    # A personal best is only claimed with OFFICIAL laps (review finding K5): a lap held for the
    # track-limits review may still be rejected — the report must not post it as a new PB.
    prior_best = min((lap["lap_time"] for lap in before if lap.get("official", True)), default=None)
    best = row["best"]
    official_best = min((lap["lap_time"] for lap in in_session
                         if lap.get("official", True) and lap["is_valid"] and lap["lap_time"]), default=None)
    first_time = official_best is not None and prior_best is None
    new_pb = official_best is not None and (prior_best is None or official_best < prior_best)
    sectors_now = _best_sectors(in_session)
    sectors_before = _best_sectors(before)
    sector_rows = []
    for i in range(3):
        if sectors_now[i] is None:
            continue
        delta = round(sectors_now[i] - sectors_before[i], 3) if sectors_before[i] is not None else None
        sector_rows.append({"sector": i + 1, "best": round(sectors_now[i], 3), "delta": delta})
    comparable = [s for s in sector_rows if s["delta"] is not None]
    strongest = min(comparable, key=lambda s: s["delta"]) if comparable else None
    return {
        **{k: row[k] for k in ("key_lap_id", "track_name", "car_model", "session_type", "kind", "started", "ended",
                               "lap_count", "valid_count", "best", "best_lap_id", "median", "stdev", "clean_laps")},
        "personal_best": round(min(prior_best, best), 3) if best is not None and prior_best is not None else best,
        "prior_best": round(prior_best, 3) if prior_best is not None else None,
        # seconds slower than the personal best of this track and car (0 = this session set it)
        "gap_to_pb": None if best is None or prior_best is None else round(max(best - prior_best, 0.0), 3),
        "improvement": round(prior_best - official_best, 3) if new_pb and prior_best is not None else None,
        "new_pb": new_pb,
        "first_time": first_time,
        "sectors": sector_rows,
        "strongest_sector": strongest,
    }


def report_for(db: Session, driver_id: int, key_lap_id: Optional[int] = None) -> Optional[dict]:
    """The report of the driver's newest session, or of the one whose last lap is key_lap_id."""
    laps = read_slim_laps(db, driver_id)
    sessions = sessions_of(laps)
    if not sessions:
        return None
    if key_lap_id is None:
        session = sessions[0]
    else:
        session = next((s for s in sessions if s["key_lap_id"] == key_lap_id), None)
        if session is None:
            return None
    return build_report(session, laps)


def _fmt(seconds: Optional[float]) -> str:
    if seconds is None or seconds <= 0:
        return "—"
    minutes, secs = divmod(seconds, 60)
    return f"{int(minutes)}:{secs:06.3f}"


def discord_text(report: dict, driver_name: str) -> Dict[str, str]:
    """{"title", "description"} of the Discord message (English, like the other bot messages)."""
    kinds = {"practice": "Practice", "qualifying": "Qualifying", "race": "Race", "other": "Session"}
    lines = [f"**{driver_name}** · {kinds.get(report['kind'], 'Session')} · {report['lap_count']} laps"]
    if report["best"] is not None:
        if report["first_time"]:
            lines.append(f"Best: **{_fmt(report['best'])}** (first laps on this combination)")
        elif report["new_pb"]:
            lines.append(f"Best: **{_fmt(report['best'])}** — new personal best, {report['improvement']:.3f} s faster")
        else:
            lines.append(f"Best: **{_fmt(report['best'])}** (+{report['gap_to_pb']:.3f} s to the personal best {_fmt(report['prior_best'])})")
    if report["median"] is not None:
        spread = f" · spread ±{report['stdev']:.2f} s" if report.get("stdev") is not None else ""
        lines.append(f"Median: {_fmt(report['median'])}{spread}")
    strongest = report.get("strongest_sector")
    if strongest:
        sign = "+" if strongest["delta"] > 0 else "−" if strongest["delta"] < 0 else "±"
        lines.append(f"Closest to the best: sector {strongest['sector']} ({sign}{abs(strongest['delta']):.3f} s)")
    return {"title": f"📋 Session report: {_short(report['track_name'])} — {report['car_model']}"[:256],
            "description": "\n".join(lines)[:4000]}
