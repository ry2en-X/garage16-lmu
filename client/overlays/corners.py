"""corners.py — what each corner of the running lap cost against the reference, counted as the lap analysis counts it.

The reference's corners (apex, braking point, gear, lowest speed) come with it from the server, which finds them with
server/analysis/corners.py. A corner's time is measured over the same stretch as there: from where its braking zone
begins (the last point before the apex at the top speed of both laps' average) to where the next one's begins; the first
also holds the straight from the line, the last runs to the line. So the number is only known once the next braking zone
has been reached. A lap that was not driven from the line in one go (pits, out lap, spin, restart, a hole in the data)
gives no numbers."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence

STEP_M = 2.0                  # server: corner_analysis
SMOOTH = 8                    # points each side: CORNER_SMOOTH_M
BRAKE_ON_PCT = 10.0           # server: BRAKE_ON_PCT
TOP_KMH = 0.5
SLOWED_KMH = 10.0             # this much under the top speed: the braking zone has begun
NEAR_BRAKE_M = 50.0
AFTER_APEX_M = 40.0           # this far past the apex the braking point is told
START_M = 40.0                # the first sample of a lap seen from the line lies within this
END_M = 30.0
GAP_M, GAP_S = 25.0, 1.0
LOOK_EVERY_M = 6.0


@dataclass(frozen=True)
class Corner:
    apex: float                          # m
    brake: Optional[float]               # m, None: no braking
    speed: float                         # km/h, lowest
    gear: Optional[int]


@dataclass(frozen=True)
class Result:
    n: int                               # corner number, as the lap analysis counts
    loss: Optional[float]                # s against the reference, + = slower; None: the stretch is not finished
    brake_diff: Optional[float]          # m, + = braked later than the reference
    at: float                            # view.now when it became known


def parse(listed) -> tuple:
    """The corners as the server sends them; nothing when anything is wrong with them."""
    try:
        corners = tuple(Corner(float(c["apex"]), None if c.get("brake") is None else float(c["brake"]), float(c["speed"]),
                               None if c.get("gear") is None else int(c["gear"])) for c in listed or ())
    except (KeyError, TypeError, ValueError, AttributeError):
        return ()
    return corners if all(a.apex < b.apex for a, b in zip(corners, corners[1:])) else ()


def _interp(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    i = bisect_right(xs, x)
    if i <= 0:
        return ys[0]
    if i >= len(xs):
        return ys[-1]
    return ys[i - 1] + (x - xs[i - 1]) / (xs[i] - xs[i - 1]) * (ys[i] - ys[i - 1])


class CornerTracker:
    def __init__(self) -> None:
        self.latest: Optional[Result] = None          # the corner just driven
        self.worst: Optional[Result] = None           # of the lap before: the one that cost the most
        self._context = self._serial = self._reference = None
        self._start_lap()

    def _start_lap(self) -> None:
        self.d: List[float] = []                      # the lap as driven: distance, lap clock, km/h, brake %
        self.t: List[float] = []
        self.v: List[float] = []
        self.b: List[float] = []
        self.broken = False
        self._gaps: List[tuple] = []
        self._start_count()

    def _start_count(self) -> None:
        self.entries: List[float] = []                # where each corner's braking zone begins
        self.results: List[Optional[Result]] = []
        self._told = 0
        self._looked = -math.inf

    # ------------------------------------------------------------------ one state

    def feed(self, state, reference, now: float) -> None:
        if state.context_serial != self._context:
            self._context, self._serial = state.context_serial, state.lap_serial
            self.latest = self.worst = None
            self._start_lap()
        lap_id = None if reference is None else (reference.lap_id, len(reference.corners))
        if lap_id != self._reference:
            self._reference, self.latest, self.worst = lap_id, None, None
            self._start_count()
        if state.lap_serial != self._serial:
            self._finish(reference, now)
            self._serial = state.lap_serial
            self._start_lap()
        if state.hidden or math.isnan(state.lap_time):
            self.broken, self.latest = True, None
        if self.broken:
            return
        if self.d:
            if state.dist <= self.d[-1]:
                return
            if state.dist - self.d[-1] > GAP_M or state.lap_time - self.t[-1] > GAP_S:
                self._gaps.append((self.d[-1], state.dist))
        elif state.dist > START_M:
            self.broken = True                        # switched on in the middle of a lap
            return
        self.d.append(state.dist)
        self.t.append(state.lap_time)
        self.v.append(state.speed * 3.6)
        self.b.append(state.brake * 100.0)
        if reference is not None and reference.corners and state.dist - self._looked >= LOOK_EVERY_M:
            self._looked = state.dist
            self._advance(reference, now)

    # ------------------------------------------------------------------ the stretches

    def _boundary(self, reference, after: float, upto: float, finished: bool) -> Optional[float]:
        """Where the braking zone before an apex begins, as server/analysis/corners._find_corners places it."""
        lo = max(self.d[0], reference.start)
        first = max(int((after - lo) / STEP_M) - SMOOTH, 0)
        last = int((min(upto + SMOOTH * STEP_M, self.d[-1]) - lo) / STEP_M)
        grid = [lo + STEP_M * k for k in range(first, last + 1)]
        raw = [(_interp(x, self.d, self.v) + (reference.value("speed", x) or 0.0)) / 2.0 for x in grid]
        if not raw:
            return None
        padded = [raw[0]] * SMOOTH + raw + [raw[-1]] * SMOOTH
        total, smooth = sum(padded[:2 * SMOOTH + 1]), []
        for i in range(len(raw)):
            smooth.append(total / (2 * SMOOTH + 1))
            if i + 1 < len(raw):
                total += padded[i + 2 * SMOOTH + 1] - padded[i]
        inside = [(x, s) for x, s in zip(grid, smooth) if after - STEP_M / 2 <= x <= upto]
        if not inside:
            return None
        top = max(s for _, s in inside)
        if not finished and top - inside[-1][1] < SLOWED_KMH:
            return None
        return next(x for x, s in reversed(inside) if s >= top - TOP_KMH)

    def _advance(self, reference, now: float, at_the_end: bool = False) -> None:
        corners, position = reference.corners, self.d[-1]
        while len(self.entries) < len(corners):
            i = len(self.entries)
            after = corners[i - 1].apex if i else max(self.d[0], reference.start)
            corner = corners[i]
            finished = at_the_end or position >= corner.apex + SMOOTH * STEP_M
            braking = corner.apex if corner.brake is None else corner.brake
            if not finished and position < braking - NEAR_BRAKE_M:
                break
            entry = self._boundary(reference, after, min(position, corner.apex), finished)
            if entry is None:
                break
            self.entries.append(entry)
            if i:
                self._close(reference, i - 1, entry, now)
        i = len(self.results)
        if self._told <= i < len(self.entries) and position >= corners[i].apex + AFTER_APEX_M:
            self._told = i + 1
            diff = self._brake_diff(corners[i], self.entries[i], position)
            if diff is not None:
                self.latest = Result(i + 1, None, diff, now)

    def _brake_diff(self, corner: Corner, entry: float, end: float) -> Optional[float]:
        if corner.brake is None:
            return None
        i0, i1 = bisect_left(self.d, entry), bisect_right(self.d, end)
        if i1 - i0 < 3:
            return None
        apex = min(range(i0, i1), key=self.v.__getitem__)
        on = next((i for i in range(i0, apex + 1) if self.b[i] >= BRAKE_ON_PCT), None)
        if on is None:
            return None
        at = self.d[on]
        if on and self.b[on - 1] < BRAKE_ON_PCT:
            share = (BRAKE_ON_PCT - self.b[on - 1]) / (self.b[on] - self.b[on - 1])
            at = self.d[on - 1] + share * (self.d[on] - self.d[on - 1])
        return at - corner.brake

    def _close(self, reference, i: int, end: float, now: float) -> None:
        start = self.entries[i] if i else max(self.d[0], reference.start)
        upto = reference.corners[i + 1].apex if i + 1 < len(reference.corners) else end      # its end depends on that far
        if any(a < upto and b > start for a, b in self._gaps):
            self.results.append(None)
            return
        driven = _interp(end, self.d, self.t) - _interp(start, self.d, self.t)
        loss = driven - (reference.time_at(end) - reference.time_at(start))
        result = Result(i + 1, loss, self._brake_diff(reference.corners[i], self.entries[i], end), now)
        self.results.append(result)
        self.latest = result

    def _finish(self, reference, now: float) -> None:
        """Over the line: the last stretches, and which corner cost the most."""
        self.worst = None
        if self.broken or reference is None or not reference.corners or len(self.d) < 2 or self.d[-1] < reference.end - END_M:
            return
        if self.d[-1] < reference.end:
            self.t.append(self.t[-1] + (reference.end - self.d[-1]) / max(self.v[-1] / 3.6, 5.0))
            for values in (self.v, self.b):
                values.append(values[-1])
            self.d.append(reference.end)
        self._advance(reference, now, at_the_end=True)
        count = len(reference.corners)
        if len(self.entries) == count and len(self.results) == count - 1:
            self._close(reference, count - 1, reference.end, now)
        if len(self.results) == count and all(self.results):          # every corner, or "the most" says nothing
            self.worst = replace(max(self.results, key=lambda result: result.loss), at=now)
