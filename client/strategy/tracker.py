"""tracker.py — what a lap and a stop really cost, measured while driving.

Fed with the frames of client/overlays/live.py (shared.STATE_FIELDS), in the client and in the overlay process alike.
The laps are the clean ones of the Stint overlay (StintTracker: driven from the line, counted by LMU), but of the whole session.

A stop is what happens between driving into the pit lane and out of it, only in a race and only when the car drove in: the
start, the garage and a tow are none. The pit lane's own loss comes from the lines before and after: that time minus as many
median laps minus the standing."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median
from typing import List, Optional

from client.overlays.shared import MENU, NOT_FROM_LINE, PITS
from client.overlays.stint import OUTLIER, Lap, StintTracker
from client.strategy.calc import Now, Use

RECENT_LAPS = 8                 # the consumption of now counts, not that of the first laps
LAPS_FOR_LOSS = 3
STANDS_MPS = 0.5
DROVE_IN_MPS = 5.0
RISE_FUEL, RISE_ENERGY = 0.02, 0.0002        # per frame; less is noise
LANE_MIN_S, LANE_MAX_S = 5.0, 120.0
RACE = range(10, 14)
MAX_LINES = 5000


@dataclass(frozen=True)
class PitStop:
    standing: float
    litres: float                        # added
    energy: float                        # added, %
    lane: Optional[float] = None         # lost by the pit lane alone; known one lap later


def is_race(session: Optional[int]) -> bool:
    return session in RACE


def typical(laps: List[Lap]) -> Optional[Use]:
    """Median of the newest laps, without those slower than 107 % (traffic, yellow flags)."""
    if not laps:
        return None
    limit = median(lap.time for lap in laps) * OUTLIER
    clean = [lap for lap in laps if lap.time <= limit][-RECENT_LAPS:]
    energy = [lap.energy for lap in clean if lap.energy is not None]
    fuel = [lap.fuel for lap in clean if lap.fuel is not None]
    return Use(median(lap.time for lap in clean), median(energy) if energy else None, median(fuel) if fuel else None)


class SessionTracker:
    def __init__(self) -> None:
        self.track_length = 0.0          # from the context: how far the running lap is
        self.changed = 0                 # goes up with every lap and stop: something to save
        self._context: Optional[int] = None
        self._reset(None)

    def _reset(self, state) -> None:
        self.state = state
        self.laps: List[Lap] = []
        self.stops: List[PitStop] = []
        self.driving_since: Optional[float] = None      # session clock at the pit exit (or the start)
        self._stint = StintTracker()
        self._known = 0
        self._visit: Optional[dict] = None
        self._line_et: Optional[float] = None           # when the running lap began
        self._open: Optional[dict] = None               # a stop whose out lap is not finished

    # ------------------------------------------------------------------ frames

    def feed(self, state) -> None:
        last = self.state
        if state.context_serial != self._context or last is None:
            self._context = state.context_serial
            self._reset(state)
            self._stint.feed(state)
            self.driving_since = state.et
            return
        self._stint.feed(state)
        self._take_laps()
        if state.lap_serial != last.lap_serial:
            self._line(state, state.et - state.lap_time if not math.isnan(state.lap_time) else state.et)
        self._pits(last, state)
        self.state = state

    def _take_laps(self) -> None:
        """The stint's laps are gone with the next stop; here they stay. LMU's own time of a lap comes a little later."""
        found = self._stint.laps
        if len(found) < self._known:
            self._known = 0
        if len(found) > self._known:
            self.laps.extend(found[self._known:])
            self._known = len(found)
            self.changed += 1
        elif found and self.laps and found[-1] != self.laps[-1]:
            self.laps[-1] = found[-1]

    def _line(self, state, et: float) -> None:
        self._line_et = et
        if self._visit is not None:
            self._visit["lines"] += 1
        elif self._open is not None:
            stop, self._open = self._open, None
            use = typical(self.laps)
            if stop["before"] is None or use is None or len(self.laps) < LAPS_FOR_LOSS:
                return
            lane = et - stop["before"] - (stop["lines"] + 1) * use.lap_time - self.stops[-1].standing
            if LANE_MIN_S <= lane <= LANE_MAX_S:
                done = self.stops[-1]
                self.stops[-1] = PitStop(done.standing, done.litres, done.energy, lane)
                self.changed += 1

    def _pits(self, last, state) -> None:
        inside, was = bool(state.hidden & PITS), bool(last.hidden & PITS)
        if state.hidden & MENU:
            self._visit = self._open = None              # back in the garage: whatever follows is no stop
        if inside and not was:
            put_there = state.hidden & ~last.hidden & NOT_FROM_LINE                     # towed, or back to the garage
            drove = last.speed >= DROVE_IN_MPS and not state.hidden & MENU and not put_there and is_race(state.session)
            self._open = None
            self._visit = {"standing": 0.0, "litres": 0.0, "energy": 0.0, "before": self._line_et, "lines": 0} if drove else None
        visit = self._visit
        if inside and was and visit is not None:
            step = state.et - last.et
            if state.speed < STANDS_MPS and 0 < step < 5.0:
                visit["standing"] += step
            for name, more, noise, scale in (("litres", state.fuel - last.fuel, RISE_FUEL, 1.0),
                                             ("energy", state.virtual_energy - last.virtual_energy, RISE_ENERGY, 100.0)):
                if more > noise:                         # False for NaN, too
                    visit[name] += more * scale
        if was and not inside:
            self.driving_since = state.et
            if visit is not None:
                self._visit = None
                if visit["standing"] > 1.0:
                    self.stops.append(PitStop(visit["standing"], visit["litres"], visit["energy"]))
                    self._open = visit
                    self.changed += 1

    # ------------------------------------------------------------------ what the calculator asks

    @property
    def race(self) -> bool:
        return self.state is not None and is_race(self.state.session)

    def use(self) -> Optional[Use]:
        return typical(self.laps)

    def done(self, lap_time: Optional[float] = None) -> float:
        """Part of the running lap that is driven."""
        state = self.state
        if state is None:
            return 0.0
        if self.track_length > 0:
            return min(max(state.dist / self.track_length, 0.0), 1.0)
        return min(max(state.lap_time / lap_time, 0.0), 1.0) if lap_time and not math.isnan(state.lap_time) else 0.0

    def now(self, lap_time: Optional[float] = None) -> Optional[Now]:
        """This moment, None without a session clock or a number of laps."""
        state = self.state
        if state is None:
            return None
        left = float(state.session_left) if state.session_left > 0 else None        # NaN and "no limit" (negative): None
        # LMU counts the lap from the grid to the line as 0, the first race lap is 1
        lines = state.max_laps - max(state.lap, 1) + 1 if 0 < state.max_laps <= MAX_LINES else None
        if left is None and lines is None:
            return None
        energy = state.virtual_energy * 100 if 0 < state.virtual_energy <= 1.5 else None
        return Now(self.done(lap_time), energy, float(state.fuel) if state.fuel > 0 else None, left, lines,
                   len(self.stops), max(state.et - self.driving_since, 0.0) if self.driving_since is not None else 0.0)
