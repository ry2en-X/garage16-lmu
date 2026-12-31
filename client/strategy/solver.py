"""solver.py — the fastest way to drive a number of laps with a number of stops (V1.2.1.1). Pure arithmetic, used by calc.py.

Fuel is counted in laps: a tank lasts `tank` laps, a lap takes `per_lap` seconds to fill in. At every stop three things are chosen: how
long the next stint is, whether the tyres are changed, how much is filled in. Lost is, per stop, the lane and max(least, refuelling +
tyres), and what the age of the tyres costs. See docs/STRATEGY.md for the model.

Why the answer is the best one, not only a good one:

1. How much to fill in needs no search. During a prescribed minimum some fuel is free (`free`). More fuel on board is never worse, and
   worth at most what it costs to fill in. So the best is: take what is free, as far as it fits, and pay only for what the next stint
   needs. levels() then takes back what nobody needs later.
2. bound() never says too much. It lets every stop use its free amount fully and spreads the laps over the sets of tyres as evenly as
   their life and the number of stints allow; a real plan can only be slower. (Sets of the same kind: sharing the stints out evenly
   allows the most even laps, because a set holds min(stints * longest, life) laps, which grows ever more slowly.)
3. _search() looks for a plan that is not slower than a given time and leaves out only what bound() or a state searched before rules
   out. Searched before means: at least as much fuel, tyres at least as good, and still not fast enough; less fuel is worth at most
   its price. When nothing is found, no such plan exists, and the least time that was ruled out is a proven lower bound.
4. best() asks first for the lower bound itself, which nearly always works at once, then halves the distance between the fastest plan
   found and what is proven until they meet (EPS seconds).

Of all plans that are equally fast one comes out always: first the one that lacks least in the tank at the finish (missing()), then the
one with full stints first and tyres changed as late as possible, because the search goes from the longest next stint to the
shortest and keeps the tyres before it changes them (the first one found within a time is the first of all within that time).

The work is limited (Work): a few odd races would take minutes. Then best() returns the fastest plan found, by _nearly() if need be,
and in `gap` how many seconds faster another one could be at most. 0 means proven. It is counted, not timed, so that every PC comes to the
same answer."""

from __future__ import annotations

import math
from typing import List, NamedTuple, Optional, Tuple

EPS = 1e-6                      # seconds: plans closer together than this are equally fast
WORK = 100_000                  # steps looked at for one question, however many numbers of stops and laps it takes
WIDTH = 6                       # _nearly(): ways followed at the same time
INF = math.inf


class Found(NamedTuple):
    rank: float                          # seconds lost, with what is missing in the tank at the end (see Solver.missing)
    stints: Tuple[int, ...]
    changes: Tuple[bool, ...]
    gap: float                           # another plan could be faster by so much at most, 0 = none is


class Work:
    """What may still be done for one question; several solvers share it."""

    def __init__(self, left: int = WORK):
        self.left = left


class Unsolved(Exception):
    """No plan was found with the work allowed, nor that there is none. The argument: what every plan loses at least."""

    def __init__(self, proven: float):
        super().__init__(proven)
        self.proven = proven


class _Enough(Exception):
    """The work allowed is done."""


