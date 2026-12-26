"""view.py — everything an overlay may look at while it draws. Overlays get a View and nothing else: no LMU, no server.

    view.state        the newest shared.STATE_FIELDS (never None while an overlay is drawn on track)
    view.reference    the chosen Reference (reference.py), None without one
    view.references   all of them by source, e.g. to compare with the Garage16 Best besides the chosen one
    view.delta()      seconds behind (+) or ahead (−) of the reference here, None when that would be wrong
    view.trace        the last metres driven: (travelled, throttle, brake, steering)
    view.corners      what the corners of this lap cost (corners.CornerTracker)
    view.stint        the clean laps of the running stint (stint.StintTracker)
    view.strategy_advice()   what is left of the race: (calc.Advice, figures.Figures), None outside a race
    view.extra        what the server said besides the laps (reference.EXTRA)
    view.lap_steps    LMU's track-limits steps when this lap began
    view.reference_dist(ahead)   the reference's distance `ahead` metres from here
    view.now          seconds, for "ten times a second" (every(…))"""

from __future__ import annotations

import math
from collections import deque
from typing import Deque, Dict, Optional, Tuple

from client.overlays.corners import CornerTracker
from client.overlays.reference import LOADING, READY, Reference
from client.overlays.shared import MENU, NOT_FROM_LINE, PITS, REVERSED
from client.overlays.stint import StintTracker
from client.strategy.live import LiveStrategy

STALE_AFTER_S = 1.0           # LMU's clock stands still this long (menu, pause, closed): the windows go away
TRACE_M = 400.0
TRACE_STEP_M = 1.0


class View:
    def __init__(self) -> None:
        self.state = None
        self.source = ""
        self.references: Dict[str, Reference] = {}
        self.loading = True
        self.now = 0.0
        self.travelled = 0.0                         # metres since the trace began; goes on across the line
        self.trace: Deque[Tuple[float, float, float, float]] = deque()
        self.corners = CornerTracker()
        self.stint = StintTracker()
        self.strategy = LiveStrategy()
        self.extra: dict = {}
        self.lap_steps = 0
        self._moved_at = -math.inf
        self._due: Dict[str, float] = {}
        self._advice: Optional[tuple] = None

    # ------------------------------------------------------------------ the drawing loop feeds it

    def take(self, state, now: float) -> None:
        """A new state from the client."""
        before, self.state, self.now = self.state, state, now
        if before is not None and state.et == before.et:
            return
        self._moved_at = now
        self.corners.feed(state, self.reference, now)
        self.stint.feed(state)
        self.strategy.feed(state)
        if before is None or state.lap_serial != before.lap_serial or state.context_serial != before.context_serial:
            self.lap_steps = state.steps
        if before is None or state.context_serial != before.context_serial:
            self._restart_trace()
        elif state.lap_serial != before.lap_serial:
            # over the line: what was left of the lap before plus what is driven of this one
            step = state.speed * max(state.et - before.et, 0.0)
            self.travelled += step if step < 50.0 else 0.0
        else:
            step = state.dist - before.dist
            if abs(step) > 50.0 or step < 0.0:
                if abs(step) > 50.0:
                    self._restart_trace()
            else:
                self.travelled += step
        if not self.trace or self.travelled - self.trace[-1][0] >= TRACE_STEP_M:
            self.trace.append((self.travelled, state.throttle, state.brake, state.steering))
            while self.trace[0][0] < self.travelled - TRACE_M:
                self.trace.popleft()

    def _restart_trace(self) -> None:
        self.trace.clear()

    def use(self, references: Dict[str, Reference], loading_state: str = READY, extra: Optional[dict] = None) -> None:
        self.references, self.loading, self.extra = references, loading_state == LOADING, extra or {}

    # ------------------------------------------------------------------ what overlays ask

    @property
    def fresh(self) -> bool:
        return self.state is not None and self.now - self._moved_at < STALE_AFTER_S

    @property
    def on_track(self) -> bool:
        """Driving, not in the pit lane, with data that is current."""
        return self.in_car and not self.state.hidden & PITS

    @property
    def in_car(self) -> bool:
        """On track or in the pits, but not in the menu, not paused, and LMU runs."""
        return self.fresh and not self.state.hidden & MENU

    @property
    def reference(self) -> Optional[Reference]:
        return self.references.get(self.source)

    @property
    def comparable(self) -> bool:
        """A lap whose time and position can be compared (no out lap, spin, restart …; shared.py `hidden`)."""
        return self.on_track and not self.state.hidden and not math.isnan(self.state.lap_time)

    def delta(self) -> Optional[float]:
        reference = self.reference
        if reference is None or not self.comparable:
            return None
        return self.state.lap_time - reference.time_at(self.state.dist)

    def strategy_advice(self) -> Optional[tuple]:
        """Worked out at most twice a second."""
        if self.every("strategy advice", 0.5):
            self._advice = self.strategy.advice()
        return self._advice

    def reference_dist(self, ahead: float = 0.0) -> Optional[float]:
        """None: the position is not known, or no reference."""
        reference = self.reference
        if reference is None or self.state is None or self.state.hidden & (REVERSED | NOT_FROM_LINE) == REVERSED:
            return None
        dist = self.state.dist + ahead
        if reference.length > 0:
            if dist < 0:
                dist += reference.length
            elif dist > reference.length:
                dist -= reference.length
        return dist

    def every(self, name: str, seconds: float) -> bool:
        """True at most once per `seconds` (a number that changes 60 times a second cannot be read)."""
        if self.now < self._due.get(name, -math.inf):
            return False
        self._due[name] = self.now + seconds
        return True
