"""The setup-relevant figures of one lap or a stint, from the FULL recording (V1.0.4).

The channel table of lap_telemetry is resampled on a distance grid — fine for "where", too coarse for
what a setup is judged by: damper velocities, the lowest ride height, a short lock-up, tyre
temperatures in the corners. These figures are computed here from every sample (50 Hz), weighted by
time, over all laps given (a stint: up to 20 laps of one track and car), so they arrive small and
complete. Only data — no advice: the assistant reads them.

Conventions (as on the website):
  * temperatures °C, pressures kPa, ride height / travel mm, damper velocity mm/s (bump = +),
    slip angles ° (absolute values here), loads N, speeds km/h;
  * "on track" = speed above ON_TRACK_KMH (pit lane and standing still are left out);
  * corner phases: entry = braking zone start → 25 m before the apex, mid = apex ± 25 m,
    exit = 25 m after the apex → half the braking zone's length further;
  * balance = mean |slip angle| front − rear (°): positive = the front slides more (understeer
    tendency), negative = the rear slides more (oversteer tendency). A model-free indicator, not a verdict.

Nothing here knows the car's setup values (spring rates, wing, set camber, cold pressures): LMU does not
put them in the shared memory. The settings it does report (brake bias, anti-roll bars, TC, ABS,
engine map) are listed as driven.
"""

from __future__ import annotations

import threading
from typing import Dict, List, Optional, Sequence

import numpy as np
import pyarrow.parquet as pq
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from server.analysis.corners import _find_corners, _finite_interp
from server.analysis.distribution import _weighted_quantiles, sample_weights, wheel_events
from server.analysis.lap_access import _open_lap
from server.analysis.telemetry_analysis import AnalysisError, channel_values, load_lap
from server.analysis.telemetry_channels import CATALOG
from server.core.models import Driver
from server.laps.official import is_official

POS = ("fl", "fr", "rl", "rr")
MAX_LAPS = 20
ON_TRACK_KMH = 60.0
CORNER_LAT_G = 1.0             # "in corners" for tyre temperatures: |lateral G| above this
HIGH_SPEED_KMH = 200.0         # aero platform: ride height above this speed
LOW_SPEED_KMH = 120.0
PHASE_M = 25.0
DAMPER_EDGES = np.arange(-300.0, 301.0, 25.0)   # mm/s, 24 bins, the same for every wheel
DAMPER_KNEE = 25.0

TYRE_KEYS = [f"tire_temp_{z}_{p}" for p in POS for z in ("inner", "middle", "outer")] + \
    [f"tire_pressure_{p}" for p in POS] + [f"camber_{p}" for p in POS] + [f"tire_wear_{p}" for p in POS] + \
    [f"tire_load_{p}" for p in POS]
CHASSIS_KEYS = [f"ride_height_{p}" for p in POS] + ["ride_height_front", "ride_height_rear", "pitch_travel"] + \
    [f"susp_travel_{p}" for p in POS] + [f"damper_vel_{p}" for p in POS]
BALANCE_KEYS = [f"slip_angle_{p}" for p in POS] + ["lat_g", "long_g", "steering"]
BRAKE_KEYS = [f"brake_temp_{p}" for p in POS] + [f"slip_ratio_{p}" for p in POS]
SETTING_KEYS = ["brake_bias_rear", "arb_front", "arb_rear", "tc_level", "tc_slip", "tc_cut", "abs_level",
                "engine_map", "brake_migration", "regen"]
BASE_KEYS = ["speed", "throttle", "brake", "gear", "rpm", "engine_water_temp", "engine_oil_temp"]
ALL_KEYS = [k for k in dict.fromkeys(BASE_KEYS + TYRE_KEYS + CHASSIS_KEYS + BALANCE_KEYS + BRAKE_KEYS + SETTING_KEYS)
            if k in CATALOG]


def _r(value, digits: int = 1):
    if value is None:
        return None
    value = float(value)
    return round(value, digits) if np.isfinite(value) else None


MAX_SAMPLES = 800_000      # of all laps together; 20 long laps have about 700,000
WAIT_S = 20.0
_one_at_a_time = threading.BoundedSemaphore(1)


def _rows(paths) -> int:
    """How many samples the files have, from their footers."""
    total = 0
    for path in paths:
        try:
            total += pq.read_metadata(path).num_rows
        except Exception:  # noqa: BLE001 — an unreadable file is reported when it is opened
            continue
    return total


