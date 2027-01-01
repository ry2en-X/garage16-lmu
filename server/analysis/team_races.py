"""
team_races.py — V1.2.1.1: several recorded sessions looked at as one race of one car.

Two uses:
  * a team race: a race with driver changes. Every driver recorded his own stints on his own PC.
  * without a team: two stints of one driver that were recorded apart (a restart, a lost connection).

The rule everything here follows: laps of two cars are never mixed, also when both are the same model in the same livery,
in the same race, at the same time. Nothing is ever put together by itself:

  1. Only the driver himself can give his session into a race, and only into one of a team he is in.
  2. What one car cannot do is refused, whoever wants it: another track, model or kind of session, another race (the
     session's clock started at another time), driving at the same moment as somebody else in the car, and, when LMU
     said so (client 1.2.1.1 on), another game server or another slot on it. Two cars never have the same slot at a time.
  3. Without LMU's word (an older client, or another livery or number) nobody can know. Then the owner of the race has to
     confirm the session.
  4. All of this is asked again for every single lap each time the race is read: what was driven later, in the other
     car of the team, does not get in through a session that is part of the race already.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

from server.analysis.stints import RACE_SESSIONS

ZERO_TOLERANCE_S = 300.0      # two PC clocks; two races of one server are further apart
TOGETHER_S = 5.0              # two laps of one car touch at the line, they do not overlap
LONGEST_RACE_S = 30 * 3600.0
REFUSED = ("other_server", "other_car", "other_race", "simultaneous", "recorded_twice")
MAX_PARTS = 60


@dataclass(frozen=True)
class Car:
    """Which car of which race: from the lap the race was made with."""

    zero_at: float
    server: Optional[str] = None
    slot: Optional[int] = None
    name: Optional[str] = None      # LMU's name of the car: team, livery and number


def zero_at(lap) -> float:
    """Unix time at which the clock of the lap's session stood at zero. `started_at` is LMU's session time."""
    return float(lap.recorded_at or 0) - float(lap.lap_time or 0.0) - float(lap.started_at or 0.0)


def where(lap) -> Tuple[Optional[str], Optional[int]]:
    context = lap.lap_context if isinstance(lap.lap_context, dict) else {}
    server, slot = context.get("race_server"), context.get("slot")
    return (server, slot) if isinstance(server, str) and isinstance(slot, int) else (None, None)


def car_of_lap(lap) -> Car:
    server, slot = where(lap)
    return Car(zero_at(lap), server, slot, lap.car_name)


def verdict(lap, car: Car) -> str:
    """"same": LMU says it is this car in this race. "unknown": nothing speaks against it, nobody knows. Else a REFUSED."""
    server, slot = where(lap)
    known = server is not None and car.server is not None
    if known and server != car.server:
        return "other_server"
    if abs(zero_at(lap) - car.zero_at) > ZERO_TOLERANCE_S:
        return "other_race"
    if not known:
        return "unknown"
    if slot != car.slot:
        return "other_car"
    return "same" if lap.car_name == car.name else "unknown"


class _Driven:
    """When who was driving, by the clock of the session, which all of them share."""

    def __init__(self, laps: Sequence, car: Car) -> None:
        self.start = np.array([float(lap.started_at or 0.0) for lap in laps])
        self.end = self.start + np.array([float(lap.lap_time or 0.0) for lap in laps])
        self.driver = np.array([lap.driver_id for lap in laps])
        self.same = np.array([verdict(lap, car) == "same" for lap in laps], dtype=bool)

    def conflict(self, lap, same: bool) -> Optional[str]:
        """Somebody else drove while this lap was driven: "simultaneous", it was another car. Unless LMU says of both that they
        are this car: then two PCs recorded the same lap ("recorded_twice")."""
        start = float(lap.started_at or 0.0)
        shared = np.minimum(self.end, start + float(lap.lap_time or 0.0)) - np.maximum(self.start, start)
        hit = (shared > TOGETHER_S) & (self.driver != lap.driver_id)
        if not hit.any():
            return None
        return "recorded_twice" if same and self.same[hit].all() else "simultaneous"


def sort_out(laps: Sequence, car: Car, others: Sequence, *, proven: bool = False) -> Tuple[list, dict]:
    """(the laps that can be this car's, why how many of the others cannot). `proven`: only those LMU says so of. A driver
    whose session is in by LMU's word has not been asked about one without it ("unknown")."""
    fit, out, driven = [], {}, _Driven(others, car)
    for lap in laps:
        why = verdict(lap, car)
        if why not in REFUSED:
            why = driven.conflict(lap, why == "same") or why
        if why in REFUSED or (proven and why != "same"):
            out[why] = out.get(why, 0) + 1
        else:
            fit.append(lap)
    return fit, out


def check(laps: Sequence, car: Car, others: Sequence) -> Tuple[Optional[str], bool]:
    """(why this session cannot be part of the race or None, LMU itself says it is this car) — for a session somebody wants
    to give in. Driving at the same moment as somebody else refuses the whole session: then it is the other car."""
    fit, out = sort_out(laps, car, others)
    if "simultaneous" in out:
        return "simultaneous", False
    if not fit:
        return (max(out, key=lambda why: out[why]) if out else "no_laps"), False
    return None, all(verdict(lap, car) == "same" for lap in fit)


def is_race(session_type: Optional[int]) -> bool:
    return session_type in RACE_SESSIONS


def driver_changes(rows: Sequence[dict], laps: dict) -> List[dict]:
    """Where another driver (or another recording) goes on: after which lap, and the time nobody recorded. That time holds the
    way into the pits, the stop and the way out: the two halves of that lap belong to two PCs."""
    found = []
    for before, after in zip(rows, rows[1:]):
        a, b = laps[before["id"]], laps[after["id"]]
        if before["part"] == after["part"]:
            continue
        end = float(a.recorded_at or 0)
        found.append({"after_lap_id": before["id"], "next_lap_id": after["id"], "from": a.driver_id, "to": b.driver_id,
                      "unrecorded_s": round(max(float(b.recorded_at or 0) - float(b.lap_time or 0.0) - end, 0.0), 1)})
    return found


def driver_figures(result: dict, drivers: dict) -> List[dict]:
    """Per driver, in the order they got in: stints, laps, time at the wheel, best, median, fuel."""
    from statistics import median

    out = []
    for driver_id in dict.fromkeys(row["driver_id"] for row in result["laps"]):
        rows = [row for row in result["laps"] if row["driver_id"] == driver_id]
        clean = [row for row in rows if row["clean"]]
        times = [row["lap_time"] for row in clean]
        fuel = [row["fuel_used_l"] for row in clean if row["fuel_used_l"] is not None]
        counting = [row["lap_time"] for row in rows if row["counts"] and row["lap_time"]]
        out.append({"driver_id": driver_id, "name": drivers.get(driver_id), "stints": len({row["stint"] for row in rows}), "laps": len(rows),
                    "driven_s": round(sum(row["lap_time"] or 0.0 for row in rows), 1), "clean_laps": len(clean),
                    "best": round(min(counting), 3) if counting else None, "median": round(median(times), 3) if times else None,
                    "fuel_per_lap_l": round(median(fuel), 2) if fuel else None})
    return out
