"""
Laps as a driver really drives them, for the rules that compare laps with each other
(server/laps/lap_compare.py): world positions along a layout, a driver with an own line and pace,
and small differences from lap to lap. Everything is a MODEL (no recorded LMU lap is in the
repository); `spread` says how consistent the driver is:

  1.0   a good sim racer: the line varies by about 0.35 m, corner speeds by about 0.8 %,
        braking points by a few metres
  0.3   far more consistent than people are: about 10 cm, 0.25 %, one metre

Recorded like the client does (client/telemetry/parser.py): physics frames at 50 Hz, polls at 60 Hz,
the lap distance from the scoring block at 5 Hz. The first sample is the one where LMU reset the
lap distance (up to 0.2 s after the line), and the samples after the line that still carry the old
distance are the tail.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import List

import numpy as np
import pandas as pd

from tests.helpers.lapfile import signal_columns

G = 9.80665
DS = 1.0


@dataclass(frozen=True)
class Car:
    key: str
    lat_g: float
    accel: float
    decel: float
    vmax: float
    rpm_max: float
    gears: int
    tank: float
    hybrid: bool


HYPERCAR = Car("499P", 3.0, 7.0, 26.0, 92.0, 8200.0, 7, 90.0, True)
GT3 = Car("296 LMGT3", 1.9, 4.5, 16.0, 76.0, 7600.0, 6, 104.0, False)

# (length m, radius m: >0 left, <0 right, None straight)
LAYOUTS = {
    "Short GP": ((620, None), (150, -70.0), (300, None), (110, 45.0), (420, None), (90, -28.0), (260, None),
                 (210, 120.0), (380, None), (130, -55.0), (500, None), (170, -90.0), (330, None)),
    "Long GP": ((900, None), (160, -80.0), (700, None), (130, 50.0), (110, -45.0), (1000, None), (240, 150.0), (450, None),
                (95, -30.0), (650, None), (300, 210.0), (520, None), (140, -65.0), (700, None), (180, 100.0), (725, None)),
    "Endurance": ((1100, None), (120, -90.0), (60, 70.0), (900, None), (180, -110.0), (2000, None), (60, -50.0), (60, 45.0),
                  (1800, None), (60, 50.0), (60, -45.0), (1700, None), (110, -45.0), (1900, None), (100, -60.0), (90, 70.0),
                  (1300, None), (260, 180.0), (240, -170.0), (900, None), (60, 40.0), (60, -40.0), (380, None)),
}


@lru_cache(maxsize=None)
def layout(name: str):
    """(s, radius, sign, x, z, heading) every DS metres along the centre line."""
    parts = LAYOUTS[name]
    s = np.arange(0.0, sum(p[0] for p in parts), DS)
    bounds = np.cumsum([0.0] + [p[0] for p in parts])
    idx = np.clip(np.searchsorted(bounds, s, side="right") - 1, 0, len(parts) - 1)
    kappa = np.array([1.0 / parts[i][1] if parts[i][1] else 0.0 for i in idx])
    width = 30
    kappa = np.convolve(np.pad(kappa, width, mode="wrap"), np.ones(width) / width, mode="same")[width:-width]
    heading = 0.4 - np.cumsum(kappa) * DS
    return s, kappa, 1200.0 + np.cumsum(np.sin(heading)) * DS, -800.0 + np.cumsum(np.cos(heading)) * DS, heading


def length_of(track: str) -> float:
    return float(sum(p[0] for p in LAYOUTS[track]))


def _wander(rng, n: int, metres: float, sd: float) -> np.ndarray:
    """Smooth random variation along the lap: independent about every `metres`, standard deviation sd."""
    knots = max(int(n * DS / metres), 4)
    values = rng.normal(0.0, 1.0, knots)
    values[-1] = values[0]
    out = np.interp(np.linspace(0, knots - 1, n), np.arange(knots), values)
    return out / max(out.std(), 1e-9) * sd


@dataclass
class DrivenLap:
    df: pd.DataFrame
    lap_time: float
    sectors: List[float]
    tail_samples: int
    track: str
    car: Car

    def meta(self) -> dict:
        """The upload's metadata of this lap (tests/helpers/v093.py upload_df)."""
        return {"track": self.track, "car_model": self.car.key, "car_name": f"{self.car.key} #1", "lap_time": self.lap_time,
                "sector_times": self.sectors, "tail_samples": self.tail_samples,
                "lap_context": {"fuel_capacity_l": self.car.tank}}