class _Pool:
    """Samples of every lap for one channel, with their time weights (and an optional mask)."""

    def __init__(self):
        self.values: Dict[str, List[np.ndarray]] = {}
        self.weights: Dict[str, List[np.ndarray]] = {}

    def add(self, key: str, values: Optional[np.ndarray], weights: np.ndarray, mask: np.ndarray) -> None:
        if values is None:
            return
        ok = mask & np.isfinite(values)
        if ok.any():
            # V1.1.2: kept until all laps are read, so in half the size; get() gives float64 again
            self.values.setdefault(key, []).append(values[ok].astype(np.float32))
            self.weights.setdefault(key, []).append(weights[ok].astype(np.float32))

    def get(self, key: str):
        if key not in self.values:
            return None, None
        return np.concatenate(self.values[key]).astype(float), np.concatenate(self.weights[key]).astype(float)

    def stats(self, key: str, digits: int = 1, quantiles=(0.05, 0.95), absolute: bool = False) -> Optional[dict]:
        v, w = self.get(key)
        if v is None or w.sum() <= 0:
            return None
        if absolute:
            v = np.abs(v)
        out = {"mean": _r(np.sum(v * w) / w.sum(), digits), "min": _r(v.min(), digits), "max": _r(v.max(), digits)}
        for q, value in zip(quantiles, _weighted_quantiles(v, w, quantiles)):
            out[f"p{int(round(q * 100))}"] = _r(value, digits)
        return out

    def mean(self, key: str, digits: int = 1) -> Optional[float]:
        v, w = self.get(key)
        return None if v is None or w.sum() <= 0 else _r(np.sum(v * w) / w.sum(), digits)


def _damper(pool: _Pool, key: str) -> Optional[dict]:
    v, w = pool.get(key)
    if v is None or w.sum() <= 0:
        return None
    total = float(w.sum())
    counts, _ = np.histogram(v, bins=DAMPER_EDGES, weights=w)
    share = lambda mask: _r(100.0 * float(w[mask].sum()) / total)  # noqa: E731
    p5, p50, p95 = _weighted_quantiles(v, w, (0.05, 0.5, 0.95))
    return {
        "bump_pct": share(v > 0), "rebound_pct": share(v < 0),
        "low_bump_pct": share((v > 0) & (v <= DAMPER_KNEE)), "high_bump_pct": share(v > DAMPER_KNEE),
        "low_rebound_pct": share((v < 0) & (v >= -DAMPER_KNEE)), "high_rebound_pct": share(v < -DAMPER_KNEE),
        "p5": _r(p5), "p50": _r(p50), "p95": _r(p95), "min": _r(v.min()), "max": _r(v.max()),
        "histogram_pct": [_r(100.0 * c / total, 2) for c in counts],
        "outside_pct": share((v < DAMPER_EDGES[0]) | (v > DAMPER_EDGES[-1])),
    }


def _settings(series) -> Dict[str, object]:
    out = {}
    for key in SETTING_KEYS:
        if key not in CATALOG:
            continue
        values = channel_values(series, key)
        if values is None:
            continue
        finite = values[np.isfinite(values)]
        if finite.size:
            uniq = np.unique(np.round(finite, 3))
            out[key] = _r(uniq[0], 3) if uniq.size == 1 else {"min": _r(uniq.min(), 3), "max": _r(uniq.max(), 3),
                                                               "values": [_r(u, 3) for u in uniq[:6]]}
    return out


def _corner_balance(series, speed: np.ndarray) -> List[dict]:
    """Per corner of this lap: apex, min speed and the front−rear slip balance in its three phases."""
    dist = series.dist
    if len(dist) < 10 or float(dist[-1] - dist[0]) < 500:
        return []
    slips = {p: channel_values(series, f"slip_angle_{p}") for p in POS}
    if any(v is None for v in slips.values()):
        return []
    lat = channel_values(series, "lat_g")
    grid = np.arange(float(dist[0]), float(dist[-1]), 2.0)
    v = _finite_interp(grid, dist, speed)
    if not np.isfinite(v).all():
        return []
    front = (np.abs(slips["fl"]) + np.abs(slips["fr"])) / 2.0
    rear = (np.abs(slips["rl"]) + np.abs(slips["rr"])) / 2.0
    out = []
    for apex_i, start_i in _find_corners(grid, v, 2.0):
        apex, start = float(grid[apex_i]), float(grid[start_i])
        zone = max(apex - start, 2 * PHASE_M)
        phases = {"entry": (start, apex - PHASE_M), "mid": (apex - PHASE_M, apex + PHASE_M),
                  "exit": (apex + PHASE_M, apex + PHASE_M + zone / 2.0)}
        row = {"apex_m": _r(apex, 0), "min_kmh": _r(v[apex_i])}
        for name, (lo, hi) in phases.items():
            mask = (dist >= lo) & (dist < hi)
            if mask.sum() < 3:
                row[name] = None
                continue
            row[name] = {"balance_deg": _r(np.nanmean(front[mask] - rear[mask]), 2),
                         "front_deg": _r(np.nanmean(front[mask]), 2), "rear_deg": _r(np.nanmean(rear[mask]), 2)}
            if name == "mid" and lat is not None:
                row["lat_g"] = _r(np.nanmean(np.abs(lat[mask])), 2)
        out.append(row)
    return out


