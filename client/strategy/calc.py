"""calc.py — the arithmetic of the stint and energy calculator. Pure: no files, no window, no LMU.

A stint ends when the virtual energy OR the fuel is used up, whichever comes first (LMP2 and LMP3 have no virtual energy), when
the tyres are worn or the driving time is over. plans() works out a whole race beforehand, advise() what is left of it from any
moment on; both ask the same solver (_solve), so that the window and the overlay never disagree.

What is minimised is the time not spent driving: per stop the pit lane, the refuelling, the tyres and what a prescribed minimum
adds, and what old tyres cost per lap. The energy a race needs has to be filled in whatever the plan is, so two plans differ by
their stops, their tyre changes, waiting for the minimum and old tyres only. Where several plans are equally fast, full stints
come first and the short one last (_splits).

"Laps" are counted as finish lines still to cross. A timed race ends at the first line after the clock ran out, and a car
that is not leading may have to drive one lap more: the last filling always holds that lap, too."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Iterable, Iterator, List, NamedTuple, Optional, Tuple

FULL = 100.0                    # % virtual energy
EPS = 1e-6
MORE_STOPS = 2                  # plans shown beyond the fewest stops possible
REALISTIC = 0.06                # lifting earlier saves this much over a stint; more is driving another race
SAVING_MAX = 0.15               # above this it is not even mentioned
SAVING_COST = 0.0015            # part of the lap time that 1 % less costs. Three real races: 0.06, 0.16 and 0.23 % (± 0.1), so on the safe side
# How fast LMU fills virtual energy, %/s. Eight real stops of three hypercars on three tracks, 41 to 99 % added, level before and
# after against the time standing (the tyres taken off): 2.36 to 2.45, no fixed part. docs/LMU_VERIFICATION_PROTOCOL.md (x)
ENERGY_PER_S = 2.4
MAX_STOPS = 200
POLISH_STOPS, POLISH_TRIES = 12, 600     # only with a minimum time for standing, see _polished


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
        return Standing(filling, tyres, max(self.least - filling - tyres, 0.0))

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
    stints: Tuple[int, ...]
    changes: Tuple[bool, ...]
    fillings: tuple
    start: Tuple[Optional[float], Optional[float]]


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


def _aged(first: int, laps: int, loss: float) -> float:
    """Seconds lost in a stint that begins on tyres `first` laps old."""
    return loss * (first * laps + laps * (laps - 1) / 2)


def _split(laps: int, caps: List[int]) -> Optional[List[int]]:
    """Every stint as long as it may be, the short one last; none without a lap."""
    if not len(caps) <= laps <= sum(caps):
        return None
    out = []
    for index, cap in enumerate(caps):
        out.append(min(cap, laps - (len(caps) - index - 1)))
        laps -= out[-1]
    return out


def _level(laps: int, caps: List[int]) -> Optional[List[int]]:
    """As even as the caps allow, the longer ones first."""
    if not len(caps) <= laps <= sum(caps):
        return None
    out = [0] * len(caps)
    open_, left = list(range(len(caps))), laps
    while open_:
        base, more = divmod(left, len(open_))
        full = [index for place, index in enumerate(open_) if caps[index] < base + (place < more)]
        if not full:
            for place, index in enumerate(open_):
                out[index] = base + (place < more)
            break
        for index in full:
            out[index] = caps[index]
            left -= caps[index]
        open_ = [index for index in open_ if index not in full]
    return out if min(out) >= 1 else None


def _on_sets(laps: int, stints: int, sets: int, caps: List[int], life: Optional[int], set_left: Optional[int], even: bool) -> Optional[List[int]]:
    """Stints arranged so that `sets` sets of tyres are enough: the stops at which they are changed are shared out evenly, and the
    stints on one set last no longer than it does."""
    base, more = divmod(stints, sets)
    if not base:
        return None
    groups, begin = [], 0
    for index in range(sets):
        count = base + (index < more)
        groups.append(caps[begin:begin + count])
        begin += count
    limits = [min(sum(group), (life if index or set_left is None else set_left) or laps) for index, group in enumerate(groups)]
    if any(limit < len(group) for limit, group in zip(limits, groups)):
        return None
    if even:
        shares = _level(laps, limits)
    else:                                            # as _split, but every group keeps a lap for each of its stints
        if not stints <= laps <= sum(limits):
            return None
        shares, left, later = [], laps, stints
        for group, limit in zip(groups, limits):
            later -= len(group)
            shares.append(min(limit, left - later))
            left -= shares[-1]
    if shares is None:
        return None
    out: List[int] = []
    for share, group in zip(shares, groups):
        part = (_level if even else _split)(share, group)
        if part is None:
            return None
        out += part
    return out


def _splits(race: Race, use: Use, stop: Stop, tyres: Tyres, laps: int, stops: int, caps: List[int], start: Start) -> Iterator[List[int]]:
    """The stint lengths worth comparing, the preferred ones first: on equal cost the first one counts."""
    seen = set()

    def new(stints: Optional[List[int]]) -> List[List[int]]:
        if stints is None or tuple(stints) in seen:
            return []
        seen.add(tuple(stints))
        return [stints]
    first = new(_split(laps, caps))
    yield from first
    worn = tyres.life is not None or start.set_left is not None
    if worn or tyres.loss > 0:                       # tyres: fewer changes, or younger ones, with other lengths
        most = min((race.tyre_sets or MAX_STOPS + 2) - start.sets_used + 1, stops + 1)
        few = 1
        if tyres.life:
            few = 1 + max(math.ceil((laps - (tyres.life if start.set_left is None else start.set_left)) / tyres.life), 0)
        wanted: Iterable[int] = range(max(few, 1), most + 1)
        if tyres.loss > 0:                           # n sets cost n changes and laps² / 2n of wear: the best number and its neighbours
            ideal = round(laps * math.sqrt(tyres.loss / (2 * stop.tyre * stop.count))) if stop.tyre else most
            wanted = sorted({min(max(sets, few, 1), most) for sets in (few, few + 1, most, *range(ideal - 2, ideal + 3))}) if few <= most else ()
        for sets in wanted:
            arranged = [_on_sets(laps, stops + 1, sets, caps, tyres.life, start.set_left, even) for even in ((False, True) if tyres.loss > 0 else (False,))]
            fresh = [stints for candidate in arranged for stints in new(candidate)]
            yield from fresh
            if any(arranged) and not tyres.loss > 0 and not stop.least:
                break                                # every further change only costs time
    if stop.least and race.refuelling:               # short fillings waste time below the minimum: share it out
        for stints in [list(known) for known in seen]:
            yield from new(_without_waiting(stints, use, stop, caps))
            yield from new(_without_waiting(stints, use, stop, caps, stop.tyre * stop.count))
        yield from new(_level(laps, caps))


def _without_waiting(stints: List[int], use: Use, stop: Stop, caps: List[int], tyres: float = 0.0) -> Optional[List[int]]:
    """Moves laps from the stints before to the short ones at the end, until their filling lasts as long as the minimum."""
    per_lap = replace(stop, least=0.0).standing(use.fuel or 0.0, use.energy or 0.0, False)
    if per_lap <= 0:
        return None
    wanted, out = math.ceil(max(stop.least - tyres, 0.0) / per_lap - EPS), list(stints)
    for index in range(len(out) - 1, 1, -1):
        for giver in [*range(index - 1, 1, -1), 1, 0]:
            if out[index] >= min(wanted, caps[index]):
                break
            spare = out[giver] - (min(wanted, out[giver]) if giver > 1 else 1)
            move = min(spare, min(wanted, caps[index]) - out[index])
            if giver < index and move > 0:
                out[giver] -= move
                out[index] += move
    return out


def _changes(stints: List[int], race: Race, tyres: Tyres, costs, start: Start = GRID) -> Optional[Tuple[float, List[bool]]]:
    """At which stops new tyres pay off. `costs`: per stop the seconds (without, with a change).
    Best way to each stop by the stop of the last change: enough, because a set's age says all about what follows."""
    sets = race.tyre_sets or len(stints) + start.sets_used
    begin = sum(stints[:1])
    left = tyres.life if start.set_left is None else start.set_left
    if left is not None and stints[0] > left:
        return None
    if left is None and tyres.life is None and not tyres.loss > 0 and not race.tyre_change:
        return sum(cost for cost, _ in costs), [False] * len(costs)      # nothing asks for new tyres
    count_sets = race.tyre_sets is not None or race.tyre_change
    # (stint the set began, sets used) -> (seconds, last change, way before it): the ways are linked, not copied
    ways = {(0, start.sets_used): (_aged(start.age, stints[0], tyres.loss), None)}
    driven = [0, begin]
    for count in stints[1:]:
        driven.append(driven[-1] + count)
    for index in range(1, len(stints)):
        following: dict = {}
        for (began, used), (seconds, chain) in ways.items():
            for change in (False, True):
                if change and used >= sets:
                    continue
                if change:
                    key, age, limit = (index, used + 1 if count_sets else 0), 0, tyres.life
                else:
                    key = (began, used)
                    age, limit = driven[index] - driven[began], left if began == 0 else tyres.life
                if limit is not None and age + stints[index] > limit:
                    continue
                aged = _aged(age + (start.age if began == 0 and not change else 0), stints[index], tyres.loss)
                total = seconds + costs[index - 1][change] + aged
                if key not in following or total < following[key][0] - EPS:
                    following[key] = (total, (index, chain) if change else chain)
        if count_sets:                                # more sets used for more time: never better
            best: dict = {}
            for key in sorted(following, key=lambda item: item[1]):
                known = best.get(key[0])
                if known is None or following[key][0] < known - EPS or (race.tyre_change and key[1] == start.sets_used + 1):
                    best[key[0]] = min(following[key][0], known if known is not None else math.inf)
                else:
                    del following[key]
        ways = following
    allowed = [way for way in ways.values() if not race.tyre_change or start.sets_used > 1 or way[1] is not None]
    if not allowed:
        return None
    seconds, chain = min(allowed, key=lambda way: way[0])
    changes = [False] * (len(stints) - 1)
    while chain is not None:
        changes[chain[0] - 1] = True
        chain = chain[1]
    return seconds, changes


