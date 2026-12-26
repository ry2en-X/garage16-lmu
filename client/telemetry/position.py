"""position.py — where the car really was when LMU's lap distance arrived (V1.2).

LMU works out the lap distance 5 times a second, at the moment `current_et`. The telemetry it is recorded with is a little
newer, by turns 2.5 and 12.5 ms (two recordings of raw values, 138 updates). At 250 km/h that moves the position to and fro by
0.35 m, which is what limited braking points and the delta. Speed × (age − the usual age) takes the to and fro out. The usual
age itself stays in, so that new laps lie exactly on the old ones."""

from __future__ import annotations

USUAL_AGE_S = 0.0075
MOST_S = 0.05                  # older or newer than that: not what was measured, nothing is corrected


class LapDistance:
    """Call with every frame; a value LMU did not refresh keeps its correction, so it still stands out as not refreshed."""

    def __init__(self) -> None:
        self._raw = None
        self._shift = 0.0

    def __call__(self, raw: float, speed: float, elapsed: float, current) -> float:
        if raw != self._raw:
            self._raw, self._shift = raw, 0.0
            if isinstance(current, float) and abs(elapsed - current - USUAL_AGE_S) <= MOST_S and raw > 0.0:
                self._shift = speed * (elapsed - current - USUAL_AGE_S)
        return max(raw + self._shift, 0.0) if raw > 0.0 else raw          # never across the line
