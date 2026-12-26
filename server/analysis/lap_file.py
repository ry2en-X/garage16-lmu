"""server/analysis/lap_file.py — reading the client's lap file, format 2 (client/telemetry/compact_file.py, V1.2).

Three things a reader of format 1 did not have to do: multiply the columns stored as whole steps (STEPS_KEY), draw the line between the written values of the slow channels (null = "on
the line between its neighbours", never "missing"), and work out what the client leaves out because it follows from others.
Files of format 1 are read exactly as before."""

from __future__ import annotations

import json
import math
from typing import Dict, Optional, Tuple

import numpy as np

NEWEST = 2                                   # said in /health: what clients may send
FORMAT_KEY = b"garage16.format"
STEPS_KEY = b"garage16.steps"                # {column: step}: the column holds value / step as an integer
WHEELS = ("fl", "fr", "rl", "rr")
# name -> (the columns it is the mean of)
WORKED_OUT: Dict[str, Tuple[str, ...]] = {
    "front_3rd_deflection": ("susp_deflection_fl", "susp_deflection_fr"),
    "rear_3rd_deflection": ("susp_deflection_rl", "susp_deflection_rr"),
    **{f"tire_temp_mean_{wheel}": tuple(f"temp_{part}_{wheel}" for part in "lcr") for wheel in WHEELS},
}


def format_of(parquet) -> int:
    value = (parquet.schema_arrow.metadata or {}).get(FORMAT_KEY)
    try:
        return int(value) if value is not None else 1
    except ValueError:
        return 1


def steps_of(parquet) -> Dict[str, float]:
    """Raises ValueError when the file says something else than {column: positive number}: guessing a step would show wrong values."""
    text = (parquet.schema_arrow.metadata or {}).get(STEPS_KEY)
    if text is None or format_of(parquet) < 2:
        return {}
    steps = json.loads(text)
    if not isinstance(steps, dict) or not all(
            isinstance(step, (int, float)) and not isinstance(step, bool) and math.isfinite(step) and 0 < step <= 1000 for step in steps.values()):
        raise ValueError("the steps of the columns are not readable")
    return steps


def worked_out(names: set) -> set:
    """What a file of format 2 with these columns offers besides them."""
    return {name for name, needs in WORKED_OUT.items() if name not in names and names.issuperset(needs)}


def filled(values: np.ndarray, missing: np.ndarray, t: Optional[np.ndarray]) -> np.ndarray:
    """The rows between two written values, on the line between them. Without a usable time they stay NaN."""
    known = ~missing
    if t is None or not missing.any() or known.sum() < 2 or not np.all(np.isfinite(t)) or np.any(np.diff(t) < 0):
        return values
    return np.where(missing, np.interp(t, t[known], values[known]), values)
