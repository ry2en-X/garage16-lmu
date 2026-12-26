"""calc.py — the arithmetic of the stint and energy calculator. Pure: no files, no window, no LMU.

A stint ends when the virtual energy OR the fuel is used up, whichever comes first (LMP2 and LMP3 have no virtual energy).
plans() works out a whole race beforehand, advise() what is left of it from any moment on.

"Laps" are counted as finish lines still to cross. A timed race ends at the first line after the clock ran out, and a car
that is not leading may have to drive one lap more: the last filling always holds that lap, too."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

FULL = 100.0                    # % virtual energy
EPS = 1e-6
MORE_STOPS = 2                  # plans shown beyond the fewest stops possible
REALISTIC = 0.06                # lifting earlier saves this much over a stint; more is driving another race
SAVING_MAX = 0.15               # above this it is not even mentioned
SAVING_COST = 0.0015            # part of the lap time that 1 % less costs. Three real races: 0.06, 0.16 and 0.23 % (± 0.1), so on the safe side
ENERGY_PER_S = 2.4              # %/s, only where the fuel in litres is not known
MAX_STOPS = 200


@dataclass(frozen=True)
class Use:
    """One lap."""
    lap_time: float
    energy: Optional[float] = None       # % virtual energy
    fuel: Optional[float] = None         # litres


@dataclass(frozen=True)
class Stop:
    """What a stop costs."""
    lane: float = 25.0                   # lost by driving through the pit lane, without standing
    base: float = 8.0                    # standing: the part that does not depend on the amount …
    rate: float = 2.2                    # … and litres per second (measured: 8 s + 22.5 l in 18.3 s … 71.8 l in 41.7 s)
    tyre: float = 3.0                    # per tyre, on top of the refuelling (LMU does one after the other)
    count: int = 4                       # tyres per change
    least: float = 0.0                   # shortest stop the rules allow

    def standing(self, litres: float, energy: float, change: bool) -> float:
        filling = litres / self.rate if litres > EPS else energy / ENERGY_PER_S if energy > EPS else 0.0
        filling += self.base if filling > 0 else 0.0
        return max(self.least, filling + (self.tyre * self.count if change else 0.0))


@dataclass(frozen=True)
class Race:
    minutes: Optional[float] = None
    laps: Optional[int] = None
    min_stops: int = 0
    max_stint_minutes: Optional[float] = None
    tyre_change: bool = False            # at least one is prescribed
    tyre_sets: Optional[int] = None      # the one at the start included
    refuelling: bool = True
    reserve: float = 0.3                 # laps left in the car at the end of every stint

    @property
    def timed(self) -> bool:
        return self.laps is None


@dataclass(frozen=True)
class Tyres:
    loss: float = 0.0                    # seconds a lap gets slower with every lap on the set
    life: Optional[int] = None           # laps a set lasts


@dataclass(frozen=True)
class Service:
    """One stop of a plan."""
    lap: int                             # at the end of this lap
    first: int                           # the window: earliest and latest lap
    last: int
    energy: Optional[float]              # fill up to, %
    fuel: Optional[float]                # fill up to, litres
    litres: float                        # added
    change: bool
    standing: float
    total: float                         # with the pit lane


@dataclass(frozen=True)
class Plan:
    laps: int
    stints: Tuple[int, ...]
    services: Tuple[Service, ...]
    start_energy: Optional[float]
    start_fuel: Optional[float]
    cost: float                          # seconds in the pits and lost with old tyres
    time: float
    behind: float = 0.0                  # seconds behind the best plan
    best: bool = False

    @property
    def stops(self) -> int:
        return len(self.services)


@dataclass(frozen=True)
class Saving:
    """One stop and with it a whole stint less, if a lap needs no more than this."""
    stops: int
    energy: Optional[float]
    fuel: Optional[float]
    share: float                         # so much less than now, 0..1
    gain: float = 0.0                    # seconds the stop costs that is not made
    price: float = 0.0                   # seconds the saving costs, all laps together (an estimate: SAVING_COST)
    laps: int = 0                        # laps that have to be driven that way: the stints that get longer, not the whole race

    bare: Optional[float] = None         # it works without saving, too: with only this much of a lap left in the car

    @property
    def realistic(self) -> bool:
        return self.share <= REALISTIC

    @property
    def net(self) -> float:
        """Seconds won in the end."""
        return self.gain - self.price

    @property
    def pays(self) -> bool:
        return self.realistic and self.net > 0


@dataclass(frozen=True)
class Result:
    plans: Tuple[Plan, ...] = ()
    saving: Optional[Saving] = None
    stint: int = 0                       # longest stint in laps
    limit: str = ""                      # what ends it: energy, fuel, time, tyres
    problem: str = ""                    # lap_time, use, length, short, no_fuel, tyres: why there is no plan


def ratio(use: Use) -> Optional[float]:
    """Litres per 1 % of virtual energy: the "fuel ratio" of LMU's pit menu, rounded up to its two digits."""
    if not use.energy or not use.fuel:
        return None
    return math.ceil(use.fuel / use.energy * 100 - 1e-4) / 100