def _way(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, laps: int, stops: int, longest: float, start: Start,
         first: Optional[int] = None) -> Optional[_Way]:
    """The fastest way over `laps` lines with `stops` stops. `first`: the first stop has to be there."""
    if race.tyre_change and not stops and start.sets_used < 2:
        return None
    cap = int(min(longest, laps))
    caps = [min(cap if start.reach is None else start.reach, laps)] + [cap] * stops
    if first is not None:
        caps[0] = min(first, caps[0])
    per_lap = _refuelling_of_a_lap(race, use, stop)

    def rated(stints) -> Optional[Tuple[float, _Way]]:
        fillings, levels = _fillings(race, use, tank, stints, start)
        if fillings is None:
            return None
        costs = [tuple(stop.lane + stop.standing(litres, energy, change) for change in (False, True)) for _, _, litres, energy in fillings]
        found = _changes(stints, race, tyres, costs, start)
        if found is None:
            return None
        # a last stint so long that the lap in hand does not fit in is no faster for it: what is not filled in is not saved
        missing = max((stints[-1] + _in_hand(race, start) - tank_laps(use, tank)[0]) * per_lap, 0.0) if stops and race.refuelling else 0.0
        return found[0] + missing, _Way(found[0], tuple(stints), tuple(found[1]), tuple(fillings), levels)
    best: Optional[Tuple[float, _Way]] = None
    for stints in _splits(race, use, stop, tyres, laps, stops, caps, start):
        found = rated(stints) if first is None or stints[0] == first else None
        if found is not None and (best is None or found[0] < best[0] - EPS):
            best = found
    if best is not None and stop.least and 1 < stops <= POLISH_STOPS and race.refuelling:
        best = _polished(best, rated, caps, first is not None)
    return None if best is None else best[1]