def _merge_corners(per_lap: List[List[dict]]) -> List[dict]:
    """The same corner across laps (apex within 60 m of the first lap's): phase values averaged."""
    if not per_lap or not per_lap[0]:
        return []
    merged = []
    for base in per_lap[0]:
        same = [base] + [min(lap, key=lambda c: abs(c["apex_m"] - base["apex_m"]))
                         for lap in per_lap[1:] if lap and min(abs(c["apex_m"] - base["apex_m"]) for c in lap) <= 60]
        row = {"apex_m": base["apex_m"], "laps": len(same),
               "min_kmh": _r(np.mean([c["min_kmh"] for c in same if c["min_kmh"] is not None]))}
        lats = [c.get("lat_g") for c in same if c.get("lat_g") is not None]
        row["lat_g"] = _r(np.mean(lats), 2) if lats else None
        for name in ("entry", "mid", "exit"):
            vals = [c[name] for c in same if c.get(name)]
            row[name] = None if not vals else {k: _r(np.mean([x[k] for x in vals if x[k] is not None]), 2)
                                               for k in ("balance_deg", "front_deg", "rear_deg")}
        merged.append(row)
    return merged


def setup_data(db: Session, viewer: Driver, lap_ids: Sequence[int]) -> dict:
    """V1.1.2: one computation at a time, because each holds every channel of up to MAX_LAPS laps in memory."""
    if not _one_at_a_time.acquire(timeout=WAIT_S):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The server is busy with other set-up data. Try again in a minute.",
                            headers={"Retry-After": "30"})
    try:
        return _setup_data(db, viewer, lap_ids)
    finally:
        _one_at_a_time.release()