def tank_laps(use: Use, tank: Optional[float]) -> Tuple[float, str]:
    """(laps with everything full, what runs out first)."""
    ends = []
    if use.energy:
        ends.append((FULL / use.energy, "energy"))
    if use.fuel and tank:
        ends.append((tank / use.fuel, "fuel"))
    return min(ends) if ends else (math.inf, "")


def longest_stint(race: Race, use: Use, tank: Optional[float], tyres: Tyres = Tyres()) -> Tuple[float, str]:
    laps, limit = tank_laps(use, tank)
    ends = [(math.floor(laps - race.reserve + EPS) if math.isfinite(laps) else math.inf, limit)]
    if race.max_stint_minutes:
        ends.append((math.floor(race.max_stint_minutes * 60 / use.lap_time + EPS), "time"))
    if tyres.life:
        ends.append((tyres.life, "tyres"))
    return min(ends, key=lambda end: end[0])


def _laps(race: Race, lap_time: float, lost: float) -> int:
    if race.laps is not None:
        return race.laps
    return max(math.ceil((race.minutes * 60 - lost) / lap_time - EPS), 1)


def _split(laps: int, stints: int) -> List[int]:
    """As even as possible, the longer ones first."""
    base, more = divmod(laps, stints)
    return [base + (index < more) for index in range(stints)]


def _aged(first: int, laps: int, loss: float) -> float:
    """Seconds lost in a stint that begins on tyres `first` laps old."""
    return loss * (first * laps + laps * (laps - 1) / 2)


def _changes(stints: List[int], race: Race, tyres: Tyres, costs) -> Optional[Tuple[float, List[bool]]]:
    """At which stops new tyres pay off. `costs`: per stop the seconds (without, with a change).
    Best way to each stop by the stop of the last change: enough, because a set's age says all about what follows."""
    sets = race.tyre_sets or len(stints)
    # (stint the set began, sets used) -> (seconds, changes)
    ways = {(0, 1): (_aged(0, stints[0], tyres.loss), [])}
    if tyres.life and stints[0] > tyres.life:
        return None
    for index in range(1, len(stints)):
        following = {}
        for (began, used), (seconds, done) in ways.items():
            for change in (False, True):
                if change and used >= sets:
                    continue
                key = (index, used + 1) if change else (began, used)
                age = 0 if change else sum(stints[began:index])
                if tyres.life and age + stints[index] > tyres.life:
                    continue
                total = seconds + costs[index - 1][change] + _aged(age, stints[index], tyres.loss)
                if key not in following or total < following[key][0] - EPS:
                    following[key] = (total, done + [change])
        ways = following
    allowed = [way for way in ways.values() if not race.tyre_change or any(way[1])]
    return min(allowed, key=lambda way: way[0]) if allowed else None


