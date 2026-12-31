"""strategy_reference.py — the slow way to the fastest race (V1.2.1.1), to check client/strategy/calc.py against.

It shares nothing with calc.py but the words. Everything is counted in whole units of `UNIT` laps of fuel, so that every amount that
can be filled in can really be tried: all numbers of stops, all stint lengths, all choices of stops for new tyres, all fillings. No
rule about what a good plan looks like, no bound, no order of preference. States that are the same in everything that matters later
(laps driven, fuel on board, age of the tyres, sets used) are followed once, with the least time spent: that is all it leaves out.
tried_one_by_one() does not even do that and lists every single plan; the tests compare the two.

Why whole units are enough: with stint lengths and tyre changes fixed, the best fillings are the solution of a flow problem whose
limits (tank, reserve, start, free amount during a prescribed wait) are whole units; such a problem has a best solution in whole units.

The race, as docs/STRATEGY.md describes it:
  - every stint has at least one lap and leaves `reserve` laps of fuel in the car;
  - at the finish `spare` laps of fuel are left (the reserve, and the lap more a timed race may have). Where the tank is too small for
    that, it is filled up at the last stop, and what is missing is charged with the time it would have taken, for comparing plans only;
  - a stop costs the lane and max(least, refuelling + tyres); a tyre loses `loss` s per lap with every lap it has driven;
  - a timed race ends at the first line after its time: with S stops it is planned for the smallest number of laps whose fastest plan
    lasts that long. The best race is the one with the least time to compare by. It is then also the one with the most laps when the
    time is up, and of those the one that is there first."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Optional

EPS = 1e-7


@dataclass(frozen=True)
class Case:
    """Amounts of fuel in units; `unit` of them drive one lap."""
    lap_time: float
    unit: int                      # units per lap
    tank: int                      # units
    reserve: int                   # units
    per_unit: float                # seconds to fill in one unit
    laps: Optional[int] = None
    seconds: Optional[float] = None
    lane: float = 25.0
    tyres: float = 12.0            # seconds per change
    least: float = 0.0
    loss: float = 0.0
    life: Optional[int] = None
    sets: Optional[int] = None
    must_change: bool = False
    min_stops: int = 0
    longest: Optional[int] = None  # laps, by the driving time allowed
    # from the middle of a race on; `laps` and `seconds` are then what is left, the running lap included
    driven: int = 0                # units of the running lap that are already driven
    fuel: Optional[int] = None     # units on board now; None = as many as are of use
    age: int = 0                   # laps of the tyres on the car
    set_left: Optional[int] = None  # laps they still last; None = `life`
    used: int = 1                  # sets used so far
    first: Optional[int] = None    # laps of the first stint at most

    @property
    def spare(self) -> int:
        return self.reserve + (0 if self.laps else self.unit)


    @property
    def running(self) -> bool:
        """In the middle of a race."""
        return self.fuel is not None

    def begin(self, laps: int) -> int:
        """Units at the start. What is driven of the running lap counts as if it were still on board, and still to drive."""
        return min(laps * self.unit + self.spare, self.tank) if self.fuel is None else self.fuel + self.driven

    def ends(self, laps: int, lost: float) -> float:
        return (laps - self.driven / self.unit) * self.lap_time + lost


def _stint_ok(case: Case, laps: int, fuel: int, first: bool) -> bool:
    if first and case.running and laps == 1:             # the running lap is brought home without a reserve
        return fuel >= case.unit
    if first and case.first is not None and laps > case.first:
        return False
    return fuel - laps * case.unit >= case.reserve and (case.longest is None or first and case.running or laps <= case.longest)


def _lasts(case: Case, sets: int, age: int, laps: int) -> bool:
    if sets == case.used and case.set_left is not None:
        return age - case.age + laps <= case.set_left
    return case.life is None or age + laps <= case.life


def _aging(case: Case, age: int, laps: int) -> float:
    return sum(case.loss * (age + lap) for lap in range(laps))


def least_time_lost(case: Case, laps: int, stops: int):
    """(seconds to compare plans by, the part of them that is not lost but missing in the tank) of the best plan with so many laps and
    stops, of equally good ones the one that lacks least; None: there is none."""
    states = {}                                          # (laps driven, fuel left, age of the tyres, sets used) -> seconds
    last = stops == 0

    def drive(target, driven, fuel, age, sets, seconds, ends):
        for count in ([laps - driven] if ends else range(1, laps - driven)):
            if count < 1 or not _stint_ok(case, count, fuel, not driven) or not _lasts(case, sets, age, count):
                continue
            if ends and case.must_change and sets < 2:
                continue
            left = fuel - count * case.unit
            lost = seconds + _aging(case, age, count)
            if ends:
                missing = max(case.spare - left, 0) * case.per_unit if stops else 0.0
                if missing and fuel < case.tank:
                    continue                             # there was room for it
                key, lost = "end", (lost + missing, missing)
            else:
                key, lost = (driven + count, left, age + count, sets), (lost, 0.0)
            lost = round(lost[0], 9), round(lost[1], 9)              # equal times are equal, whatever the order they were added in
            if key not in target or lost < target[key]:
                target[key] = lost
    drive(states, 0, case.begin(laps), case.age, case.used, 0.0, last)
    for stop in range(1, stops + 1):
        following: dict = {}
        for (driven, fuel, age, sets), (seconds, _) in states.items():
            for change in (False, True):
                if change and case.sets is not None and sets >= case.sets:
                    continue
                for more in range(case.tank - fuel + 1):
                    standing = max(case.least, more * case.per_unit + case.tyres * change)
                    drive(following, driven, fuel + more, 0 if change else age, sets + change,
                          seconds + case.lane + standing, stop == stops)
        states = following
    return states.get("end")


def tried_one_by_one(case: Case, laps: int, stops: int):
    """The same answer without following anything only once: every stint length times every change times every filling."""
    found = None
    for stints in itertools.product(range(1, laps + 1), repeat=stops + 1):
        if sum(stints) != laps:
            continue
        for changes in itertools.product((False, True), repeat=stops):
            if (case.sets is not None and sum(changes) + case.used > case.sets) or (case.must_change and sum(changes) + case.used < 2):
                continue
            for fillings in itertools.product(range(case.tank + 1), repeat=stops):
                fuel, age, sets, lost, good = case.begin(laps), case.age, case.used, 0.0, True
                for index, count in enumerate(stints):
                    if index:
                        fuel += fillings[index - 1]
                        age, sets = (0, sets + 1) if changes[index - 1] else (age, sets)
                        lost += case.lane + max(case.least, fillings[index - 1] * case.per_unit + case.tyres * changes[index - 1])
                    if fuel > case.tank or not _stint_ok(case, count, fuel, not index) or not _lasts(case, sets, age, count):
                        good = False
                        break
                    lost += _aging(case, age, count)
                    age += count
                    fuel -= count * case.unit
                missing = max(case.spare - fuel, 0) * case.per_unit if stops else 0.0
                if good and not (missing and fuel + stints[-1] * case.unit < case.tank):
                    plan = (round(lost + missing, 9), round(missing, 9))
                    found = plan if found is None else min(found, plan)
    return found


def of_plan(case: Case, stints, changes):
    """(seconds to compare by, missing) with exactly these stints and tyre changes and the best fillings; None: cannot be driven."""
    levels, age, sets = {case.begin(sum(stints)): 0.0}, case.age, case.used
    for index, count in enumerate(stints):
        if index:
            stop, following = changes[index - 1], {}
            for fuel, seconds in levels.items():
                for more in range(case.tank - fuel + 1):
                    lost = seconds + case.lane + max(case.least, more * case.per_unit + case.tyres * stop)
                    following[fuel + more] = min(following.get(fuel + more, math.inf), lost)
            levels, age, sets = following, 0 if stop else age, sets + stop
        if not _lasts(case, sets, age, count):
            return None
        levels = {fuel: seconds + _aging(case, age, count) for fuel, seconds in levels.items() if _stint_ok(case, count, fuel, not index)}
        age += count
        if index < len(stints) - 1:
            levels = {fuel - count * case.unit: seconds for fuel, seconds in levels.items()}
    if (case.sets is not None and sets > case.sets) or (case.must_change and sets < 2):
        return None
    ends = []
    for fuel, seconds in levels.items():
        missing = max(case.spare - (fuel - stints[-1] * case.unit), 0) * case.per_unit if len(stints) > 1 else 0.0
        if not missing or fuel == case.tank:
            ends.append((round(seconds + missing, 9), round(missing, 9)))
    return min(ends, default=None)


def equally_fast(case: Case, laps: int, stops: int):
    """[(stints, changes, missing)] of all plans that nothing is faster than."""
    found = [(plan, stints, changes) for stints in itertools.product(range(1, laps + 1), repeat=stops + 1) if sum(stints) == laps
             for changes in itertools.product((False, True), repeat=stops) if (plan := of_plan(case, stints, changes)) is not None]
    best = min((plan[0] for plan, _, _ in found), default=None)
    return [(stints, changes, plan[1]) for plan, stints, changes in found if plan[0] <= best + 1e-7]


def with_stops(case: Case, stops: int):
    """(seconds to compare by, seconds lost, laps planned) of the best plan with so many stops."""
    if case.laps:
        found = least_time_lost(case, case.laps, stops) if stops < case.laps else None
        return None if found is None else (found[0], found[0] - found[1], case.laps)
    for laps in range(stops + 1, math.ceil(case.seconds / case.lap_time) + stops + 3):
        found = least_time_lost(case, laps, stops)
        if found is not None and case.ends(laps, found[0] - found[1]) >= case.seconds - 1e-6 * case.lap_time:
            return found[0], found[0] - found[1], laps
    return None


def fastest(case: Case, most_stops: int):
    """(seconds to compare by, seconds lost, laps planned, stops) of the best race."""
    lines = case.laps or next(laps for laps in range(1, 10_000) if case.ends(laps, 0.0) >= case.seconds - 1e-6 * case.lap_time)
    most_stops = min(most_stops, lines - 1)              # a stop after the last lap is none
    found = [(*plan, stops) for stops in range(case.min_stops, most_stops + 1) if (plan := with_stops(case, stops)) is not None]
    return min(found, key=lambda plan: (round(plan[0], 6), plan[3])) if found else None
