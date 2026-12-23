"""
lap_trace.py — the few figures of a lap that let the server compare it with OTHER laps (V1.0.9).

Computed at upload from the same read of the file as everything else and stored in
`laps.lap_stats["trace"]` (no column of its own, no migration): the background recomputation of
the figures (server/ops/figures_refresh.py) fills it in for the laps stored before. Never sent
to a browser (server/analysis/lap_insights.py `public_stats`).

  {"v": 1,
   "start_m", "end_m"   lap distance of the first sample / at the last sample of the lap itself
   "end_mps"            the speed there
   "seconds"            measured lap time from the line (LapClock.measured)
   "s1_m", "s2_m"       lap distance at the end of sector 1 and 2 (only with usable sector times):
                        the file has no sector channel, so the boundaries are LEARNED from laps
   "car"                {"rpm", "gear", "vmax", "hybrid"} what the car can be recognised by
   "mark0", "print"     the fingerprint: speed, steering and world position at every 100 m from
                        mark number mark0 on, packed}

How long did the lap take? (`lap_clock`)
----------------------------------------
The client's clock starts at the FIRST sample of the lap and the lap's own samples end where LMU
switched to the next lap number. Between the line and the first sample LMU still reported the old
lap distance (it refreshes it about 5 times a second), so the recording begins a few metres after
the line: that time is known (distance / speed) and added. What is known only roughly widens the
range instead of moving the value: the gap between the last sample of the lap and the first one
after the line, and a car standing on the grid before the clock starts. Samples after the line
("tail") do not count; a client may only call so many seconds "tail" (TAIL_TRUST_S), otherwise a
long tail would be a way to hide seconds.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

import numpy as np

from server.analysis.lap_insights import axis
from server.laps.sector_times import usable_sector_times

TRACE_VERSION = 1
MARK_STEP_M = 100.0
MARKS_MAX = 260                 # 26 km: longer than any layout
MARKS_MIN = 10
WINDOW_HALF_M = 20.0            # each mark stands for 20 m before to 20 m after it (_fingerprint)

# The client waits at most 30 polls for the lap distance to reset (0.5 s at 60 Hz, usually 0.1 to 0.2 s)
TAIL_TRUST_S = 0.6
LINE_GAP_MAX_S = 1.0            # a longer gap at the line is not explained by a missed poll
MOVING_MPS = 5.0
STANDING_MPS = 1.0
START_SPEED_S = 0.3
RPM_PERCENTILE = 99.5           # one over-rev on a downshift is not the engine's limit
GEAR_MIN_S = 0.5

COLUMNS: tuple = ("t", "lap_dist", "speed", "steering", "rpm", "gear", "pos_x", "pos_z", "electric_motor_torque")

_PRINT = np.dtype([("v", "<i2"), ("steer", "<i2"), ("x", "<i4"), ("z", "<i4"), ("head", "<i2")])


@dataclass(frozen=True)
class LapClock:
    measured: float             # seconds from the line to the lap's last sample
    shortest: float
    longest: float
    end: int                    # rows [0, end) are the lap itself
    lead: float = 0.0           # seconds from the line to the first sample

    def difference(self, lap_time: float) -> float:
        """Measured minus reported time, 0 inside the range the recording leaves open.
        Positive: the telemetry is longer than the reported time."""
        if lap_time < self.shortest:
            return self.shortest - lap_time
        if lap_time > self.longest:
            return self.longest - lap_time
        return 0.0


def _hidden_seconds(t: np.ndarray, lap_dist: np.ndarray, end: int) -> float:
    """How much longer than TAIL_TRUST_S the samples after the lap's end run. Samples behind a reset of the
    lap distance are the next lap for certain, whatever their number."""
    if end >= len(t):
        return 0.0
    span = float(np.nanmax(lap_dist[:end])) if np.isfinite(lap_dist[:end]).any() else 0.0
    with np.errstate(invalid="ignore"):
        after = t[end:][lap_dist[end:] > 0.5 * span]
    after = after[np.isfinite(after)]
    return max(float(after[-1] - t[end - 1]) - TAIL_TRUST_S, 0.0) if after.size else 0.0


def lap_clock(columns: Dict[str, np.ndarray], tail: int = 0) -> Optional[LapClock]:
    """None when the file cannot say how long the lap took (then nothing is concluded)."""
    t, d = columns.get("t"), columns.get("lap_dist")
    if t is None or d is None or len(t) != len(d) or len(t) < 3:
        return None
    t, d = np.asarray(t, dtype=float), np.asarray(d, dtype=float)
    end = max(len(t) - max(int(tail or 0), 0), 0)
    if end < 3 or not (np.isfinite(t[0]) and np.isfinite(t[end - 1])):
        return None
    seconds = float(t[end - 1] - t[0])
    if seconds <= 0:
        return None
    lead = standing = 0.0
    speed = columns.get("speed")
    if speed is not None and len(speed) == len(t):
        v = np.asarray(speed, dtype=float)[:end]
        first = v[t[:end] <= t[0] + START_SPEED_S]
        first = first[np.isfinite(first)]
        start_speed = float(np.median(first)) if first.size else 0.0
        if start_speed >= MOVING_MPS and np.isfinite(d[0]) and d[0] > 0:
            lead = float(d[0]) / start_speed
        elif start_speed < STANDING_MPS:
            moving = np.flatnonzero(v >= STANDING_MPS)
            standing = float(t[moving[0]] - t[0]) if moving.size else 0.0
    after = float(t[end] - t[end - 1]) if end < len(t) and np.isfinite(t[end]) else 0.0
    measured = seconds + lead + _hidden_seconds(t, d, end)
    return LapClock(measured, measured - standing, measured + min(max(after, 0.0), LINE_GAP_MAX_S), end, lead)


@dataclass
class LapTrace:
    stored: dict                # what goes into laps.lap_stats["trace"]
    clock: LapClock
    dist: np.ndarray            # the lap's distance axis ...
    since_line: np.ndarray      # ... and the seconds since the line at each of its points

    def seconds_at(self, metres: float) -> Optional[float]:
        if not self.dist[0] <= metres <= self.dist[-1]:
            return None
        return float(np.interp(metres, self.dist, self.since_line))


def _car(columns: Dict[str, np.ndarray], t: np.ndarray, end: int) -> dict:
    out: dict = {}

    def col(name):
        values = columns.get(name)
        if values is None:
            return None
        values = np.asarray(values, dtype=float)[:end]
        values = values[np.isfinite(values)]
        return values if values.size else None

    rpm, speed, gear, motor = col("rpm"), col("speed"), col("gear"), col("electric_motor_torque")
    if rpm is not None and rpm.max() > 0:
        out["rpm"] = int(round(float(np.percentile(rpm, RPM_PERCENTILE))))
    if speed is not None:
        out["vmax"] = round(float(np.percentile(speed, RPM_PERCENTILE)), 1)
    if gear is not None:
        per_sample = float(t[end - 1] - t[0]) / max(end - 1, 1)
        used, counts = np.unique(np.round(gear).astype(int), return_counts=True)
        used = used[(counts * per_sample >= GEAR_MIN_S) & (used > 0)]
        if used.size:
            out["gear"] = int(used[-1])
    if motor is not None:
        out["hybrid"] = bool(np.abs(motor).max() > 1.0)
    return out


def _fingerprint(dist: np.ndarray, keep: np.ndarray, columns: Dict[str, np.ndarray], end: int) -> Optional[Tuple[int, np.ndarray]]:
    """(number of the first mark, the lap at every MARK_STEP_M metres), or None without world
    positions (or when they do not move)."""
    def col(name):
        values = columns.get(name)
        return None if values is None else np.asarray(values, dtype=float)[:end][keep]

    speed, steer, x, z = col("speed"), col("steering"), col("pos_x"), col("pos_z")
    if any(c is None for c in (speed, steer, x, z)):
        return None
    ok = np.isfinite(speed) & np.isfinite(steer) & np.isfinite(x) & np.isfinite(z)
    marks = np.arange(1, MARKS_MAX + 1) * MARK_STEP_M
    marks = marks[(marks > dist[0] + WINDOW_HALF_M) & (marks < dist[-1] - WINDOW_HALF_M)]
    if ok.sum() < MARKS_MIN or marks.size < MARKS_MIN:
        return None
    if max(float(np.ptp(x[ok])), float(np.ptp(z[ok]))) < 2 * MARK_STEP_M:
        return None
    dd = dist[ok]

    def around(values: np.ndarray) -> np.ndarray:
        """Mean over the stretch around each mark: noise added sample by sample averages out,
        a line or a speed that really differs does not."""
        area = np.concatenate(([0.0], np.cumsum(0.5 * (values[1:] + values[:-1]) * np.diff(dd))))
        return (np.interp(marks + WINDOW_HALF_M, dd, area) - np.interp(marks - WINDOW_HALF_M, dd, area)) / (2 * WINDOW_HALF_M)

    xx, zz = x[ok], z[ok]
    dx = np.interp(marks + WINDOW_HALF_M, dd, xx) - np.interp(marks - WINDOW_HALF_M, dd, xx)
    dz = np.interp(marks + WINDOW_HALF_M, dd, zz) - np.interp(marks - WINDOW_HALF_M, dd, zz)
    out = np.zeros(marks.size, dtype=_PRINT)
    limit = 2_000_000_000
    out["v"] = np.clip(np.round(around(speed[ok]) * 100.0), -32000, 32000)
    out["steer"] = np.clip(np.round(around(steer[ok]) * 1e4), -32000, 32000)
    # the position relative to the first sample keeps the sums small, the offset goes back on
    out["x"] = np.clip(np.round((around(xx - xx[0]) + xx[0]) * 100.0), -limit, limit)
    out["z"] = np.clip(np.round((around(zz - zz[0]) + zz[0]) * 100.0), -limit, limit)
    out["head"] = np.round(np.arctan2(dx, dz) * 1e4)
    return int(round(marks[0] / MARK_STEP_M)), out


def unpack(stored) -> Optional[Tuple[int, np.ndarray]]:
    """The fingerprint (first mark, points) of a stored trace, None when it has none or it is not readable."""
    text = stored.get("print") if isinstance(stored, dict) and stored.get("v") == TRACE_VERSION else None
    first = stored.get("mark0") if isinstance(text, str) else None
    if not isinstance(first, int) or isinstance(first, bool) or first < 1:
        return None
    try:
        return first, np.frombuffer(base64.b64decode(text, validate=True), dtype=_PRINT)
    except ValueError:
        return None


def compute(columns: Dict[str, np.ndarray], *, tail: int = 0, sector_times: Optional[Sequence[float]] = None) -> Optional[LapTrace]:
    clock = lap_clock(columns, tail)
    speed = columns.get("speed")
    if clock is None or speed is None:
        return None
    end = clock.end
    t = np.asarray(columns["t"], dtype=float)[:end]
    keep, dist = axis(np.asarray(columns["lap_dist"], dtype=float)[:end], t, np.asarray(speed, dtype=float)[:end])
    if len(dist) < 10:
        return None
    since_line = t[keep] - t[0] + clock.lead
    last = np.asarray(speed, dtype=float)[:end][keep][-1]
    stored: dict = {"v": TRACE_VERSION, "start_m": round(float(dist[0]), 1), "end_m": round(float(dist[-1]), 1),
                    "end_mps": round(float(last), 1) if np.isfinite(last) else 0.0, "seconds": round(clock.measured, 3)}
    trace = LapTrace(stored, clock, dist, since_line)
    sectors = usable_sector_times(sector_times)
    if sectors:
        for key, at in (("s1_m", sectors[0]), ("s2_m", sectors[0] + sectors[1])):
            if since_line[0] <= at <= since_line[-1]:
                stored[key] = round(float(np.interp(at, since_line, dist)), 1)
    car = _car(columns, t, end)
    if car:
        stored["car"] = car
    points = _fingerprint(dist, keep, columns, end)
    if points is not None:
        stored["mark0"] = points[0]
        stored["print"] = base64.b64encode(points[1].tobytes()).decode("ascii")
    return trace
