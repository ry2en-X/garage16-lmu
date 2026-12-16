"""Helpers for the V1.0.6 WP-6 tests: laps with a wheel that locks at a given moment, laps inserted straight
into the database, a driver."""
from __future__ import annotations

import itertools
from typing import Optional

import numpy as np

from tests.helpers.synthetic_lap import make_lap

_hash = itertools.count(1)


def slip_lap(seed: int = 0, lock_at: Optional[float] = None, wheel: str = "fl", with_slip: bool = True):
    """A 90 s lap that brakes for its corners. With `with_slip` the wheels carry rotation (a free-rolling tyre of
    0.34 m radius); `lock_at` (seconds) makes `wheel` turn 50 % slower than the ground for 0.6 s while braking.
    `seed` makes the file (and its hash) different."""
    df = make_lap(lap_time=90.0, seed=seed)
    if not with_slip:
        return df
    t = df["t"].to_numpy(float)
    v = df["speed"].to_numpy(float)
    decel = np.clip(-np.gradient(v, t), 0, None)
    radius = 0.34
    for w in ("fl", "fr", "rl", "rr"):
        df[f"long_ground_vel_{w}"] = v.astype(np.float32)
        df[f"rotation_{w}"] = (v / radius).astype(np.float32)
    df["brake"] = np.clip(decel / 8.0, 0, 1)
    if lock_at is not None:
        i0 = int(np.argmin(np.abs(t - lock_at)))
        i1 = i0 + 20
        df.loc[i0:i1, f"rotation_{wheel}"] = (v[i0:i1 + 1] * 0.5 / radius).astype(np.float32)
        df.loc[i0:i1, "brake"] = 0.8
    return df


def lock_distance(df, lock_at: float) -> float:
    t = df["t"].to_numpy(float)
    return float(df["lap_dist"].iloc[int(np.argmin(np.abs(t - lock_at)))])


def add_driver(db, name: str = "Rig"):
    from server.core.models import Driver

    n = next(_hash)
    driver = Driver(display_name=f"{name} {n}", token_hash=f"th{n}", client_secret=f"cs{n}")
    db.add(driver)
    db.flush()
    return driver


def add_lap(db, driver_id: int, **kw):
    """One lap row straight into the database (no file): the fields a query needs."""
    from server.core.models import Lap

    n = next(_hash)
    fields = dict(driver_id=driver_id, track_name="Le Mans", car_name="499P #1", car_model="499P", car_class="Hypercar",
                  session_type=10, lap_number=n, lap_time=200.0 + n * 0.001, sector_times=[1.0, 1.0, 1.0],
                  is_valid=True, client_claimed_valid=True, started_at=0.0, recorded_at=1_700_000_000 + n,
                  telemetry_hash=f"h{n:032d}", telemetry_path=f"/nonexistent/{n}.parquet")
    fields.update(kw)
    lap = Lap(**fields)
    db.add(lap)
    db.flush()
    return lap
