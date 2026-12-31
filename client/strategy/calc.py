"""calc.py — the arithmetic of the stint and energy calculator. Pure: no files, no window, no LMU. The search itself: solver.py.

A stint ends when the virtual energy OR the fuel is used up, whichever comes first (LMP2 and LMP3 have no virtual energy), when
the tyres are worn or the driving time is over. plans() works out a whole race beforehand, advise() what is left of it from any
moment on; both ask the same solver (_solve), so that the window and the overlay never disagree.

What is minimised is the time not spent driving: per stop the pit lane, the refuelling, the tyres and what a prescribed minimum
adds, and what old tyres cost per lap. In a race over time the plan that loses least also gets furthest, and is there first. Where
several plans are equally fast, full stints come first and the short one last. (V1.2.1.1: solver.py proves that no plan is
faster; until V1.2.1 only the plans that looked sensible were compared.)

"Laps" are counted as finish lines still to cross. A timed race ends at the first line after the clock ran out, and a car
that is not leading may have to drive one lap more: the last filling always holds that lap, too."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Callable, Iterator, List, NamedTuple, Optional, Tuple

from client.strategy.solver import Solver, Unsolved, Work

FULL = 100.0                    # % virtual energy
EPS = 1e-6
MORE_STOPS = 2                  # plans shown beyond the fewest stops possible
REALISTIC = 0.06                # lifting earlier saves this much over a stint; more is driving another race
SAVING_MAX = 0.15               # above this it is not even mentioned
SAVING_COST = 0.0015            # part of the lap time that 1 % less costs. Three real races: 0.06, 0.16 and 0.23 % (± 0.1), so on the safe side
# How fast LMU fills virtual energy, %/s. Eight real stops of three hypercars on three tracks, 41 to 99 % added, level before and
# after against the time standing (the tyres taken off): 2.36 to 2.45, no fixed part. docs/LMU_VERIFICATION_PROTOCOL.md (x)
ENERGY_PER_S = 2.4
FIRST_WORK = 50_000             # as solver.WORK, for the plan with the fewest stops: it may not take what the best one needs
LIVE_WORK = 20_000              # as solver.WORK, for advise(): it is asked again and again while driving
MAX_STOPS = 400                 # plans with more are not looked at; Result.gap says when that could matter


@dataclass(frozen=True)
class Use:
    """One lap."""
    lap_time: float
    energy: Optional[float] = None       # % virtual energy
    fuel: Optional[float] = None         # litres


class Standing(NamedTuple):
    """What the car stands for in one stop, in seconds. LMU refuels and changes tyres one after the other (measured: 41 s energy,
    12 s four tyres, 53 s both), so the parts add up."""
    refuelling: float
    tyres: float
    waiting: float                       # until the shortest time the rules allow is over
    known: bool = True                   # False: it is refuelled, and nobody knows for how long. `refuelling` is then without it

    @property
    def total(self) -> float:
        return self.refuelling + self.tyres + self.waiting


@dataclass(frozen=True)
class Stop:
    """What a stop costs."""
    lane: float = 25.0                   # lost by driving through the pit lane, without standing
    tyre: float = 3.0                    # per tyre, on top of the refuelling
    count: int = 4                       # tyres per change
    least: float = 0.0                   # the rules' minimum for standing, 0 = none
    energy_rate: float = ENERGY_PER_S    # % virtual energy per second: it sets the time in every car that has it
    fuel_rate: Optional[float] = None    # litres per second in a car without; never measured, so there is no standard value

    def parts(self, litres: float, energy: float, change: bool) -> Standing:
        filling = energy / self.energy_rate if energy > EPS else litres / self.fuel_rate if litres > EPS and self.fuel_rate else 0.0
        tyres = self.tyre * self.count if change else 0.0
        known = energy > EPS or litres <= EPS or bool(self.fuel_rate)
        return Standing(filling, tyres, max(self.least - filling - tyres, 0.0), known)

    def standing(self, litres: float, energy: float, change: bool) -> float:
        return self.parts(litres, energy, change).total

    def rate_missing(self, use: Use) -> bool:
        """Nobody knows how long this car refuels: the times of the stops are without it."""
        return not use.energy and not self.fuel_rate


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
    parts: Standing                      # refuelling, tyres, waiting
    total: float                         # with the pit lane

    @property
    def standing(self) -> float:
        return self.parts.total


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
    rank: float = 0.0                    # cost and what is missing in the tank at the end (_Way.rank): what plans are compared by
    gap: float = 0.0                     # with as many stops another plan could be faster by so many seconds at most; 0 = none is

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
    problem: str = ""                    # lap_time, use, length, short, no_fuel, tyres, unsolved: why there is no plan
    gap: float = 0.0                     # seconds another plan could be faster than the best one at most; 0 = proven, there is none
    rate_missing: bool = False           # nobody knows how long this car refuels: the times are without it, another plan may be faster

    @property
    def sure(self) -> bool:
        """No plan is faster, by these figures."""
        return not self.gap and not self.rate_missing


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


# ---------------------------------------------------------------------- the solver

@dataclass(frozen=True)
class Start:
    """Where the car is. The standard values: on the grid, everything full."""
    to_line: float = 1.0                 # part of the running lap that is still to drive
    reach: Optional[int] = None          # lines the first stint may last at most; None = as long as every other
    energy: Optional[float] = None       # level now; None = filled as far as needed
    fuel: Optional[float] = None
    left_s: Optional[float] = None       # on the clock; None = the whole race
    age: int = 0                         # laps the tyres on the car have driven
    set_left: Optional[int] = None       # laps they still last; None = as Tyres.life says
    sets_used: int = 1


GRID = Start()


class _Way(NamedTuple):
    """How to drive a number of laps with a number of stops."""
    cost: float                          # seconds in the pits and lost with old tyres
    rank: float                          # the same with what is missing in the tank at the end: what plans are compared by
    stints: Tuple[int, ...]
    changes: Tuple[bool, ...]
    fillings: tuple
    start: Tuple[Optional[float], Optional[float]]
    gap: float                           # solver.Found.gap


def _lines(race: Race, use: Use, start: Start, lost: float) -> int:
    """Finish lines that are crossed when `lost` seconds are not spent driving."""
    ends = []
    if race.laps is not None:
        ends.append(max(race.laps, 1))
    if race.minutes is not None or start.left_s is not None:
        left = race.minutes * 60 if start.left_s is None else start.left_s
        first = start.to_line * use.lap_time
        ends.append(1 if left <= first else 1 + max(math.ceil((left - first - lost) / use.lap_time - EPS), 0))
    return min(ends)


def _solver(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, laps: int, stops: int, longest: float, start: Start,
            work: Optional[Work] = None) -> Solver:
    cap, full = int(min(longest, laps)), tank_laps(use, tank)[0] if race.refuelling else math.inf
    more = _in_hand(race, start)
    now = min([level / per_lap for level, per_lap in ((start.energy, use.energy), (start.fuel, use.fuel)) if level is not None and per_lap], default=None)
    begin = min(laps - 1 + start.to_line + more, full) if now is None else now
    return Solver(laps, stops, cap, min(cap if start.reach is None else start.reach, laps), full, begin + 1 - start.to_line,
                  _refuelling_of_a_lap(race, use, stop) if math.isfinite(full) else 0.0, race.reserve, more, stop.lane, stop.tyre * stop.count, stop.least,
                  tyres.loss, tyres.life, start.set_left, start.age, None if race.tyre_sets is None else race.tyre_sets - start.sets_used,
                  race.tyre_change and start.sets_used < 2, work)


def _way(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, laps: int, stops: int, longest: float, start: Start,
         first: Optional[int] = None, work: Optional[Work] = None) -> Optional[_Way]:
    """The fastest way over `laps` lines with `stops` stops. `first`: the first stop has to be there."""
    solver = _solver(race, use, stop, tank, tyres, laps, stops, longest, start, work)
    if not race.refuelling and _range(use, FULL if start.energy is None else start.energy, tank if start.fuel is None else start.fuel)[0] + EPS < \
            laps - 1 + start.to_line + race.reserve:
        return None
    found = solver.best(first)
    if found is None:
        return None
    fillings, begin = _fillings(race, use, tank, found.stints, [after for _, after in solver.levels(found.stints, found.changes)], start)
    return _Way(found.rank - solver.missing(found.stints[-1]), found.rank, found.stints, found.changes, tuple(fillings), begin, found.gap)


def _first(low: int, high: int, true: Callable[[int], bool]) -> int:
    """The first number from `low` on for which it is true; `high` if there is none below. (False, …, False, True, …, True)"""
    while low < high:
        middle = (low + high) // 2
        if true(middle):
            high = middle
        else:
            low = middle + 1
    return low


def _solve(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, stops: int, longest: float, start: Start = GRID,
           work: Optional[Work] = None) -> Optional[Tuple[int, _Way]]:
    """(lines, way) with this many stops. A timed race is as long as its stops leave room for: more laps never cost less time, more time
    in the pits leaves fewer laps. So there is one smallest number of laps that is enough for the clock. (More laps can only look
    cheaper by what is missing in the tank at the end, Solver.missing: at most the refuelling for the laps in hand, and a lap takes
    longer to drive than to fill in.)"""
    most = _lines(race, use, start, stops * (stop.lane + stop.least))              # no stop is shorter than this
    if race.minutes is None and start.left_s is None:
        found = _way(race, use, stop, tank, tyres, most, stops, longest, start, work=work) if most > stops else None
        return None if found is None else (most, found)
    clock = (race.minutes * 60 if start.left_s is None else start.left_s) - start.to_line * use.lap_time

    def solver(laps: int) -> Solver:
        return _solver(race, use, stop, tank, tyres, laps, stops, longest, start, work)

    def needed(laps: int) -> float:
        """Seconds lost from which on the clock has run out by then."""
        return clock - (laps - 1 + EPS) * use.lap_time

    def surely(laps: int) -> bool:
        """The clock has run out by then, whatever the plan, or there is none. No: only a search can tell."""
        looked = solver(laps)
        return looked.least() >= needed(laps) + looked.missing(int(min(longest, laps)))

    def enough(laps: int) -> bool:
        looked = solver(laps)
        found = looked.best(running=needed(laps), enough=needed(laps) + looked.missing(int(min(longest, laps))))
        return found is None or _lines(race, use, start, found.rank - looked.missing(found.stints[-1])) <= laps
    high = max(most, stops + 1) + 1
    low = _first(stops + 1, high, lambda laps: solver(laps).most() >= needed(laps))        # with fewer the clock is still running for certain
    reach = (longest if start.reach is None else start.reach) + stops * longest
    if tyres.life is not None and race.tyre_sets is not None:
        reach = min(reach, (tyres.life if start.set_left is None else start.set_left) + (race.tyre_sets - start.sets_used) * tyres.life)
    if low > reach:
        return None
    laps, unsure = _first(low, high, surely), False
    try:
        if laps > low and enough(laps - 1):                                        # else the lower bound was right, as nearly always
            laps = _first(low, laps - 1, enough)
    except Unsolved:
        unsure = True
    if laps > max(most, stops + 1):
        return None
    answer = _way(race, use, stop, tank, tyres, laps, stops, longest, start, work=work)
    if answer is None or _lines(race, use, start, answer.cost) > laps:
        return None
    if unsure:                                           # with fewer laps a plan that lasts has to lose so much at least
        answer = answer._replace(gap=max(answer.gap, answer.rank - needed(laps - 1)))
    return laps, answer


def _plan(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, stops: int, longest: float, work: Optional[Work] = None) -> Optional[Plan]:
    solved = _solve(race, use, stop, tank, tyres, stops, longest, work=work)
    if solved is None:
        return None
    laps, way = solved
    ends = [sum(way.stints[:index + 1]) for index in range(stops)]
    services, in_pits, began = [], 0.0, 0
    for index, ((energy, fuel, litres, added), change) in enumerate(zip(way.fillings, way.changes)):
        rest = stops - index
        parts = stop.parts(litres, added, change)
        earliest = max(int(laps - rest * longest), index + 1) if math.isfinite(longest) else index + 1
        latest = int(min((index + 1) * longest, laps - rest))
        if tyres.life:                               # neither the set on the car nor the next one may get too old
            following = next((ends[later] for later in range(index + 1, stops) if way.changes[later]), laps)
            latest = min(latest, began + tyres.life)
            earliest = max(earliest, following - tyres.life) if change else earliest
        if change:
            began = ends[index]
        in_pits += stop.lane + parts.total
        services.append(Service(ends[index], min(earliest, ends[index]), max(latest, ends[index]), energy, fuel, litres, change, parts, stop.lane + parts.total))
    return Plan(laps, way.stints, tuple(services), way.start[0], way.start[1], way.cost, laps * use.lap_time + way.cost, rank=way.rank, gap=way.gap)


def _in_hand(race: Race, start: Start) -> float:
    """Laps the last filling holds beyond the finish."""
    return race.reserve + (1 if race.laps is None and (race.minutes is not None or start.left_s is not None) else 0)


def _fillings(race: Race, use: Use, tank: Optional[float], stints: Tuple[int, ...], levels: List[float], start: Start = GRID):
    """([(energy up to, fuel up to, litres added, energy that sets the time) per stop], (energy, fuel) at the start). `levels`: laps in the
    car after each stop. LMU fills fuel along with the virtual energy; should the tank ever be the smaller one, its litres count as
    the energy of as many laps."""
    laps = sum(stints) - 1 + start.to_line + _in_hand(race, start)

    def filled(per_lap: Optional[float], full: Optional[float], now: Optional[float]):
        if not per_lap:
            return None, [None] * len(levels), [0.0] * len(levels)
        full = math.inf if full is None else full
        level = begin = min(laps * per_lap, full) if now is None else now
        targets, added = [], []
        for index, after in enumerate(levels):
            left = max(level - (stints[index] - (1 - start.to_line if index == 0 else 0)) * per_lap, 0.0)
            level = max(left, min(after * per_lap, full)) if race.refuelling else left
            targets.append(level)
            added.append(level - left)
        return begin, targets, added

    start_energy, energies, energy_added = filled(use.energy, FULL, start.energy)
    start_fuel, fuels, fuel_added = filled(use.fuel, tank, start.fuel)
    if use.energy and use.fuel:
        energy_added = [max(energy, litres * use.energy / use.fuel) for energy, litres in zip(energy_added, fuel_added)]
    return list(zip(energies, fuels, fuel_added, energy_added)), (start_energy, start_fuel)


def plans(race: Race, use: Use, stop: Stop = Stop(), tank: Optional[float] = None, tyres: Tyres = Tyres(),
          price: Optional[float] = None) -> Result:
    """`price`: seconds per lap that 1 % less costs; None = SAVING_COST."""
    return _plans(race, use, stop, tank, tyres, price)


@lru_cache(maxsize=32)                               # the window asks once a second, mostly the same
def _plans(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, price: Optional[float]) -> Result:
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
    found, gap = _search(race, use, stop, tank, tyres, longest)
    stint = int(longest) if math.isfinite(longest) else 0
    if not found:
        worn = race.tyre_sets is not None and _search(replace(race, tyre_sets=None), use, stop, tank, Tyres(), longest)[0]
        return Result(stint=stint, limit=limit, problem="unsolved" if gap else "tyres" if worn else "no_fuel")
    least = min(found, key=_place)
    shown = tuple(replace(plan, behind=max(plan.rank - least.rank, 0.0), best=plan is least) for plan in found
                  if plan.stops <= found[0].stops + MORE_STOPS or abs(plan.stops - least.stops) <= 1)
    best = next(plan for plan in shown if plan.best)
    saving = _saving(race, use, stop, tank, tyres, best, price) if best.stops == found[0].stops else None      # more stops than needed: by choice
    return Result(shown, saving, stint, limit, gap=gap, rate_missing=race.refuelling and stop.rate_missing(use))


def _refuelling_of_a_lap(race: Race, use: Use, stop: Stop) -> float:
    return replace(stop, least=0.0).standing(use.fuel or 0.0, use.energy or 0.0, False) if race.refuelling else 0.0


def _place(plan: Plan) -> tuple:
    """What plans are sorted by, the best one first. In a race over time less time lost also means as many laps or more when it is up."""
    return round(plan.rank, 6), plan.stops


def _promising(solver: Callable[[int, int], Solver], low: int, high: int, best: Callable[[], Tuple[float, int]]) -> Iterator[Tuple[float, int]]:
    """(seconds lost at least, stops), the most promising number of stops first, as long as it could be better than the best plan so
    far. `best()`: what that one loses and the laps it gets to; a better one gets as far at least, so `solver(laps, stops)` says what
    it has to lose. More than MAX_STOPS come as one."""
    open_, (rank, laps) = [], best()
    quick = solver(laps, low) if low < high else None
    for stops in range(low, high):
        if quick.roughly(stops, or_more=True) >= rank - EPS:
            break
        open_.append((quick.roughly(stops, or_more=stops > MAX_STOPS), 0, stops))
        if stops > MAX_STOPS:
            break
    heapq.heapify(open_)
    while open_ and open_[0][0] < best()[0] - EPS:
        least, looked, stops = heapq.heappop(open_)
        laps = best()[1]
        if stops > MAX_STOPS or looked >= laps:
            yield least, stops
        else:                                        # look closer before it is worked out
            heapq.heappush(open_, (max(least, solver(laps, stops).least()), laps, stops))


def _search(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, longest: float) -> Tuple[List[Plan], float]:
    """(the plans to choose from, seconds that another plan could be faster than the best of them at most). First the fewest stops that are
    enough, then the numbers of stops that could be faster, the most promising one first, until a lower bound says of all others that
    they are not. Last what is only shown: up to MORE_STOPS more than needed, and one more and one less than the best plan."""
    found: dict = {}
    if race.tyre_sets and tyres.life and race.laps and race.minutes is None and race.tyre_sets * tyres.life < race.laps:
        return [], 0.0
    work, open_ = Work(FIRST_WORK), {}               # open_: what plans with so many stops lose at least, where that is not settled

    def look(stops: int) -> None:
        if stops in found or stops >= most:
            return
        try:
            plan = _plan(race, use, stop, tank, tyres, stops, longest, work)
        except Unsolved as least:
            open_[stops] = least.proven
            return
        if plan is None:
            open_.pop(stops, None)                   # cannot be driven, whatever the bound says
        else:
            found[stops] = plan
            open_[stops] = plan.rank - plan.gap
    begin, most = max(race.min_stops, 0), _lines(race, use, GRID, 0.0)
    if race.laps and race.minutes is None and math.isfinite(longest):
        begin = max(begin, math.ceil(race.laps / longest) - 1)
    for fewest in range(begin, min(most, MAX_STOPS + 1)):
        look(fewest)
        if found or work.left < 0:
            break
    if not found:
        return [], math.inf if work.left < 0 or (race.refuelling and most > MAX_STOPS + 1) else 0.0
    best, work = found[fewest], Work()
    for least, stops in _promising(lambda laps, stops: _solver(race, use, stop, tank, tyres, laps, stops, longest, GRID), fewest + 1, most,
                                   lambda: (best.rank, _lines(race, use, GRID, best.rank))):
        open_[stops] = least
        if stops > MAX_STOPS or work.left < 0:
            break
        look(stops)
        best = min(best, found.get(stops, best), key=_place)
    for stops in {*range(fewest + 1, fewest + MORE_STOPS + 1), best.stops - 1, best.stops + 1}:
        if stops > fewest:
            look(stops)
    gap = best.rank - min(open_.values())
    return [found[stops] for stops in sorted(found)], gap if gap > EPS else 0.0


def _saving(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, best: Plan,
            price: Optional[float]) -> Optional[Saving]:
    """The best plan with one stop less than the energy allows today."""
    stops = best.stops - 1
    if stops < race.min_stops or stops < 0 or not race.refuelling or (race.tyre_change and not stops):
        return None
    lasts = tank_laps(use, tank)[0]
    normal, _ = longest_stint(race, use, tank)
    others, _ = longest_stint(race, Use(use.lap_time), None, tyres)
    if not math.isfinite(normal):
        return None
    stint, work = max(int(normal), 0), Work(LIVE_WORK)
    while stint < others:                            # the shortest stints that make it possible need the least saving
        stint += 1
        energy = FULL / (stint + race.reserve) if use.energy else None
        fuel = tank / (stint + race.reserve) if use.fuel and tank else None
        share = max(1 - energy / use.energy if energy else 0.0, 1 - fuel / use.fuel if fuel else 0.0)
        if share > SAVING_MAX:
            return None
        less = Use(use.lap_time, min(energy, use.energy) if energy else None, min(fuel, use.fuel) if fuel else use.fuel)
        try:
            plan = _plan(race, less, stop, tank, tyres, stops, min(stint, others), work) if share > 0 else None
        except Unsolved:
            return None
        if plan is not None:
            break
    else:
        return None
    # only as many laps as have to be in a stint longer than a filling lasts today are driven that way, the others as always
    long_ = max(math.ceil((plan.laps - len(plan.stints) * normal) / (stint - normal)), 1)
    laps = min(long_, len(plan.stints)) * stint
    cost = min(long_, len(plan.stints)) * _price(use, max(1 - lasts / (stint + race.reserve), 0.0), stint, price)
    return Saving(stops, less.energy, less.fuel, share, best.rank - plan.rank, cost, laps, lasts - stint if lasts + EPS >= stint else None)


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
    tyre_age: int = 0                    # laps the tyres on the car have driven
    tyre_left: Optional[float] = None    # laps they still last, from their wear now; None = tyre life minus their age
    changes: int = 0                     # tyre changes made so far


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
    change: bool = False                 # new tyres at that stop
    parts: Optional[Standing] = None     # what that stop is made of
    lane: float = 0.0
    stints: Tuple[int, ...] = ()         # from here to the finish, the first one ends at `at`
    tyres_end: bool = False              # the tyres, not the energy, decide when the next stop is due


def _range(use: Use, energy: Optional[float], fuel: Optional[float]) -> Tuple[float, str]:
    ends = []
    if use.energy and energy is not None:
        ends.append((energy / use.energy, "energy"))
    if use.fuel and fuel is not None:
        ends.append((fuel / use.fuel, "fuel"))
    return min(ends) if ends else (math.inf, "")


def _tyres_left(tyres: Tyres, now: Now, to_line: float) -> Optional[int]:
    """Lines the tyres on the car still reach."""
    if now.tyre_left is not None:
        return max(math.floor(now.tyre_left - to_line + EPS) + 1, 0)
    return None if tyres.life is None else max(tyres.life - now.tyre_age, 0)


def _next(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, prescribed: int, longest: float, start: Start) -> Optional[Tuple[int, int, _Way]]:
    """(stops, lines, way) of the fastest way to the finish: as _search, from the middle of a race."""
    best, work, most = None, Work(LIVE_WORK), min(_lines(race, use, start, 0.0), MAX_STOPS + 1)

    def look(stops: int) -> None:
        nonlocal best
        try:
            solved = _solve(race, use, stop, tank, tyres, stops, longest, start, work)
        except Unsolved:
            return
        if solved is not None and (best is None or solved[1].rank < best[2].rank - EPS):
            best = (stops, *solved)
    for fewest in range(prescribed, most):
        look(fewest)
        if best is not None or work.left < 0:
            break
    if best is None:
        return None
    for _, stops in _promising(lambda laps, stops: _solver(race, use, stop, tank, tyres, laps, stops, longest, start), fewest + 1, most,
                               lambda: (best[2].rank, _lines(race, use, start, best[2].rank))):
        look(stops)
        if work.left < 0:
            break
    return best


def advise(race: Race, use: Use, now: Now, stop: Stop = Stop(), tank: Optional[float] = None, tyres: Tyres = Tyres(),
           price: Optional[float] = None) -> Optional[Advice]:
    """What is left of the race. None when that cannot be said (no lap time, no consumption, no length)."""
    if not use.lap_time or use.lap_time <= 0 or (now.left_s is None and now.lines is None):
        return None
    reach_laps, limit = _range(use, now.energy, now.fuel)
    sets_left = race.tyre_sets is None or now.changes + 1 < race.tyre_sets
    kept = tyres if sets_left else replace(tyres, life=None)                       # no other set: these have to last
    longest, _ = longest_stint(race, use, tank, kept)
    if not math.isfinite(reach_laps) or longest < 1:
        return None
    to_line = 1 - min(max(now.done, 0.0), 1.0)
    # how many lines the car reaches: this lap's one without a reserve (the pits come before it), further ones with
    reach = 0 if reach_laps + EPS < to_line else 1 + max(math.floor(reach_laps - to_line - race.reserve + EPS), 0)
    empty = reach == 0
    if race.max_stint_minutes:
        rest = race.max_stint_minutes * 60 - now.stint_s - to_line * use.lap_time
        reach = min(reach, 1 + max(math.floor(rest / use.lap_time + EPS), 0))
    fuel_reach, set_left = reach, _tyres_left(tyres, now, to_line) if sets_left else None
    if set_left is not None:
        reach = min(reach, max(set_left, 1))
    reach = max(reach, 1)
    rest_of = replace(race, minutes=None, laps=max(now.lines, 1) if now.lines is not None else None)
    start = Start(to_line, reach, now.energy if use.energy else None, now.fuel if use.fuel else None, now.left_s, now.tyre_age,
                  None if set_left is None else max(set_left, 1), now.changes + 1)
    prescribed = max(race.min_stops - now.stops, 0)
    if race.tyre_change and not now.changes:
        prescribed = max(prescribed, 1)
    solved = _next(rest_of, use, stop, tank, kept, prescribed, longest, start)
    if solved is None:                                   # refuelling is not allowed or no set is left: only what is certain
        lines = _lines(rest_of, use, start, 0.0)
        return Advice(lines, reach_laps, limit, 0, spare=reach_laps - (to_line + lines - 1), empty=empty)
    stops, lines, way = solved
    distance = to_line + lines - 1
    if stops == 0 or lines < 2:
        per_lap = distance + race.reserve
        most = now.energy / per_lap if limit == "energy" else now.fuel / per_lap
        return Advice(lines, reach_laps, limit, 0, spare=reach_laps - distance, may_use=most, empty=empty, stints=(lines,))

    last = max(min(reach, lines - 1), 1)
    first = min(max(int(lines - stops * longest), 1), last)
    at = 1 if first == 1 else way.stints[0]              # with the window open: what to fill in when the car comes in now
    if at != way.stints[0]:
        try:
            way = _way(rest_of, use, stop, tank, kept, lines, stops, longest, start, first=at, work=Work(LIVE_WORK)) or way
        except Unsolved:
            pass
        at = way.stints[0]
    energy, fuel, litres, added = way.fillings[0]
    saving = None
    if stops > prescribed and race.refuelling:
        needed = lines - (stops - 1) * longest            # lines this filling has to reach for that
        if needed >= 1 and (set_left is None or needed <= set_left):
            per_lap = to_line + needed - 1 + race.reserve
            less_energy = min(now.energy / per_lap, use.energy) if use.energy and now.energy is not None else None
            less_fuel = min(now.fuel / per_lap, use.fuel) if use.fuel and now.fuel is not None else None
            share = max(1 - less_energy / use.energy if less_energy else 0.0, 1 - less_fuel / use.fuel if less_fuel else 0.0)
            if 0 < share <= SAVING_MAX:
                way_there = to_line + needed - 1
                saving = Saving(stops - 1, less_energy, less_fuel, share, stop.lane, _price(use, share, way_there, price), math.ceil(way_there))
    return Advice(lines, reach_laps, limit, stops, first, last, at, energy, fuel, litres, saving=saving, empty=empty, change=way.changes[0],
                  parts=stop.parts(litres, added, way.changes[0]), lane=stop.lane, stints=way.stints, tyres_end=set_left is not None and set_left < fuel_reach)