def drive(track: str = "Short GP", car: Car = HYPERCAR, driver: int = 1, lap: int = 1, *, spread: float = 1.0, pace: float = 1.0,
          poll_hz: float = 60.0) -> DrivenLap:
    s, kappa, cx, cz, heading = layout(track)
    n = len(s)
    own = np.random.default_rng(1000 + driver)
    rng = np.random.default_rng([driver, lap, 77])
    # the line: the driver's own habit plus what differs from lap to lap
    corner = np.clip(np.abs(kappa) * 80.0, 0.0, 1.0)
    offset = 3.0 * np.sign(kappa) * corner + _wander(own, n, 120.0, 0.6) + _wander(rng, n, 90.0, 0.35 * spread)
    radius = 1.0 / np.maximum(np.abs(kappa), 1e-5)
    grip = 1.0 + _wander(own, n, 200.0, 0.012) + _wander(rng, n, 150.0, 0.016 * spread)
    limit = np.minimum(np.sqrt(car.lat_g * G * radius * grip * pace ** 2), car.vmax * (1 + own.normal(0, 0.002) + rng.normal(0, 0.0015 * spread)))
    accel = car.accel * pace ** 2 * (1.0 + _wander(own, n, 400.0, 0.01) + _wander(rng, n, 300.0, 0.015 * spread))
    decel = car.decel * pace ** 2 * (1.0 + _wander(own, n, 400.0, 0.03) + _wander(rng, n, 300.0, 0.04 * spread))
    v = np.concatenate((limit, limit))
    for i in range(1, 2 * n):                                       # twice round: a flying lap
        v[i] = min(v[i], np.sqrt(v[i - 1] ** 2 + 2 * accel[i % n] * (1 - (v[i - 1] / (car.vmax * 1.12)) ** 2) * DS))
    for i in range(2 * n - 2, -1, -1):
        v[i] = min(v[i], np.sqrt(v[i + 1] ** 2 + 2 * decel[i % n] * DS))
    v = np.concatenate((v[n:], v[n:n + 200]))                       # the lap and the first metres of the next
    far = np.arange(len(v)) * DS
    t = np.concatenate(([0.0], np.cumsum(DS / (0.5 * (v[1:] + v[:-1])))))
    lap_time = float(np.interp(length_of(track), far, t))

    phase, reset = rng.uniform(0, 1), rng.uniform(0.0, 0.2)         # when LMU refreshed the distance after the line
    frames = np.arange(int((reset - 0.0) * 50) / 50.0 + phase / 50.0, lap_time + rng.uniform(0.02, 0.2), 1 / 50.0)
    score_at = frames[0] + np.floor((frames - frames[0]) / 0.2 + 1e-9) * 0.2
    lap_dist = np.interp(np.where(score_at <= lap_time, score_at, lap_time - 0.05), t, far)
    polls = np.arange(frames[0], frames[-1] + 1e-9, 1.0 / poll_hz)
    row = np.clip(np.searchsorted(frames, polls, side="right") - 1, 0, len(frames) - 1)
    ft = frames[row]
    at = np.interp(ft, t, far)
    lap_s = np.mod(at, n * DS)
    speed = np.interp(at, far, v)
    off = np.interp(lap_s, s, offset)
    head = np.interp(lap_s, s, heading)
    steering = np.clip(-np.interp(lap_s, s, kappa + np.gradient(np.gradient(offset))) * 12.0 + rng.normal(0, 0.002, len(row)), -1, 1)
    along = np.gradient(v, far) * v
    a = np.interp(at, far, along)
    gear = np.clip(np.ceil(speed / car.vmax * car.gears * 0.999), 1, car.gears)
    rpm = car.rpm_max * np.clip(speed / (car.vmax * gear / car.gears), 0.45, 1.0)
    rows = len(row)
    df = pd.DataFrame({
        "t": ft - ft[0], "lap_dist": lap_dist[row], "speed": speed, "throttle": np.clip(0.5 + a / car.accel, 0, 1),
        "brake": np.clip(-a / car.decel, 0, 1), "clutch": np.zeros(rows), "steering": steering, "gear": gear, "rpm": rpm,
        "fuel": np.linspace(60.0, 57.0, rows),
        "pos_x": np.interp(lap_s, s, cx) + off * -np.cos(head), "pos_y": np.zeros(rows),
        "pos_z": np.interp(lap_s, s, cz) + off * np.sin(head),
        "electric_motor_torque": (np.clip(a, -8, 8) * 20.0 if car.hybrid else np.zeros(rows)).astype(np.float32),
        **signal_columns(rows),
    })
    cuts = [float(np.interp(length_of(track) * f, far, t)) for f in (0.31, 0.68)]
    return DrivenLap(df, round(lap_time, 4), [round(cuts[0], 4), round(cuts[1] - cuts[0], 4), round(lap_time - cuts[1], 4)],
                     int((ft > lap_time).sum()), track, car)


def drive_session(count: int, **kw) -> List[DrivenLap]:
    return [drive(lap=i + 1, **kw) for i in range(count)]