def _plan(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, stops: int, longest: float) -> Optional[Plan]:
    if race.tyre_change and not stops:
        return None
    laps, seen = _laps(race, use.lap_time, stops * (stop.lane + stop.base)), set()
    while True:
        stints = _split(laps, stops + 1)
        if min(stints) < 1 or stints[0] > longest:
            return None
        amounts, start = _fillings(race, use, tank, stints)
        if amounts is None:
            return None
        costs = [tuple(stop.lane + stop.standing(litres, energy, change) for change in (False, True)) for _, _, litres, energy in amounts]
        way = _changes(stints, race, tyres, costs)
        if way is None:
            return None
        cost, changes = way
        in_pits = sum(costs[index][change] for index, change in enumerate(changes))
        again = _laps(race, use.lap_time, in_pits)
        if again <= laps and (again == laps or again in seen):       # it swings between two lengths: the longer one, nobody may stop short
            break
        seen.add(laps)
        laps = again
    services, driven = [], 0
    for index, ((energy, fuel, litres, _), change) in enumerate(zip(amounts, changes)):
        driven += stints[index]
        rest = stops - index
        services.append(Service(
            driven, max(int(laps - rest * longest), index + 1) if math.isfinite(longest) else index + 1,
            int(min((index + 1) * longest, laps - rest)), energy, fuel, litres, change, costs[index][change] - stop.lane, costs[index][change]))
    return Plan(laps, tuple(stints), tuple(services), start[0], start[1], cost, laps * use.lap_time + in_pits)


def _fillings(race: Race, use: Use, tank: Optional[float], stints: List[int]):
    """([(energy up to, fuel up to, litres added, energy added) per stop], (energy, fuel) at the start)."""
    more = race.reserve + (1 if race.timed else 0)
    laps = sum(stints)

    def levels(per_lap: Optional[float], full: Optional[float]):
        if not per_lap:
            return None, [None] * (len(stints) - 1), [0.0] * (len(stints) - 1)
        full = math.inf if full is None else full
        level = start = min((laps + more) * per_lap, full)
        targets, added = [], []
        for index, stint in enumerate(stints[1:], 1):
            left = level - stints[index - 1] * per_lap
            wanted = min((stint + (more if index == len(stints) - 1 else race.reserve)) * per_lap, full)
            level = max(left, wanted) if race.refuelling else left
            targets.append(level)
            added.append(level - left)
        return start, targets, added

    if not race.refuelling and tank_laps(use, tank)[0] + EPS < laps + race.reserve:
        return None, (None, None)
    start_energy, energies, energy_added = levels(use.energy, FULL)
    start_fuel, fuels, fuel_added = levels(use.fuel, tank)
    return list(zip(energies, fuels, fuel_added, energy_added)), (start_energy, start_fuel)


def plans(race: Race, use: Use, stop: Stop = Stop(), tank: Optional[float] = None, tyres: Tyres = Tyres(),
          price: Optional[float] = None) -> Result:
    """`price`: seconds per lap that 1 % less costs; None = SAVING_COST."""
    if not use.lap_time or use.lap_time <= 0:
        return Result(problem="lap_time")
    if not race.laps and not race.minutes:
        return Result(problem="length")
    if not use.energy and not (use.fuel and tank):
        return Result(problem="use")
    longest, limit = longest_stint(race, use, tank, tyres)
    if longest < 1:
        return Result(problem="short", limit=limit)
    if not race.refuelling:                      # one filling for the whole race: only time and tyres end a stint
        longest, limit = longest_stint(race, Use(use.lap_time), None, tyres)
    found: List[Plan] = []
    for stops in range(max(race.min_stops, 0), MAX_STOPS + 1):
        plan = _plan(race, use, stop, tank, tyres, stops, longest)
        if plan is not None:
            found.append(plan)
        elif found and stops > found[0].stops + MORE_STOPS:
            break
        if found and stops >= found[0].stops + MORE_STOPS:
            break
    if not found:
        return Result(stint=int(longest) if math.isfinite(longest) else 0, limit=limit, problem="tyres" if race.tyre_sets or tyres.life else "no_fuel")
    least = min(found, key=lambda plan: (plan.cost, plan.stops))
    shown = tuple(Plan(**{**plan.__dict__, "behind": plan.cost - least.cost, "best": plan is least}) for plan in found)
    best = next(plan for plan in shown if plan.best)
    return Result(shown, _saving(race, use, stop, tank, tyres, best, price), int(longest) if math.isfinite(longest) else 0, limit)


