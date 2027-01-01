"""
standby.py — V1.2.1.1: while the car stands, one sample a second is enough.

The telemetry loop delivers 60 samples a second, also in the garage: an hour of waiting filled several hundred MB of
memory, and the lap that began there carried all of it into its file. After STANDBY_AFTER_S without moving only one
sample per STANDBY_STEP_S is kept. Nothing that is measured gets less exact:

  * the time keeps running (every kept sample has its own `t`), so lap time and standing time are the same,
  * the last sample before the car moves again is kept too, so the standstill ends to the frame,
  * a frame in which something happens (pit lane, a flag, a penalty, a tyre, the car is put somewhere else) is kept,
  * filling up is a straight line over a second; its first and last sample are kept.

The server knows such a stretch by the car standing at both ends of a step (server/analysis/standing.py).
"""

from __future__ import annotations

from typing import List, Optional, Sequence

STANDBY_AFTER_S = 10.0
STANDBY_STEP_S = 1.0
STANDING_MPS = 0.3          # a car held on the brake trembles a little
MOVED_M = 0.5               # further than this from where it stopped: it was moved (or put into the garage)


class Standby:
    """Decides for every new sample whether it is kept. `watched`: the positions in sample.ext whose change counts as an
    event. One object per recording; begin() when a lap begins (the standstill goes on, the samples are new)."""

    def __init__(self, watched: Sequence[int] = ()) -> None:
        self._watched = tuple(watched)
        self.reset()

    def reset(self) -> None:
        self._since: Optional[float] = None      # session time at which the car stopped
        self._spot = (0.0, 0.0, 0.0)
        self._kept_at = 0.0
        self._state: Optional[tuple] = None
        self._held = None                        # the newest sample that was left out
        self._filling = False

    def begin(self) -> None:
        """A new lap or a new buffer: nothing is held over into it, and its first sample is kept."""
        self._held = None
        self._kept_at = float("-inf")

    def add(self, buffer: List, sample, now: float) -> None:
        """Puts `sample` (session time `now`) into `buffer`, or holds it back while the car stands."""
        state, filling = self._read(sample), False
        spot = (sample.pos_x, sample.pos_z, sample.lap_dist)
        stands = abs(sample.speed) < STANDING_MPS
        moved = any(abs(a - b) > MOVED_M for a, b in zip(spot, self._spot))
        if not stands or moved or self._since is None or now < self._since:
            self.release(buffer)
            self._since, self._spot = now if stands else None, spot
            self._keep(buffer, sample, now, state)
            return
        if buffer:
            before = self._held if self._held is not None else buffer[-1]
            filling = sample.fuel > before.fuel
        if state != self._state or filling != self._filling:       # something happened: the frame before it, and it
            self.release(buffer)
            self._keep(buffer, sample, now, state)
        elif now - self._since < STANDBY_AFTER_S or now - self._kept_at >= STANDBY_STEP_S:
            self._keep(buffer, sample, now, state)
        else:
            self._held = sample
        self._filling = filling

    def release(self, buffer: List) -> None:
        """Puts the newest sample that was left out back (the car moves again, or the lap ends here)."""
        if self._held is not None and buffer and self._held.t > buffer[-1].t:
            buffer.append(self._held)
        self._held = None

    def _keep(self, buffer: List, sample, now: float, state) -> None:
        buffer.append(sample)
        self._held, self._kept_at, self._state = None, now, state

    def _read(self, sample) -> Optional[tuple]:
        ext = sample.ext
        if ext is None or not self._watched:
            return None
        # NaN is not equal to itself: -1 stands for "not given"
        return tuple(v if v == v else -1.0 for v in (ext[i] for i in self._watched if i < len(ext)))