def _polished(best: Tuple[float, _Way], rated, caps: List[int], first_stays: bool) -> Tuple[float, _Way]:
    """A minimum time for standing makes short fillings dear and long ones free, with tyres in between: laps are moved from stint
    to stint as long as that makes the plan faster. (Without a minimum there is nothing to gain.)"""
    tries, better = POLISH_TRIES, True
    while better and tries > 0:
        better = False
        stints = best[1].stints
        for step in (1, 2, 4):
            for giver in range(len(stints) - 1, int(first_stays) - 1, -1):
                for taker in range(int(first_stays), len(stints)):
                    if giver == taker or stints[giver] <= step or stints[taker] + step > caps[taker]:
                        continue
                    moved = list(stints)
                    moved[giver] -= step
                    moved[taker] += step
                    tries -= 1
                    found = rated(moved)
                    if found is not None and found[0] < best[0] - EPS:
                        best, better = found, True
                if tries <= 0:
                    return best
    return best


def _solve(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, stops: int, longest: float, start: Start = GRID) -> Optional[Tuple[int, _Way]]:
    """(lines, way) with this many stops. A timed race is as long as its stops leave room for: more laps need longer stops, longer
    stops leave fewer laps. So there is one smallest number of laps that is enough for the clock; it is looked for with the real
    standing times. (Until V1.2.0 a first guess with too short stops was taken, and the whole plan given up when it did not fit.)"""
    def way(laps: int) -> Optional[_Way]:
        return _way(race, use, stop, tank, tyres, laps, stops, longest, start)
    most = _lines(race, use, start, stops * (stop.lane + stop.least))              # no stop is shorter than this
    if race.minutes is None and start.left_s is None:
        found = way(most)
        return None if found is None else (most, found)
    dearest = stop.lane + stop.standing(tank or 0.0, FULL if use.energy else 0.0, True)
    low = stops + 1 if tyres.loss > 0 else max(_lines(race, use, start, stops * dearest), stops + 1)
    if (longest if start.reach is None else start.reach) + stops * longest < low:
        return None
    answer, high = None, max(most, stops + 1) + 1
    while low < high:
        middle = (low + high) // 2
        found = way(middle)
        if found is not None and _lines(race, use, start, found.cost) > middle:
            low = middle + 1                         # the clock is still running
            continue
        if found is not None:
            answer = (middle, found)
        high = middle                                # enough, or more than can be driven with these stops
    return answer


