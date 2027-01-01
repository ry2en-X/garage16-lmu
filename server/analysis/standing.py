"""
standing.py — V1.2.1.1: stretches the client recorded with one sample a second because the car stood.

From client 1.2.1.1 on a car that has not moved for 10 seconds is recorded once a second instead of 60 times
(client/telemetry/standby.py). Such a step is no gap in the recording: the car stands at both ends of it, at the same
spot, and nothing happened in between. Everything that weighs samples by time, or looks for gaps, asks here.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

STANDING_MPS = 0.5        # the client thins out below 0.3
SAME_SPOT_M = 1.0
LONGEST_STEP_S = 1.5      # the client keeps a sample every second; longer than this is a real gap


def standing_steps(t: np.ndarray, speed: Optional[np.ndarray], lap_dist: Optional[np.ndarray] = None) -> np.ndarray:
    """For each step between two samples (len(t) - 1): it is the car standing still, not missing samples."""
    steps = max(len(t) - 1, 0)
    if speed is None or steps == 0:
        return np.zeros(steps, dtype=bool)
    with np.errstate(invalid="ignore"):
        still = np.abs(np.asarray(speed, dtype=float)) < STANDING_MPS          # NaN: not known, so no
        found = still[:-1] & still[1:] & (np.diff(t) <= LONGEST_STEP_S)
        if lap_dist is not None:
            found &= np.abs(np.diff(np.asarray(lap_dist, dtype=float))) <= SAME_SPOT_M
    return found


def time_weights(t: np.ndarray, speed: Optional[np.ndarray] = None, lap_dist: Optional[np.ndarray] = None,
                 *, shortest: float = 0.0, lone: float = 0.0) -> np.ndarray:
    """Seconds each sample stands for. A gap counts as 5 typical steps at most; a car that stands, as long as it stood.
    `lone`: the typical step when the time does not advance at all."""
    if len(t) < 2:
        return np.ones(len(t))
    dt = np.diff(t)
    stands = standing_steps(t, speed, lap_dist)
    usual = dt[(dt > 0) & ~stands]
    if not usual.size:
        usual = dt[dt > 0]
    typical = float(np.median(usual)) if usual.size else lone
    return np.append(np.where(stands, np.clip(dt, 0.0, None), np.clip(dt, 0.0, max(typical * 5.0, shortest))), typical)
