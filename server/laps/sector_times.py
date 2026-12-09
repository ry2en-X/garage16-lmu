"""Sector times as stored: a list of three numbers, a missing one is None (V1.0.5).

LMU writes the sector times late; a client that finds them unusable sends 0 for them ([S1, 0, 0]).
0 is not a time: it is stored as None so nothing can show, compare or rank it as 0.000.
"""
from __future__ import annotations

from typing import List, Optional, Sequence


def clean_sector_times(sector_times: Optional[Sequence]) -> List[Optional[float]]:
    """Every entry that is not a number > 0 becomes None; the others are kept as floats."""
    out: List[Optional[float]] = []
    for value in sector_times or []:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
            out.append(None)
        else:
            out.append(float(value))
    return out


def usable_sector_times(sector_times) -> Optional[List[float]]:
    """The three sector times when all of them are numbers > 0, else None."""
    if isinstance(sector_times, (list, tuple)) and len(sector_times) == 3 and all(
            isinstance(s, (int, float)) and not isinstance(s, bool) and s > 0 for s in sector_times):
        return [float(s) for s in sector_times]
    return None