def _plan(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, stops: int, longest: float) -> Optional[Plan]:
    solved = _solve(race, use, stop, tank, tyres, stops, longest)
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
    return Plan(laps, way.stints, tuple(services), way.start[0], way.start[1], way.cost, laps * use.lap_time + way.cost)


def _in_hand(race: Race, start: Start) -> float:
    """Laps the last filling holds beyond the finish."""
    return race.reserve + (1 if race.laps is None and (race.minutes is not None or start.left_s is not None) else 0)


def _fillings(race: Race, use: Use, tank: Optional[float], stints: List[int], start: Start = GRID):
    """([(energy up to, fuel up to, litres added, energy that sets the time) per stop], (energy, fuel) at the start).
    LMU fills fuel along with the virtual energy; should the tank ever be the smaller one, its litres count as the energy of as many laps."""
    more = _in_hand(race, start)
    laps = sum(stints) - 1 + start.to_line

    def levels(per_lap: Optional[float], full: Optional[float], now: Optional[float]):
        if not per_lap:
            return None, [None] * (len(stints) - 1), [0.0] * (len(stints) - 1)
        full = math.inf if full is None else full
        level = begin = min((laps + more) * per_lap, full) if now is None else now
        targets, added = [], []
        for index, stint in enumerate(stints[1:], 1):
            left = max(level - (stints[index - 1] - (1 - start.to_line if index == 1 else 0)) * per_lap, 0.0)
            wanted = min((stint + (more if index == len(stints) - 1 else race.reserve)) * per_lap, full)
            level = max(left, wanted) if race.refuelling else left
            targets.append(level)
            added.append(level - left)
        return begin, targets, added

    if not race.refuelling and _range(use, FULL if start.energy is None else start.energy, tank if start.fuel is None else start.fuel)[0] + EPS < laps + race.reserve:
        return None, (None, None)
    start_energy, energies, energy_added = levels(use.energy, FULL, start.energy)
    start_fuel, fuels, fuel_added = levels(use.fuel, tank, start.fuel)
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
    found = _search(race, use, stop, tank, tyres, longest)
    stint = int(longest) if math.isfinite(longest) else 0
    if not found:
        worn = race.tyre_sets is not None and _search(replace(race, tyre_sets=None), use, stop, tank, Tyres(), longest)
        return Result(stint=stint, limit=limit, problem="tyres" if worn else "no_fuel")
    per_lap = _refuelling_of_a_lap(race, use, stop)

    def lost(plan: Plan) -> float:
        """Comparable: a plan that gets one lap further also had to fill in for it."""
        return plan.cost - plan.laps * per_lap
    least = min(found, key=lambda plan: (round(lost(plan), 6), plan.stops))
    shown = tuple(replace(plan, behind=max(lost(plan) - lost(least), 0.0), best=plan is least) for plan in found
                  if plan.stops <= found[0].stops + MORE_STOPS or abs(plan.stops - least.stops) <= 1)
    best = next(plan for plan in shown if plan.best)
    saving = _saving(race, use, stop, tank, tyres, best, price) if best.stops == found[0].stops else None      # more stops than needed: by choice
    return Result(shown, saving, stint, limit)


