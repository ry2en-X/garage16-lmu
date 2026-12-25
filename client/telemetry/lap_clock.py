"""
client/telemetry/lap_clock.py — how long a lap took when LMU gives no time for it (V1.1), and why a
lap number the driver drove has no saved lap.

LMU reports no lap time (0 or -1) for some laps, most likely the ones it does not count (assumption:
no client log of such a lap exists yet). Up to V1.0.9 they were thrown away. Now the time is measured
from the recording, finish line to finish line, the way the server does it (server/laps/lap_trace.py
lap_clock): from the first sample after the line (plus the few metres already driven at that moment)
to the moment LMU switches to the next lap number. The lap is marked "measured", never valid, never a
record, never a reference.

Only a whole lap can be measured. A fragment (out lap from the garage, joined in mid-lap, back to the
garage, restart) stays out, and the driver is told which lap number it was and why: LapGap.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import List, Optional, Sequence, Tuple

from client.i18n import N_

LMU, MEASURED = "lmu", "measured"      # laps.lap_time_source on the server (server/laps/schemas.py)

RESET_DROP_M = 500.0                   # a drop of the lap distance by more than this is no jitter
TRACK_MIN_M, TRACK_MAX_M = 500.0, 100_000.0
START_SPEED_S = 0.3                    # as server/laps/lap_trace.py
MOVING_MPS = 5.0
LINE_GAP_MAX_S = 1.0
START_AT_LINE_M = 60.0                 # LMU refreshes the lap distance about 5 times a second: 20 m at 100 m/s, plus air
REACHED_SHARE = 0.95                   # the last sample lies behind this share of the track ...
DRIVEN_SHARE = 0.85                    # ... and the speed says that this share of it was really driven
MAX_SECONDS = 3600.0                   # the server takes no longer lap (schemas.MAX_LAP_TIME_SECONDS)
DRIVEN_MIN_M = 100.0                   # less than this: the car stood in the garage, no lap to talk about

# reason -> English source text, {0} = lap number
GAP_GARAGE, GAP_NO_START, GAP_SHORT, GAP_TOO_LONG, GAP_NO_DATA = "garage", "no_start", "short", "too_long", "no_data"
GAP_SESSION, GAP_JUMP, GAP_SKIPPED, GAP_SKIPPED_RANGE = "session", "jump", "skipped", "skipped_range"
GAP_LMU_CLOSED, GAP_ERROR, GAP_CLIENT_CLOSED = "lmu_closed", "error", "client_closed"
GAP_TEXTS = {
    GAP_GARAGE: N_("Lap {0} not saved: no lap time from LMU, and the car went back to the garage on the way."),
    GAP_NO_START: N_("Lap {0} not saved: no lap time from LMU, and the lap did not begin at the finish line (out lap, or recording started later)."),
    GAP_SHORT: N_("Lap {0} not saved: no lap time from LMU, and only {1} of {2} km were driven."),
    GAP_TOO_LONG: N_("Lap {0} not saved: no lap time from LMU, and it took more than an hour."),
    GAP_NO_DATA: N_("Lap {0} not saved: no telemetry was recorded for it."),
    GAP_SESSION: N_("Lap {0} not saved: a new session or a restart came before the finish line."),
    GAP_JUMP: N_("Lap {0} not saved: LMU's lap counter jumped from {0} to {1}."),
    GAP_SKIPPED: N_("Lap {0} not recorded: LMU's lap counter passed it without any data."),
    GAP_SKIPPED_RANGE: N_("Laps {0} to {1} not recorded: LMU's lap counter passed them without any data."),
    GAP_LMU_CLOSED: N_("Lap {0} not saved: LMU was closed before the finish line."),
    GAP_ERROR: N_("Lap {0} not saved: the connection to LMU broke off. The log file says why."),
    GAP_CLIENT_CLOSED: N_("Lap {0} not saved: Garage16 was closed before the finish line."),
}


@dataclass(frozen=True)
class LapGap:
    """A driven lap number without a saved lap."""
    lap_number: int
    reason: str                        # a GAP_TEXTS entry
    more: Tuple = ()                   # {1} … of its text

    @property
    def text(self) -> str:
        return GAP_TEXTS[self.reason]

    @property
    def args(self) -> tuple:
        return (self.lap_number, *self.more)

    def __str__(self) -> str:
        return self.text.format(*self.args)


@dataclass(frozen=True)
class LapSpan:
    """What the parser knows about a finished lap besides its samples."""
    end: int                           # samples[:end] are the lap itself, the rest was recorded after the line
    line_t: Optional[float] = None     # when the line was crossed, where the recording shows it better than `end` does
    from_line: bool = False            # the lap before it was seen crossing the line
    track_m: Optional[float] = None    # length of the layout, None when LMU does not say


@dataclass(frozen=True)
class Measurement:
    seconds: Optional[float] = None    # None: not a whole lap, `gap` says why
    first: int = 0                     # the lap begins at this sample (a grid before the line is not part of it)
    gap: str = ""
    more: Tuple = ()


def track_length(session) -> Optional[float]:
    try:
        metres = float(session.lap_dist)
    except (AttributeError, TypeError, ValueError):
        return None
    return metres if TRACK_MIN_M <= metres <= TRACK_MAX_M else None


def driven_metres(samples: Sequence) -> float:
    """The way by speed and time: the lap distance also moves when the car is put somewhere else."""
    return sum(0.5 * (max(a.speed, 0.0) + max(b.speed, 0.0)) * max(b.t - a.t, 0.0) for a, b in zip(samples, samples[1:]))


def start_speed(samples: Sequence) -> float:
    return median(s.speed for s in samples if s.t <= samples[0].t + START_SPEED_S)


def line_before(sample) -> float:
    """When the car crossed the line, seen from the first sample after it."""
    return sample.t - max(sample.lap_dist, 0.0) / sample.speed if sample.speed >= MOVING_MPS else sample.t


def _breaks(body: Sequence) -> Tuple[List[int], bool]:
    """(where the lap distance begins anew, whether the car was put somewhere else further on)."""
    drops, ahead = [], False
    for i in range(1, len(body)):
        step = body[i].lap_dist - body[i - 1].lap_dist
        if step < -RESET_DROP_M:
            drops.append(i)
        elif step > RESET_DROP_M and step > 2.0 * max(body[i].speed, body[i - 1].speed) * (body[i].t - body[i - 1].t):
            ahead = True
    return drops, ahead


def measure(samples: Sequence, span: LapSpan) -> Measurement:
    body = samples[:max(span.end, 0)]
    if len(body) < 3:
        return Measurement(gap=GAP_NO_DATA)
    length = span.track_m or max(s.lap_dist for s in body)
    drops, moved = _breaks(body)
    first = drops[-1] if drops else 0
    # A standing start: the grid lies before the line. Any other drop: the car was put back into the garage.
    moved = moved or any(body[i - 1].lap_dist < REACHED_SHARE * length for i in drops)
    lap = body[first:]
    if len(lap) < 3:
        return Measurement(gap=GAP_NO_DATA)
    driven = driven_metres(lap)
    short = Measurement(gap=GAP_GARAGE if moved else GAP_SHORT, more=() if moved else (f"{driven / 1000:.1f}", f"{length / 1000:.1f}"))
    if lap[-1].lap_dist < REACHED_SHARE * length:
        return short
    speed = start_speed(lap)
    from_line = span.from_line and first == 0
    near = RESET_DROP_M if from_line else max(START_AT_LINE_M, speed)
    if not (abs(lap[0].lap_dist) <= near and (speed >= MOVING_MPS or from_line)):
        return Measurement(gap=GAP_GARAGE if moved else GAP_NO_START)
    if driven < DRIVEN_SHARE * (length - lap[0].lap_dist) or driven < DRIVEN_MIN_M:
        return short
    line_t = span.line_t
    if line_t is None or line_t < lap[-1].t:
        # between the last sample of the lap and the first one after it
        after = samples[len(body)].t - lap[-1].t if len(samples) > len(body) else 0.0
        line_t = lap[-1].t + 0.5 * min(max(after, 0.0), LINE_GAP_MAX_S)
    lead = max(lap[0].lap_dist, 0.0) / speed if speed >= MOVING_MPS else 0.0
    seconds = line_t - lap[0].t + lead
    if not 0 < seconds <= MAX_SECONDS:
        return Measurement(gap=GAP_TOO_LONG if seconds > 0 else GAP_NO_DATA)
    return Measurement(seconds=round(seconds, 3), first=first)