def _setup_data(db: Session, viewer: Driver, lap_ids: Sequence[int]) -> dict:
    ids = list(dict.fromkeys(int(i) for i in (lap_ids or [])))
    if not ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give at least one lap id.")
    if len(ids) > MAX_LAPS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {MAX_LAPS} laps at once.")
    opened = [_open_lap(db, i, viewer) for i in ids]
    first = opened[0][0]
    for row, _p, _n in opened[1:]:
        if row.track_name != first.track_name or (row.car_model or row.car_name) != (first.car_model or first.car_name):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "All laps must be from the same track and car (one stint or session).")

    if _rows([path for _r, path, _n in opened]) > MAX_SAMPLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Too much data at once. Choose fewer laps.")

    on_track, corners_pool, fast, slow = _Pool(), _Pool(), _Pool(), _Pool()
    per_lap_corners, laps_out, events, settings = [], [], [], {}
    wear_by_wheel: Dict[str, List[float]] = {p: [] for p in POS}
    top_speed = None
    for row, path, name in opened:
        try:
            series = load_lap(path, [k for k in ALL_KEYS])
        except AnalysisError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Lap {row.id}: {exc}")
        t = series.raw["t"]
        w = sample_weights(t, series.raw.get("speed"))
        speed = channel_values(series, "speed")
        if speed is None:
            continue
        moving = np.nan_to_num(speed) > ON_TRACK_KMH
        lat = channel_values(series, "lat_g")
        cornering = moving & (np.abs(np.nan_to_num(lat)) > CORNER_LAT_G) if lat is not None else np.zeros_like(moving)
        top = float(np.nanmax(speed))
        top_speed = top if top_speed is None else max(top_speed, top)
        for key in ALL_KEYS:
            if key in SETTING_KEYS:
                continue
            values = channel_values(series, key)
            on_track.add(key, values, w, moving)
            if key.startswith("tire_temp_"):
                corners_pool.add(key, values, w, cornering)
            if key.startswith("ride_height_") or key == "pitch_travel":
                fast.add(key, values, w, moving & (np.nan_to_num(speed) > HIGH_SPEED_KMH))
                slow.add(key, values, w, moving & (np.nan_to_num(speed) < LOW_SPEED_KMH))
        for p in POS:
            wear = channel_values(series, f"tire_wear_{p}") if f"tire_wear_{p}" in CATALOG else None
            if wear is not None and np.isfinite(wear).any():
                finite = wear[np.isfinite(wear)]
                wear_by_wheel[p].append(float(finite[0] - finite[-1]))
        per_lap_corners.append(_corner_balance(series, speed))
        for event in wheel_events(series):
            events.append({**event, "lap_id": row.id})
        settings[str(row.id)] = _settings(series)
        laps_out.append({"id": row.id, "lap_time": _r(row.lap_time, 3), "valid": bool(row.is_valid), "counts": is_official(row),
                         "review_status": row.review_status, "lap_time_source": row.lap_time_source or "lmu",
                         "track_temp": _r(row.track_temp), "air_temp": _r(row.ambient_temp)})

    tyres = {}
    for p in POS:
        temps = {z: on_track.mean(f"tire_temp_{z}_{p}") for z in ("inner", "middle", "outer")}
        in_corners = {z: corners_pool.mean(f"tire_temp_{z}_{p}") for z in ("inner", "middle", "outer")}
        spread = None
        if None not in temps.values():
            spread = {"inner_minus_outer": _r(temps["inner"] - temps["outer"]),
                      "middle_minus_edges": _r(temps["middle"] - (temps["inner"] + temps["outer"]) / 2.0)}
        used = wear_by_wheel[p]
        tyres[p] = {
            "temp": temps, "temp_in_corners": in_corners, "spread": spread,
            "pressure_kpa": on_track.stats(f"tire_pressure_{p}"),
            "camber_deg": on_track.stats(f"camber_{p}", 2),
            "load_n": on_track.stats(f"tire_load_{p}", 0),
            "wear_used_pct_per_lap": _r(np.mean(used), 2) if used else None,
        }
    chassis = {
        "ride_height_mm": {k.replace("ride_height_", ""): {"all": on_track.stats(k, 1, (0.01, 0.05, 0.5)),
                                                         "above_200kmh": fast.mean(k), "below_120kmh": slow.mean(k)}
                           for k in [f"ride_height_{p}" for p in POS] + ["ride_height_front", "ride_height_rear"]
                           if on_track.get(k)[0] is not None},
        "pitch_travel_mm": on_track.stats("pitch_travel"),
        "susp_travel_mm": {p: on_track.stats(f"susp_travel_{p}") for p in POS},
        "damper": {"edges_mm_s": [int(e) for e in DAMPER_EDGES], "knee_mm_s": DAMPER_KNEE,
                   **{p: _damper(on_track, f"damper_vel_{p}") for p in POS}},
    }
    # V1.0.5 WP-G: the driver's set-up diary note of the session(s) these laps belong to
    session_note, session_notes = _session_notes(db, viewer, [row for row, _p, _n in opened])
    lockups = {p: sum(1 for e in events if e["type"] == "lockup" and e["wheel"] == p) for p in POS}
    spins = {p: sum(1 for e in events if e["type"] == "wheelspin" and e["wheel"] == p) for p in POS}
    return {
        "track": first.track_name, "car": first.car_model or first.car_name, "class": first.car_class,
        "laps": laps_out,
        "session_note": session_note,
        **({"session_notes": session_notes} if session_notes else {}),
        "notes": ("Computed from every sample (time-weighted), on track only (> 60 km/h). Balance = mean "
                  "|slip angle| front − rear in degrees: + front slides more (understeer tendency), − rear "
                  "slides more. Damper: bump = +. LMU does not report the set-up values themselves (springs, "
                  "wing, set camber, cold pressures) — only the settings listed under settings_driven."),
        "top_speed_kmh": _r(top_speed),
        "tyres": tyres,
        "brakes": {"temp_c": {p: on_track.stats(f"brake_temp_{p}", 0) for p in POS},
                   "lockups": lockups, "wheelspin": spins, "events": events[:40]},
        "chassis": chassis,
        "balance_by_corner": _merge_corners(per_lap_corners),
        "balance_overall_deg": _balance_overall(on_track),
        "engine": {"water_temp_c": on_track.stats("engine_water_temp"), "oil_temp_c": on_track.stats("engine_oil_temp")},
        "settings_driven": settings,
    }


def _balance_overall(pool: _Pool) -> Optional[float]:
    front = [pool.stats(f"slip_angle_{p}", 2, absolute=True) for p in ("fl", "fr")]
    rear = [pool.stats(f"slip_angle_{p}", 2, absolute=True) for p in ("rl", "rr")]
    if None in front or None in rear:
        return None
    return _r((front[0]["mean"] + front[1]["mean"]) / 2 - (rear[0]["mean"] + rear[1]["mean"]) / 2, 2)


def _session_notes(db: Session, viewer: Driver, laps):
    """(note of the first lap's session or None, the list of every session's note when the laps span
    more than one session). A note is {setup_name, text} — the driver's own words about the set-up."""
    from server.analysis.training_history import notes_for_laps
    from server.api.v1.stints import _teammate_ids

    sessions = notes_for_laps(db, viewer.id, _teammate_ids(db, viewer), laps)
    if not sessions:
        return None, None
    first = next((s for s in sessions if laps[0].id in s["lap_ids"]), sessions[0])
    return first["note"], ([{"lap_ids": s["lap_ids"], **(s["note"] or {"setup_name": None, "text": None})} for s in sessions]
                           if len(sessions) > 1 else None)