def _saving(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, best: Plan,
            price: Optional[float]) -> Optional[Saving]:
    """The best plan with one stop less than the energy allows today."""
    stops = best.stops - 1
    if stops < race.min_stops or stops < 0 or not race.refuelling or (race.tyre_change and not stops):
        return None
    laps = _laps(race, use.lap_time, best.cost - best.services[-1].total)
    stint = math.ceil(laps / (stops + 1))
    others, _ = longest_stint(race, Use(use.lap_time), None, tyres)
    if stint > others:
        return None
    energy = FULL / (stint + race.reserve) if use.energy else None
    fuel = tank / (stint + race.reserve) if use.fuel and tank else None
    share = max(1 - energy / use.energy if energy else 0.0, 1 - fuel / use.fuel if fuel else 0.0)
    if not 0 < share <= SAVING_MAX:
        return None
    less = Use(use.lap_time, min(energy, use.energy) if energy else None, min(fuel, use.fuel) if fuel else use.fuel)
    plan = _plan(race, less, stop, tank, tyres, stops, stint)
    if plan is None:
        return None
    # only the stints that get longer than a filling lasts today have to be driven that way, the others as always
    normal, _ = longest_stint(race, use, tank)
    longer = [count for count in plan.stints if count > normal]
    lasts = tank_laps(use, tank)[0]
    price = sum(_price(use, max(1 - lasts / (count + race.reserve), 0.0), count, price) for count in longer)
    return Saving(stops, less.energy, less.fuel, share, best.cost - plan.cost, price, sum(longer), lasts - max(longer) if longer and lasts + EPS >= max(longer) else None)


def _price(use: Use, share: float, laps: float, price: Optional[float]) -> float:
    return share * 100 * laps * (use.lap_time * SAVING_COST if price is None else price)


# ---------------------------------------------------------------------- from this moment on

@dataclass(frozen=True)
class Now:
    done: float                          # part of the running lap, 0..1
    energy: Optional[float] = None       # % left
    fuel: Optional[float] = None         # litres left
    left_s: Optional[float] = None       # on the session's clock
    lines: Optional[int] = None          # finish lines still to cross, in a race over laps
    stops: int = 0                       # made so far
    stint_s: float = 0.0                 # driven since the last stop


@dataclass(frozen=True)
class Advice:
    lines: int                           # finish lines still to cross, the one of this lap included
    range: float                         # laps the car still goes
    limit: str
    stops: int                           # still needed
    first: int = 0                       # the next stop: at the end of the n-th lap from here (1 = this lap)
    last: int = 0
    at: int = 0                          # the lap the filling below is for
    energy: Optional[float] = None       # fill up to
    fuel: Optional[float] = None
    litres: float = 0.0                  # added then
    spare: float = 0.0                   # without a stop: laps left over at the finish
    saving: Optional[Saving] = None      # a stop less …
    may_use: Optional[float] = None      # … and without a stop: the most a lap may use (energy, or litres without it)
    empty: bool = False                  # this lap cannot be finished


def _range(use: Use, energy: Optional[float], fuel: Optional[float]) -> Tuple[float, str]:
    ends = []
    if use.energy and energy is not None:
        ends.append((energy / use.energy, "energy"))
    if use.fuel and fuel is not None:
        ends.append((fuel / use.fuel, "fuel"))
    return min(ends) if ends else (math.inf, "")