def _refuelling_of_a_lap(race: Race, use: Use, stop: Stop) -> float:
    return replace(stop, least=0.0).standing(use.fuel or 0.0, use.energy or 0.0, False) if race.refuelling else 0.0


def _search(race: Race, use: Use, stop: Stop, tank: Optional[float], tyres: Tyres, longest: float) -> List[Plan]:
    """The plans from the fewest stops on, until two more in a row were slower."""
    found: List[Plan] = []
    best = math.inf
    slower = 0
    if race.tyre_sets and tyres.life and race.tyre_sets * tyres.life < 1:
        return found
    per_lap = _refuelling_of_a_lap(race, use, stop)
    for stops in range(max(race.min_stops, 0), MAX_STOPS + 1):
        if stops and stops + 1 > _lines(race, use, GRID, 0.0):
            break
        plan = _plan(race, use, stop, tank, tyres, stops, longest)
        if plan is None:
            if found:
                break
            continue
        found.append(plan)
        lost = plan.cost - plan.laps * per_lap
        slower = 0 if lost < best - EPS else slower + 1
        best = min(best, lost)
        if slower >= MORE_STOPS:
            break
    return found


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
    stint = max(int(normal), 0)
    while stint < others:                            # the shortest stints that make it possible need the least saving
        stint += 1
        energy = FULL / (stint + race.reserve) if use.energy else None
        fuel = tank / (stint + race.reserve) if use.fuel and tank else None
        share = max(1 - energy / use.energy if energy else 0.0, 1 - fuel / use.fuel if fuel else 0.0)
        if share > SAVING_MAX:
            return None
        less = Use(use.lap_time, min(energy, use.energy) if energy else None, min(fuel, use.fuel) if fuel else use.fuel)
        plan = _plan(race, less, stop, tank, tyres, stops, min(stint, others)) if share > 0 else None
        if plan is not None:
            break
    else:
        return None
    # only as many laps as have to be in a stint longer than a filling lasts today are driven that way, the others as always
    long_ = max(math.ceil((plan.laps - len(plan.stints) * normal) / (stint - normal)), 1)
    laps = min(long_, len(plan.stints)) * stint
    cost = min(long_, len(plan.stints)) * _price(use, max(1 - lasts / (stint + race.reserve), 0.0), stint, price)
    per_lap = _refuelling_of_a_lap(race, use, stop)
    gain = (best.cost - best.laps * per_lap) - (plan.cost - plan.laps * per_lap)
    return Saving(stops, less.energy, less.fuel, share, gain, cost, laps, lasts - stint if lasts + EPS >= stint else None)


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
    empty = reach == 0
    if race.max_stint_minutes:
        rest = race.max_stint_minutes * 60 - now.stint_s - to_line * use.lap_time
        reach = min(reach, 1 + max(math.floor(rest / use.lap_time + EPS), 0))
    fuel_reach, set_left = reach, _tyres_left(tyres, now, to_line)
    sets_left = race.tyre_sets is None or now.changes + 1 < race.tyre_sets
    if set_left is not None and not sets_left:
        set_left = None                                  # no other set: these have to last
    if set_left is not None:
        reach = min(reach, max(set_left, 1))
    reach = max(reach, 1)
    rest_of = replace(race, minutes=None, laps=max(now.lines, 1) if now.lines is not None else None)
    start = Start(to_line, reach, now.energy if use.energy else None, now.fuel if use.fuel else None, now.left_s, now.tyre_age,
                  None if set_left is None else max(set_left, 1), now.changes + 1)
    kept = tyres if sets_left else replace(tyres, life=None)
    prescribed = max(race.min_stops - now.stops, 0)
    if race.tyre_change and not now.changes:
        prescribed = max(prescribed, 1)
    solved = None
    for stops in range(prescribed, MAX_STOPS + 1):
        solved = _solve(rest_of, use, stop, tank, kept, stops, longest, start)
        if solved is not None:
            break
        if stops + 1 > _lines(rest_of, use, start, 0.0):
            break
    if solved is not None and tyres.loss > 0 and stops < solved[0] - 1:
        other = _solve(rest_of, use, stop, tank, kept, stops + 1, longest, start)      # younger tyres may be worth a stop
        if other is not None and other[1].cost < solved[1].cost - EPS:
            solved, stops = other, stops + 1
    if solved is None:                                   # refuelling is not allowed or no set is left: only what is certain
        lines = _lines(rest_of, use, start, 0.0)
        return Advice(lines, reach_laps, limit, 0, spare=reach_laps - (to_line + lines - 1), empty=empty)
    lines, way = solved
    distance = to_line + lines - 1
    if stops == 0 or lines < 2:
        per_lap = distance + race.reserve
        most = now.energy / per_lap if limit == "energy" else now.fuel / per_lap
        return Advice(lines, reach_laps, limit, 0, spare=reach_laps - distance, may_use=most, empty=empty, stints=(lines,))

    last = max(min(reach, lines - 1), 1)
    first = min(max(int(lines - stops * longest), 1), last)
    at = 1 if first == 1 else way.stints[0]              # with the window open: what to fill in when the car comes in now
    if at != way.stints[0]:
        way = _way(rest_of, use, stop, tank, kept, lines, stops, longest, start, first=at) or way
        at = way.stints[0]
    energy, fuel, litres, added = way.fillings[0]
    saving = None
    if stops > prescribed and race.refuelling:
        needed = lines - (stops - 1) * longest            # lines this filling has to reach for that
        if set_left is None or needed <= set_left:
            per_lap = to_line + needed - 1 + race.reserve
            less_energy = min(now.energy / per_lap, use.energy) if use.energy and now.energy is not None else None
            less_fuel = min(now.fuel / per_lap, use.fuel) if use.fuel and now.fuel is not None else None
            share = max(1 - less_energy / use.energy if less_energy else 0.0, 1 - less_fuel / use.fuel if less_fuel else 0.0)
            if 0 < share <= SAVING_MAX:
                way_there = to_line + needed - 1
                saving = Saving(stops - 1, less_energy, less_fuel, share, stop.lane, _price(use, share, way_there, price), math.ceil(way_there))
    return Advice(lines, reach_laps, limit, stops, first, last, at, energy, fuel, litres, saving=saving, empty=empty, change=way.changes[0],
                  parts=stop.parts(litres, added, way.changes[0]), lane=stop.lane, stints=way.stints, tyres_end=set_left is not None and set_left < fuel_reach)
