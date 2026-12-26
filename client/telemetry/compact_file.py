"""compact_file.py — the lap file, format 2 (V1.2): the same lap in 0.5 MB instead of 2.5 MB (13 real laps).

What stays as it was: one row per sample, and everything that changes fast (position, speed, inputs, forces, suspension …) with
every sample (time and distance as float64). What is different:

  * channels nothing reads are not written (NOT_WRITTEN); what can be worked out of others is not written either (the mean tread
    temperature, the third springs): the server does that (server/analysis/lap_file.py)
  * temperatures, pressures, wear, fuel and charge change slowly. A value is only written where the straight line between its
    neighbours would be off by more than TOLERANCE; the rows between are null, and the server draws the line. An outlier or a
    refill is therefore always in the file — a fixed "every 2 seconds" was up to 43 °C off
  * per-wheel values are plain columns, no lists
  * the fast channels are whole multiples of a STEP (1 mm, 0.001 m/s, 1 N ...), stored as integers: most of the file was
    digits far below what LMU's values mean or a page shows. Every sample stays; none is off by more than half a step.
    The steps are named in the file (STEPS_KEY), the server multiplies them back

The client writes it only for a server that says it can read it (/health: telemetry_format). Laps recorded before stay as they are."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

FORMAT = 2
FORMAT_KEY = b"garage16.format"
STEPS_KEY = b"garage16.steps"                                         # {column: step}; the column holds value / step as int32
WHEELS = ("fl", "fr", "rl", "rr")
LISTS = {"tire_pressures": "tire_pressure", "brake_temps": "brake_temp"}
MEAN_OF_TREAD = "tire_temps_outer"                                   # = (temp_l + temp_c + temp_r) / 3
NOT_WRITTEN = re.compile(
    r"^(throttle_filtered|brake_filtered|steering_filtered|clutch_filtered|vel_[xyz]|accel_y|ang_vel_[xz]|ang_accel_.|clutch_rpm|"
    r"electric_motor_(rpm|temp|state)|electric_water_temp|state_of_charge|\w+_max|lift_and_coast_progress|speed_limiter_active|ori_..|"
    r"(lat|long)_patch_vel_..|vert_tire_deflection_..|toe_..|flat_..|detached_..|(front|rear)_3rd_deflection)$")
# the largest error of the line between two written values, in the channel's own unit
TOLERANCE = (
    (re.compile(r"^temp_[lcr]_"), 0.5), (re.compile(r"^brake_temp_"), 2.0), (re.compile(r"^(carcass|inner_temp|engine_(oil|water)_temp)"), 0.1),
    (re.compile(r"^tire_pressure_"), 0.2), (re.compile(r"^wear"), 1e-4), (re.compile(r"^fuel$"), 0.01),
    (re.compile(r"^(virtual_energy|battery_charge_fraction)$"), 5e-4), (re.compile(r"^regen$"), 1.0))
AT_LEAST_EVERY = 120                                                 # rows, about 2 s
# in the channel's own unit (client/telemetry/channels.py). Measured on 13 real laps: the delta changes by at most 0.001 ms. Five
# times coarser saves another 0.1 MB, but moved a turn-in point by 8 m. The suspension is finer: the damper speed is its derivative
STEPS = (
    (re.compile(r"^pos_[xyz]$|^speed$|_ground_vel_|^time_gap_"), 0.001),
    (re.compile(r"^(steering|brake|throttle|delta_best|path_lateral|track_edge)$|^(brake_pressure|grip_fract)_|^ang_vel_"), 1e-4),
    (re.compile(r"^(rpm|engine_torque|electric_motor_torque)$"), 0.1), (re.compile(r"^steering_shaft_torque$"), 0.02),
    (re.compile(r"^(accel_|rotation_)"), 0.005), (re.compile(r"ride_height|^camber_"), 1e-5), (re.compile(r"^susp_deflection_"), 2e-6),
    (re.compile(r"^(susp_force|lat_force|long_force|tire_load)_"), 1.0), (re.compile(r"^turbo_boost_pressure$"), 10.0),
    (re.compile(r"^(tire_pressure|tire_temp_mean|temp_[lcr]|brake_temp|carcass_temp|inner_temp)_|^engine_(oil|water)_temp$"), 0.01))
LARGEST = 2 ** 31 - 1
ZSTD_LEVEL = 9


def tolerance_of(name: str) -> float:
    return next((limit for pattern, limit in TOLERANCE if pattern.search(name)), 0.0)


def step_of(name: str) -> float:
    return next((step for pattern, step in STEPS if pattern.search(name)), 0.0)


def written_rows(t: np.ndarray, values: np.ndarray, tolerance: float) -> np.ndarray:
    """True for the rows to keep: as few as it takes for the line between them to stay within `tolerance` everywhere."""
    n = len(t)
    keep = np.zeros(n, dtype=bool)
    keep[::AT_LEAST_EVERY] = True
    keep[0] = keep[-1] = True
    rows = np.arange(n)
    while True:
        known = np.flatnonzero(keep)
        error = np.abs(np.interp(t, t[known], values[known]) - values)
        if not np.any(error > tolerance):
            return keep
        part = np.searchsorted(known, rows, side="right")
        order = np.lexsort((-error, part))                           # the worst row of every stretch between two known ones
        worst = order[np.r_[True, np.diff(part[order]) != 0]]
        keep[worst[error[worst] > tolerance]] = True


def table_of(df: pd.DataFrame) -> pa.Table:
    """The lap as recorded (recorder._build_dataframe) as a table of format 2."""
    t = df["t"].to_numpy(dtype=float)
    can_thin = len(t) > 2 and bool(np.all(np.isfinite(t)) and np.all(np.diff(t) > 0))
    flat: Dict[str, np.ndarray] = {}
    for name in df.columns:
        if NOT_WRITTEN.match(name) or (name == MEAN_OF_TREAD and "temp_l_fl" in df.columns):
            continue
        if name in LISTS or name == MEAN_OF_TREAD:
            wheels = np.asarray(df[name].tolist(), dtype=float)
            prefix = LISTS.get(name, "tire_temp_mean")
            flat.update({f"{prefix}_{wheel}": wheels[:, index] for index, wheel in enumerate(WHEELS)})
        else:
            flat[name] = df[name].to_numpy()
    columns, steps = {}, {}
    for name, values in flat.items():
        if values.dtype.kind != "f":
            columns[name] = pa.array(values)
            continue
        kind = np.float64 if name in ("t", "lap_dist") else np.float32
        small, limit, mask = values.astype(kind), tolerance_of(name), None
        if limit and can_thin and np.all(np.isfinite(values)):
            mask = ~written_rows(t, small.astype(float), limit)
        step = step_of(name)
        if step and np.all(np.isfinite(values)):                     # a value LMU did not give stays NaN: no integer can say that
            whole = np.round(values.astype(float) / step)
            if not len(whole) or np.max(np.abs(whole)) <= LARGEST:
                columns[name], steps[name] = pa.array(whole.astype(np.int32), mask=mask), step
                continue
        columns[name] = pa.array(small, mask=mask)
    return pa.table(columns).replace_schema_metadata({FORMAT_KEY: str(FORMAT).encode(), STEPS_KEY: json.dumps(steps).encode()})


def write(df: pd.DataFrame, path: Path) -> list:
    """Writes it; the names of the columns in the file."""
    table = table_of(df)
    encoding = {name: "BYTE_STREAM_SPLIT" for name in table.column_names if pa.types.is_floating(table[name].type)}
    encoding.update({name: "DELTA_BINARY_PACKED" for name in json.loads(table.schema.metadata[STEPS_KEY])})
    pq.write_table(table, path, compression="zstd", compression_level=ZSTD_LEVEL, use_dictionary=False, write_statistics=False,
                   column_encoding=encoding or None)
    return table.column_names