def advise(race: Race, use: Use, now: Now, stop: Stop = Stop(), tank: Optional[float] = None, tyres: Tyres = Tyres(),
           price: Optional[float] = None) -> Optional[Advice]:
    """What is left of the race. None when that cannot be said (no lap time, no consumption, no length)."""
    if not use.lap_time or use.lap_time <= 0 or (now.left_s is None and now.lines is None):
        return None
    reach_laps, limit = _range(use, now.energy, now.fuel)
    longest, _ = longest_stint(race, use, tank, tyres)
    if not math.isfinite(reach_laps) or longest < 1:
        return None
    to_line = 1 - min(max(now.done, 0.0), 1.0)
    # how many lines the car reaches: this lap's one without a reserve (the pits come before it), further ones with
    reach = 0 if reach_laps + EPS < to_line else 1 + max(math.floor(reach_laps - to_line - race.reserve + EPS), 0)
    if race.max_stint_minutes:
        rest = race.max_stint_minutes * 60 - now.stint_s - to_line * use.lap_time
        reach = min(reach, 1 + max(math.floor(rest / use.lap_time + EPS), 0))
    prescribed = max(race.min_stops - now.stops, 0)

    def lines_for(stops: int) -> int:
        ends = []
        if now.left_s is not None:
            rest = now.left_s - to_line * use.lap_time - stops * (stop.lane + stop.standing(0.0, FULL / 2 if use.energy else 0.0, False))
            ends.append(1 if now.left_s <= to_line * use.lap_time else 1 + max(math.ceil(rest / use.lap_time - EPS), 0))
        if now.lines is not None:
            ends.append(max(now.lines, 1))
        return min(ends)

    lines = lines_for(prescribed)
    stops = prescribed
    for _ in range(4):
        stops = max(prescribed, math.ceil(max(lines - reach, 0) / longest))
        again = lines_for(stops)
        if again == lines:
            break
        lines = again
    stops = max(prescribed, math.ceil(max(lines - reach, 0) / longest))
    timed = now.left_s is not None and now.lines is None
    distance = to_line + lines - 1
    if stops == 0 or lines < 2:
        per_lap = distance + race.reserve
        most = now.energy / per_lap if limit == "energy" else now.fuel / per_lap
        return Advice(lines, reach_laps, limit, 0, spare=reach_laps - distance, may_use=most, empty=reach == 0)

    last = max(min(reach, lines - 1), 1)
    first = min(max(int(lines - stops * longest), 1), last)
    even = lines - stops * (lines // (stops + 1))
    at = 1 if first == 1 else min(max(even, first), last)
    stint = math.ceil((lines - at) / stops)
    more = race.reserve + (1 if timed and stops == 1 else 0)
    way = to_line + at - 1

    def fill(per_lap: Optional[float], level: Optional[float], full: Optional[float]):
        if not per_lap or level is None:
            return None, 0.0
        left = max(level - way * per_lap, 0.0)
        wanted = max(min((stint + more) * per_lap, full if full else math.inf), left)
        return wanted, wanted - left

    energy, _ = fill(use.energy, now.energy, FULL)
    fuel, litres = fill(use.fuel, now.fuel, tank)
    saving = None
    if stops > prescribed and race.refuelling:
        needed = lines - (stops - 1) * longest            # lines this filling has to reach for that
        per_lap = to_line + needed - 1 + race.reserve
        less_energy = min(now.energy / per_lap, use.energy) if use.energy and now.energy is not None else None
        less_fuel = min(now.fuel / per_lap, use.fuel) if use.fuel and now.fuel is not None else None
        share = max(1 - less_energy / use.energy if less_energy else 0.0, 1 - less_fuel / use.fuel if less_fuel else 0.0)
        if 0 < share <= SAVING_MAX:
            way_there = to_line + needed - 1
            saving = Saving(stops - 1, less_energy, less_fuel, share, stop.lane + stop.base, _price(use, share, way_there, price), math.ceil(way_there))
    return Advice(lines, reach_laps, limit, stops, first, last, at, energy, fuel, litres, saving=saving, empty=reach == 0)