class Solver:
    def __init__(self, laps: int, stops: int, longest: int, first: int, tank: float, begin: float, per_lap: float, reserve: float, spare: float,
                 lane: float, tyres: float, least: float, loss: float = 0.0, life: Optional[int] = None, set_left: Optional[int] = None, age: int = 0,
                 sets_left: Optional[int] = None, must_change: bool = False, work: Optional[Work] = None):
        """`longest`, `first`: laps of a stint and of the first one at most. `begin`: fuel at the start, for the first lap as far as it is
        still to drive. `reserve`, `spare`: laps of fuel left after a stint and at the finish. `tyres`: seconds per change. `per_lap` 0:
        no refuelling, or nobody knows how long it takes. `sets_left`: new sets that may still be used."""
        self.laps, self.stops, self.longest, self.first = laps, stops, longest, first
        self.tank, self.begin, self.per_lap, self.reserve, self.spare = tank, begin, per_lap, reserve, spare
        self.lane, self.tyres, self.standing = lane, tyres, (max(least, 0.0), max(least, tyres))
        self.fuelled = per_lap > 0
        self.free = tuple(max(least - used, 0.0) / per_lap if self.fuelled else 0.0 for used in (0.0, tyres))
        room = tank - min(reserve, max(begin - first, 0.0))
        self.usable = tuple(min(free, room) for free in self.free)
        self.loss, self.aging, self.life = loss, loss > 0, INF if life is None else life
        self.set_left = self.life if set_left is None else set_left
        self.age, self.sets_left, self.must_change = age if self.aging else 0, INF if sets_left is None else sets_left, must_change
        self.last = longest                              # laps of the last stint at most, see _least_missing
        self.work = Work() if work is None else work
        self.free_of_charge = False                      # _nearly() always gets to its end
        self._bounds: dict = {}
        self._ruled_out: dict = {}
        self._shares: dict = {}
        self._by_sets: dict = {}

    # ------------------------------------------------------------------ what a lower bound is made of

    def _aged(self, age: int, laps: int) -> float:
        return self.loss * (age * laps + laps * (laps - 1) / 2)

    def _spread(self, laps: int, age: int, room: float, sets) -> float:
        """The least that the age of the tyres costs over `laps` laps, on the set on the car (`room` laps more) and new `sets`, given as
        (number, laps each holds): every lap goes to the youngest tyres. INF: they do not last."""
        if room + sum(count * holds for count, holds in sets) < laps:
            return INF
        if not self.aging:
            return 0.0
        level, total, left = 0, 0.0, laps                # up to `level` every set is used; from one mark to the next nothing changes
        for mark in sorted({age, age + room, *(holds for _, holds in sets)}):
            if mark <= level:
                continue
            on = sum(count for count, holds in sets if holds > level) + (age <= level < age + room)
            if on:
                steps = min(left // on, mark - level)
                total += on * (level * steps + steps * (steps - 1) / 2)
                left -= on * steps
                if steps < mark - level:
                    return self.loss * (total + left * (level + steps))
                if not left:
                    return self.loss * total
            level = mark
        return self.loss * total

    def _share(self, sets: int, stints: int):
        """`stints` stints on `sets` new sets, shared out evenly: (number of sets, laps each holds)."""
        found = self._shares.get((sets, stints))
        if found is None:
            each, more = divmod(stints, sets)
            found = self._shares[sets, stints] = ((more, min((each + 1) * self.longest, self.life)), (sets - more, min(each * self.longest, self.life)))
        return found

    def _by_changes(self, stops: int, laps: int, age: int, room: float, sets_left: float, must: bool) -> list:
        """[(seconds without paid refuelling, laps of free fuel)] for the numbers of tyre changes that can be best."""
        key = (stops, laps, age, room, sets_left, must)
        found = self._bounds.get(key)
        if found is not None:
            return found
        self._worked(5)
        found: list = []
        few, most = int(must), int(min(stops, sets_left))
        while few <= most and room + (few * self.life if few else 0) < laps:
            few += 1
        if few > most:
            self._bounds[key] = found
            return found
        fixed, dearer = stops * (self.lane + self.standing[0]), self.standing[1] - self.standing[0]

        def loosely(changes: int) -> float:              # without looking at the stints; convex in the number of changes
            return fixed + changes * dearer + self._spread(laps, age, room if changes else min(room, stops * self.longest), ((changes, self.life),) if changes else ())

        def exactly(changes: int, floor: float) -> float:
            if not changes:
                return loosely(0)
            nonlocal tried
            least = INF
            for stints in range(stops, changes - 1, -1):                     # on the new sets, the others still on this one
                tried += 1
                still, sets = min((stops - stints) * self.longest, room), self._share(changes, stints)
                if still + sets[0][0] * sets[0][1] + sets[1][0] * sets[1][1] < laps:
                    continue
                least = min(least, fixed + changes * dearer + self._spread(laps, age, still, sets))
                if least <= floor + 1e-9:
                    break
            return least
        tried = 0
        low, high = few, most if self.aging else few
        while low < high:
            middle = (low + high) // 2
            if loosely(middle) <= loosely(middle + 1):
                high = middle
            else:
                low = middle + 1
        best, at, values = INF, low, []
        for changes in range(low, most + 1):             # more changes than that: only if the stints ask for it
            floor = loosely(changes)
            if floor >= best:
                break
            value = exactly(changes, floor)
            if value < best:
                best, at = value, changes
                values.append((value, changes))
        worth = self.per_lap * (self.usable[0] - self.usable[1])             # a stop without a change has so much more free fuel
        for changes in range(low - 1, few - 1, -1):
            floor = loosely(changes)
            if floor >= best + (at - changes) * worth:
                break
            values.append((exactly(changes, floor), changes))
        self._worked(tried // 4)
        found += [(value, changes * self.usable[1] + (stops - changes) * self.usable[0]) for value, changes in values if value < INF]
        self._bounds[key] = found                        # not before: the work can end in _worked()
        return found

    def bound(self, stops: int, laps: int, fuel: float, age: int, room: float, sets_left: float, must: bool) -> float:
        """No way from here to the finish loses less: before a stop, with so many stops and laps to go."""
        if not stops:
            return INF if must or laps else 0.0
        if not stops <= laps <= stops * self.longest:
            return INF
        lacking, least = laps + self.spare - fuel, INF
        for seconds, free in self._by_changes(stops, laps, age, room, sets_left, must):
            least = min(least, seconds + (self.per_lap * (lacking - free) if self.fuelled and lacking > free else 0.0))
        return least

    # ------------------------------------------------------------------ the search

    def _worked(self, steps: int) -> None:
        if self.free_of_charge:
            return
        self.work.left -= steps
        if self.work.left < 0:
            raise _Enough()

    def _begin(self, count: int):
        """(seconds, state before the first stop) after a first stint of `count` laps."""
        if count > min(self.first, self.set_left):
            return None
        return self._aged(self.age, count), (self.stops, self.laps - count, round(max(self.begin - count, 0.0), 9), self.age + count if self.aging else 0,
                                             self.set_left - count, self.sets_left, self.must_change)

    def _begins(self, only_first: Optional[int] = None) -> list:
        counts = [only_first] if only_first else range(min(self.first, self.laps - self.stops), max(1, self.laps - self.stops * self.longest) - 1, -1)
        return [(count, *begin) for count in counts if (begin := self._begin(count)) is not None]

    def _least(self, begins: list) -> float:
        self.free_of_charge = True
        least = min((seconds + self.bound(*state) for _, seconds, state in begins), default=INF)
        self.free_of_charge = False
        return least

    def _step(self, state, count: int, change: bool):
        """(seconds, state before the next stop) of one stop and the `count` laps after it."""
        stops, laps, fuel, age, room, sets_left, must = state
        if change:
            if sets_left < 1:
                return None
            age, room, sets_left, must = 0, self.life, sets_left - 1, False
        if count > room or (stops == 1 and count > self.last):
            return None
        seconds = self.lane + self.standing[change] + self._aged(age, count)
        if self.fuelled:
            there, wanted = min(fuel + self.free[change], self.tank), count + (self.spare if stops == 1 else self.reserve)
            if wanted > there:                           # paid for; beyond the tank it is missing, but no less dear for that
                seconds += self.per_lap * (wanted - there)
                there = min(wanted, self.tank)
            fuel = round(there - count, 9)
        return seconds, (stops - 1, laps - count, fuel, age + count if self.aging else 0, room - count, sets_left, must)

    def _proven(self, state) -> float:
        """What the searches so far say about this state: at least so many seconds."""
        stops, laps, fuel, age, room, sets_left, must = state
        least = 0.0
        for there, holds, old, seconds in self._ruled_out.get((stops, laps, sets_left, must), ()):
            if room <= holds and age >= old:
                least = max(least, seconds if fuel <= there else seconds - self.per_lap * (fuel - there))
        return least

    def _search(self, state, budget: float) -> Tuple[Optional[list], float]:
        """(the preferred way to the finish within `budget` seconds as [(laps, change)], 0) or (None, the seconds it takes at least)."""
        stops, laps, fuel, age, room, sets_left, must = state
        if not stops:
            return (None if must or laps else []), INF
        least = self._proven(state)
        if least > budget:
            return None, least
        counts, least = range(min(self.longest, laps - stops + 1), max(1, laps - (stops - 1) * self.longest) - 1, -1), INF
        self._worked(1 + len(counts) + len(self._ruled_out.get((stops, laps, sets_left, must), ())) // 4)
        for count in counts:
            for change in (False, True):
                step = self._step(state, count, change)
                if step is None:
                    continue
                seconds, following = step
                floor = seconds + self.bound(*following)
                if floor <= budget:
                    way, floor = self._search(following, budget - seconds)
                    if way is not None:
                        return [(count, change), *way], 0.0
                    floor += seconds
                least = min(least, floor)
        ruled_out = self._ruled_out.setdefault((stops, laps, sets_left, must), [])
        ruled_out[:] = [known for known in ruled_out if not (known[0] <= fuel and known[1] <= room and known[2] >= age and known[3] <= least)]
        ruled_out.append((fuel, room, age, least))
        return None, least

    def _within(self, begins: list, budget: float) -> Tuple[Optional[list], float]:
        least = INF
        for count, seconds, state in begins:
            floor = seconds + self.bound(*state)
            if floor <= budget:
                way, floor = self._search(state, budget - seconds)
                if way is not None:
                    return [(count, False), *way], 0.0
                floor += seconds
            least = min(least, floor)
        return None, least

    def _rank(self, way: list) -> float:
        total, state = self._begin(way[0][0])
        for count, change in way[1:]:
            seconds, state = self._step(state, count, change)
            total += seconds
        return total

    def most(self) -> float:
        """The fastest plan loses this at most, if there is one."""
        sets = min(self.stops, self.sets_left)
        aged = 0.0 if not self.aging else self._aged(self.age, min(self.laps, self.set_left + sets * self.life)) if self.life == INF else \
            self._aged(self.age, min(self.laps, self.set_left)) + sets * self._aged(0, min(self.laps, self.life))
        return self.stops * (self.lane + self.standing[0] + self.tyres) + self.per_lap * (self.laps + self.spare) + aged

    def _nearly(self, begins: list) -> Optional[list]:
        """A good way without a proof: from stop to stop only the WIDTH most promising ones by bound() are followed."""
        self.free_of_charge = True
        try:
            ways = [(seconds + self.bound(*state), seconds, state, ((count, False),)) for count, seconds, state in begins]
            for _ in range(self.stops):
                ways = sorted((way for way in ways if way[0] < INF), key=lambda way: way[0])[:WIDTH]
                following: dict = {}
                for _, seconds, state, before in ways:
                    stops, laps = state[:2]
                    for count in range(min(self.longest, laps - stops + 1), max(1, laps - (stops - 1) * self.longest) - 1, -1):
                        for change in (False, True):
                            step = self._step(state, count, change)
                            if step is not None and (step[1] not in following or seconds + step[0] < following[step[1]][1]):
                                following[step[1]] = seconds + step[0] + self.bound(*step[1]), seconds + step[0], step[1], (*before, (count, change))
                ways = list(following.values())
            done = min(ways, key=lambda way: way[0], default=None)
            return None if done is None or done[0] == INF else list(done[3])
        finally:
            self.free_of_charge = False

    def _least_missing(self, begins: list, way: list, budget: float) -> list:
        """Of the ways as fast as this one the first that lacks least in the tank at the finish. Only from here on is the last stint
        limited, so what was ruled out before stays ruled out."""
        while len(way) > 1 and way[-1][0] > 1 and self.missing(way[-1][0]) > 0:
            self.last = way[-1][0] - 1
            shorter = self._within(begins, budget)[0]
            if shorter is None:
                break
            way = shorter
        return way

    def best(self, only_first: Optional[int] = None, running: float = -INF, enough: float = INF) -> Optional[Found]:
        """The fastest way; None: there is none. `only_first`: the first stop has to be after so many laps. When only a comparison is
        needed, the search may end early: with a way faster than `running`, or as soon as none is faster than `enough`.
        Unsolved: the work allowed was not enough for an answer."""
        begins = self._begins(only_first)
        proven, rank, way, step = self._least(begins), INF, None, 0.0
        try:
            while way is None and proven < INF:          # at the bound itself, then ever further above it
                way, least = self._within(begins, proven + max(step, EPS))
                proven, step = max(proven, least), step * 4 or 1.0
            if way is None:
                return None
            rank = self._rank(way)
            while rank - proven > EPS and rank >= running and proven < enough:
                closer, least = self._within(begins, (rank + proven) / 2)
                if closer is None:
                    proven = max(proven, least)
                else:
                    way, rank = closer, self._rank(closer)
            if rank - proven <= EPS:
                way = self._least_missing(begins, way, proven + EPS)
        except _Enough:
            if running > -INF or enough < INF:           # a comparison needs the truth
                raise Unsolved(proven) from None
            other = self._nearly(begins)
            if other is not None and self._rank(other) < rank:
                way, rank = other, self._rank(other)
            if way is None:
                raise Unsolved(proven) from None
        gap = max(rank - proven, 0.0)
        return Found(rank, tuple(count for count, _ in way), tuple(change for _, change in way[1:]), gap if gap > EPS else 0.0)

    # ------------------------------------------------------------------ what comes out

    def missing(self, last: int) -> float:
        """Seconds in `rank` that are not lost: fuel for the lap in hand that did not fit into the tank after the last stop. A plan must
        not look faster only because it goes without."""
        return self.per_lap * max(last + self.spare - self.tank, 0.0) if self.stops and self.fuelled else 0.0

    def levels(self, stints, changes) -> List[Tuple[float, float]]:
        """Per stop the fuel in laps (before, after): as little as possible without losing time."""
        wanted = [count + self.reserve for count in stints[1:]]
        if wanted:
            wanted[-1] = min(stints[-1] + self.spare, self.tank)
        fuel, taken = self.begin, []
        for count, change, need in zip(stints, changes, wanted):
            fuel = max(fuel - count, 0.0)
            there = min(fuel + self.free[change], self.tank)
            taken.append(self.free[change] + max(need - there, 0.0))
            fuel = max(there, need)
        for index in range(len(wanted) - 2, -1, -1):     # what a later stop cannot take in for nothing has to be there before
            if self.fuelled:
                wanted[index] = max(wanted[index], stints[index + 1] + wanted[index + 1] - taken[index + 1])
        fuel, out = self.begin, []
        for count, need in zip(stints, wanted):
            before = max(fuel - count, 0.0)
            fuel = max(before, need)
            out.append((before, fuel))
        return out

    def least(self) -> float:
        """No plan loses less than this. Quickly said, without a search, and nearly always the answer itself."""
        return self._least(self._begins())

    def roughly(self, stops: int, or_more: bool = False) -> float:
        """No plan with so many stops, `or_more`, loses less than this. Quicker than least() and good for any number of stops: it does not
        look at the stints."""
        lacking, least = self.per_lap * max(self.laps + self.spare - self.begin, 0.0) if self.fuelled and stops else 0.0, INF
        most = int(min(self.laps - 1 if or_more else stops, self.sets_left))
        for changes in range(int(self.must_change), most + 1):
            aged = self._by_sets.get(changes)
            if aged is None:
                aged = self._by_sets[changes] = self._spread(self.laps, self.age, self.set_left, ((changes, self.life),) if changes else ())
            made = max(stops, changes)
            value = made * self.lane + max(made * self.standing[0], lacking + changes * self.tyres) + aged
            if value > least:
                break                                    # convex: from here on it only gets more
            least = value
        return least
