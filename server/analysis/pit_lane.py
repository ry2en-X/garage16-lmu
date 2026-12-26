"""server/analysis/pit_lane.py — what driving through the pit lane costs on a track (V1.2, for the client's calculator).

From the races of all drivers: the laps of a stop minus as many median laps minus the time the car stood. The class makes
little difference (the speed limit is the same for all), so every car counts."""

from __future__ import annotations

from typing import Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.analysis.lap_insights import group_sessions
from server.analysis.stints import RACE_SESSIONS, analyse_session
from server.core.models import Lap

MAX_LAPS = 1500                      # the newest race laps on the track
MAX_LOSSES = 60
LEAST_S, MOST_S = 5.0, 120.0         # outside: a repair, a tow, a lap that is missing


def pit_lane_losses(db: Session, track_name: str) -> List[float]:
    rows = db.execute(
        select(Lap.id, Lap.driver_id, Lap.lap_number, Lap.lap_time, Lap.is_valid, Lap.recorded_at, Lap.session_type, Lap.track_name, Lap.car_model,
               Lap.car_name, Lap.review_status, Lap.sector_times, Lap.track_temp, Lap.lap_stats, Lap.lap_context)
        .where(Lap.track_name == track_name, Lap.session_type.in_(list(RACE_SESSIONS))).order_by(Lap.id.desc()).limit(MAX_LAPS)).all()
    drivers: Dict[int, list] = {}
    for row in rows:
        drivers.setdefault(row.driver_id, []).append({
            "id": row.id, "lap_number": row.lap_number, "lap_time": row.lap_time, "is_valid": row.is_valid, "recorded_at": row.recorded_at,
            "session_type": row.session_type, "track_name": row.track_name, "car_model": row.car_model or row.car_name,
            "sector_times": row.sector_times, "track_temp": row.track_temp, "stats": row.lap_stats, "context": row.lap_context})
    losses: List[float] = []
    for laps in drivers.values():
        for session in group_sessions(laps):
            full = {lap["id"]: lap for lap in laps}
            for stop in analyse_session([full[lap["id"]] for lap in session["laps"]], session_type=session["session_type"])["pit_stops"]:
                if stop["kind"] == "stop" and stop["loss_s"] is not None and LEAST_S <= stop["loss_s"] - stop["stationary_s"] <= MOST_S:
                    losses.append(stop["loss_s"] - stop["stationary_s"])
    return losses[:MAX_LOSSES]
