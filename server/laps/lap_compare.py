"""
lap_compare.py — does a lap agree with what the server already knows? (V1.0.9)

The checks in validation.py, track_limits.py and lap_decision.py look at one file alone. These rules
compare its figures (server/laps/lap_trace.py) with laps stored before. Everything found here is
REVIEW: an admin looks at it, nothing is rejected automatically.

  track_length_mismatch   the lap ends LENGTH_TOLERANCE_M or more before / after the place where the
                          known laps of this layout end (a trimmed file, another layout)
  track_path_mismatch     the world positions are not those of this layout: at PATH_BAD_SHARE of the
                          marks the car is more than PATH_TOLERANCE_M away from the usual place
  sector_times_mismatch   the car passes the end of sector 1 or 2 at another time than the reported
                          sector times say. The file has no sector channel; where the sectors end is
                          learned from the known laps (their sector times against their telemetry)
  car_signals_mismatch    engine speed, gears, tank size or hybrid system do not fit the car model
  telemetry_near_copy     COPY_SHARE or more of the lap is, to a few centimetres and tenths of a km/h,
                          a lap that was already stored (the driver's own or somebody else's)

Reference laps, and how they cannot be turned against honest drivers
--------------------------------------------------------------------
* Only laps that count (valid, not held, not quarantined) and are not waiting for a decision. A
  forged lap that was held is therefore never a reference, nor is the lap being judged.
* At most PER_DRIVER laps per driver, so that one driver's many laps do not decide what is normal.
* At least MIN_LAPS of them, of which AGREE_SHARE must agree with each other. Otherwise: silence.
* For the car, laps of at least MIN_CAR_DRIVERS drivers. Otherwise: silence.
* After an LMU update a track or a car may really have changed, and all old laps agree on the old
  value. So a lap is not reported when it agrees with a WITNESS: a counting lap of another driver,
  or one an admin has cleared. One cleared lap is enough and the new value is accepted from then
  on. While old and new laps are mixed, the references disagree and the rule is silent. A driver's
  own laps that were not looked at by an admin are no witness for him.

Recordings that look alike: how far apart are honest laps?
----------------------------------------------------------
A mark counts as "the same" when line, speed and steering ALL agree (COPY_LINE_M, COPY_SPEED_MPS,
COPY_STEER). A whole lap driven or scaled faster still matches: the speeds are compared after taking
out one common factor. Measured on the driving model of tests/helpers/driven_laps.py (no real laps
are available to the tests; docs/QUALITY.md has the table): two laps of a consistent driver share at
most 11 % of the marks, of a driver three times as consistent 36 %, a changed copy 72 % and more.
The limit is COPY_SHARE (0.65 until V1.1.1; 2,498 real laps were at most 11 % alike). `python -m server.ops.check_lap_integrity --compare` shows the real figures of a server.

The cost per upload is bounded: five queries by index or id, RECENT_LAPS + FASTEST_LAPS fingerprints of the
track and CAR_LAPS sets of car figures. A copy of a lap older than that is not found.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from sqlalchemy import or_
from sqlalchemy.orm import Session

from server.core.models import Lap
from server.laps import lap_trace
from server.laps.official import official_filter
from server.laps.sector_times import usable_sector_times

RECENT_LAPS = 200
FASTEST_LAPS = 50
CAR_LAPS = 100
PER_DRIVER = 5
MIN_LAPS = 3
AGREE_SHARE = 0.75

LENGTH_TOLERANCE_M = 50.0
PATH_TOLERANCE_M = 40.0          # the widest tracks are about 20 m wide; the marks are a few metres apart along it
PATH_BAD_SHARE = 0.10
PATH_CENTRES = 12
SECTOR_TOLERANCE_FACTOR = 2.0    # x the limit of the lap time: LMU writes the sector times late
SECTOR_PLACE_TOLERANCE_M = 50.0

MIN_CAR_LAPS = 6
MIN_CAR_DRIVERS = 2
RPM_ABOVE = 1.05                 # of the highest known value
RPM_BELOW = 0.75                 # of the lowest known value (saving fuel, rain: clearly less revs is normal)
TANK_TOLERANCE = 0.03
GEAR_SPEED_MARGIN_MPS = 1.0

COPY_SHARE = 0.40
COPY_LINE_M = 0.06
COPY_SPEED_MPS = 0.08
COPY_STEER = 0.004
COPY_MARKS_MIN = 15
COPY_OVERLAP = 0.8
COPY_SPEED_FACTOR = (0.85, 1.18)
COPY_SPEED_VARIES_MPS = 2.0      # a lap at one constant speed has nothing to recognise it by


@dataclass(frozen=True)
class Known:
    """A stored lap as a reference."""
    lap_id: int
    driver_id: Optional[int]
    trace: dict
    reference: bool = True       # counts and is not waiting for a decision
    cleared: bool = False        # an admin looked at it and let it count
    tank: Optional[float] = None


@dataclass
class References:
    track: List[Known] = field(default_factory=list)      # every stored lap that may have been copied
    car: List[Known] = field(default_factory=list)


Result = Tuple[str, dict]         # (finding code, detail)


# ---------------------------------------------------------------------------------- reading

_HEAD = (Lap.id, Lap.driver_id, Lap.is_valid, Lap.review_status, Lap.lap_context)


def _known(row, trace) -> Optional[Known]:
    if not isinstance(trace, dict) or trace.get("v") != lap_trace.TRACE_VERSION:
        return None
    settled = bool(row.is_valid) and row.review_status in (None, "cleared")
    return Known(int(row.id), row.driver_id, trace, settled, settled and row.review_status == "cleared", tank_of(row.lap_context))


def load(db: Session, track_name: str, car_model: Optional[str], *, before_lap_id: Optional[int] = None) -> References:
    """`before_lap_id`: judging a stored lap again. Only laps stored before it can be the original of a
    copy, and it must not be compared with itself.

    The ids first, the figures of just these laps afterwards: PostgreSQL would otherwise take the figures out of the
    JSON of EVERY lap of the track before it sorts and cuts (measured: the cost grew with the number of laps)."""
    def ids(limit, order, *conditions) -> List[int]:
        query = db.query(Lap.id).filter(Lap.lap_stats.is_not(None), *conditions)
        if before_lap_id is not None:
            query = query.filter(Lap.id < before_lap_id)
        return [i for (i,) in query.order_by(*order).limit(limit)]

    here = Lap.track_name == track_name
    on_track = {*ids(RECENT_LAPS, (Lap.id.desc(),), here), *ids(FASTEST_LAPS, (Lap.lap_time, Lap.id), here, official_filter())}
    of_car = set(ids(CAR_LAPS, (Lap.id.desc(),), Lap.car_model == car_model, official_filter(),
                     or_(Lap.review_status.is_(None), Lap.review_status == "cleared"))) if car_model else set()
    known: Dict[int, Known] = {}
    if on_track:
        for row in db.query(*_HEAD, Lap.lap_stats["trace"].label("trace")).filter(Lap.id.in_(on_track)):
            known[row.id] = _known(row, row.trace)
    if of_car - on_track:              # laps on other tracks: the car's few figures are enough
        for row in db.query(*_HEAD, Lap.lap_stats["trace"]["car"].label("car")).filter(Lap.id.in_(of_car - on_track)):
            known[row.id] = _known(row, {"v": lap_trace.TRACE_VERSION, "car": row.car})

    def newest_first(wanted) -> List[Known]:
        return [known[i] for i in sorted(wanted, reverse=True) if known.get(i) is not None]

    return References(newest_first(on_track), [k for k in newest_first(of_car) if isinstance(k.trace.get("car"), dict)])


def tank_of(context) -> Optional[float]:
    value = context.get("fuel_capacity_l") if isinstance(context, dict) else getattr(context, "fuel_capacity_l", None)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


# ------------------------------------------------------------------------------- what is normal

def _number(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and np.isfinite(value) else None


def _basis(known: Sequence[Known]) -> List[Known]:
    """The newest PER_DRIVER laps of every driver."""
    count: Dict[Optional[int], int] = {}
    out = []
    for lap in known:
        count[lap.driver_id] = count.get(lap.driver_id, 0) + 1
        if count[lap.driver_id] <= PER_DRIVER:
            out.append(lap)
    return out


def _witness(lap: Known, driver_id: Optional[int]) -> bool:
    return lap.cleared or lap.driver_id != driver_id


def usual(known: Sequence[Known], read, tolerance: float, value: Optional[float], driver_id: Optional[int],
          min_laps: int = MIN_LAPS, min_drivers: int = 1) -> Optional[float]:
    """What the references say, or None when they say nothing reliable. The lap's own `value` is accepted
    when a witness has it too: then the track or the car has changed since the older laps."""
    laps = [(lap, read(lap)) for lap in known if lap.reference]
    laps = [(lap, float(v)) for lap, v in laps if v is not None]
    chosen = {id(lap) for lap in _basis([lap for lap, _ in laps])}
    basis = [(lap, v) for lap, v in laps if id(lap) in chosen]
    if len(basis) < min_laps or len({lap.driver_id for lap, _ in basis}) < min_drivers:
        return None
    middle = float(np.median([v for _, v in basis]))
    if sum(1 for _, v in basis if abs(v - middle) <= tolerance) < AGREE_SHARE * len(basis):
        return None
    if value is not None and abs(value - middle) > tolerance and any(
            abs(v - value) <= tolerance and _witness(lap, driver_id) for lap, v in laps):
        return value
    return middle


def usual_length(trace: dict, refs: References, driver_id: Optional[int]) -> Optional[float]:
    return usual(refs.track, lambda k: _number(k.trace.get("end_m")), LENGTH_TOLERANCE_M, _number(trace.get("end_m")), driver_id)


def missing_seconds(trace: dict, refs: References, driver_id: Optional[int]) -> float:
    """How long the car would still need from the lap's last sample to where the known laps end: a file
    trimmed by less than LENGTH_TOLERANCE_M must not save time (added to the measured time)."""
    ends, speed, normal = _number(trace.get("end_m")), _number(trace.get("end_mps")), usual_length(trace, refs, driver_id)
    if ends is None or normal is None or not speed or speed < lap_trace.MOVING_MPS:
        return 0.0
    short_by = normal - ends
    return short_by / speed if 0 < short_by <= LENGTH_TOLERANCE_M else 0.0


# ------------------------------------------------------------------------------------- the rules

def _length(trace: dict, refs: References, driver_id) -> List[Result]:
    ends, normal = _number(trace.get("end_m")), usual_length(trace, refs, driver_id)
    if ends is None or normal is None or abs(ends - normal) <= LENGTH_TOLERANCE_M:
        return []
    return [("track_length_mismatch", {"length_m": round(ends), "usual_m": round(normal)})]


def _common(a: Tuple[int, np.ndarray], b: Tuple[int, np.ndarray]) -> Tuple[np.ndarray, np.ndarray]:
    """The two fingerprints at the marks both have."""
    first, last = max(a[0], b[0]), min(a[0] + len(a[1]), b[0] + len(b[1]))
    if last <= first:
        return a[1][:0], b[1][:0]
    return a[1][first - a[0]:last - a[0]], b[1][first - b[0]:last - b[0]]


def _off_path(a, b) -> Optional[float]:
    """Share of the common marks at which the two laps are not at the same place."""
    pa, pb = _common(a, b)
    if len(pa) < lap_trace.MARKS_MIN:
        return None
    away = np.hypot((pa["x"].astype(float) - pb["x"]) / 100.0, (pa["z"].astype(float) - pb["z"]) / 100.0)
    return float((away > PATH_TOLERANCE_M).mean())


def _path(own, prints: List[Tuple[Known, Tuple[int, np.ndarray]]], driver_id) -> List[Result]:
    known = [(lap, p) for lap, p in prints if lap.reference]
    chosen = {id(lap) for lap in _basis([lap for lap, _ in known])}
    basis = []
    for lap, points in known:
        off = _off_path(own, points)
        if off is None:
            continue
        if off < PATH_BAD_SHARE and _witness(lap, driver_id):
            return []
        if id(lap) in chosen:
            basis.append((points, off))
    if len(basis) < MIN_LAPS or sum(1 for _, off in basis if off >= PATH_BAD_SHARE) < AGREE_SHARE * len(basis):
        return []
    # the references must agree among themselves: one of them has to be where AGREE_SHARE of them are
    together = lambda a, b: (_off_path(a, b) or 0.0) < PATH_BAD_SHARE      # noqa: E731
    most = max(sum(1 for b, _ in basis if together(a, b)) for a, _ in basis[:PATH_CENTRES])
    if most < AGREE_SHARE * len(basis):
        return []
    return [("track_path_mismatch", {"share_pct": round(100.0 * float(np.median([off for _, off in basis])))})]


def _sectors(lap: lap_trace.LapTrace, refs: References, driver_id, sector_times, tolerance_s: float) -> List[Result]:
    sectors = usable_sector_times(sector_times)
    if not sectors or tolerance_s <= 0:
        return []
    for number, (key, claimed) in enumerate((("s1_m", sectors[0]), ("s2_m", sectors[0] + sectors[1])), start=1):
        place = usual(refs.track, lambda k, key=key: _number(k.trace.get(key)), SECTOR_PLACE_TOLERANCE_M,
                      _number(lap.stored.get(key)), driver_id)
        measured = lap.seconds_at(place) if place is not None else None
        if measured is not None and abs(measured - claimed) > tolerance_s:
            return [("sector_times_mismatch", {"sector": number, "reported_s": round(claimed, 3),
                                               "measured_s": round(measured, 3), "difference_s": round(measured - claimed, 3)})]
    return []


def _car(trace: dict, refs: References, driver_id, tank: Optional[float]) -> List[Result]:
    own = trace.get("car") if isinstance(trace.get("car"), dict) else {}
    laps = [k for k in refs.car if k.reference]
    basis = _basis(laps)
    if len(basis) < MIN_CAR_LAPS or len({k.driver_id for k in basis}) < MIN_CAR_DRIVERS:
        return []
    # What the lap is compared with: laps of others, or cleared ones. The driver's own laps count for
    # "enough laps", but cannot move the limits step by step.
    others = [k for k in laps if _witness(k, driver_id)]
    signals = []

    def of(k: Known, key: str) -> float:
        return _number(k.trace["car"].get(key)) or 0.0

    rpm, known = _number(own.get("rpm")), [of(k, "rpm") for k in others if of(k, "rpm") > 0]
    if rpm and known:
        low, high = min(known), max(known)
        # the engine's limit is one number: the known laps must be close together
        if low >= RPM_BELOW * high and (rpm > RPM_ABOVE * high or rpm < RPM_BELOW * low):
            signals.append({"signal": "rpm", "value": round(rpm), "known": round(high if rpm > high else low)})

    # A gear nobody else uses although they were at least as fast in this car
    gear, vmax = _number(own.get("gear")), _number(own.get("vmax"))
    if gear and vmax:
        as_fast = [k for k in basis if of(k, "gear") > 0 and of(k, "vmax") >= vmax - GEAR_SPEED_MARGIN_MPS]
        known = [of(k, "gear") for k in others if of(k, "gear") > 0]
        if (len(as_fast) >= MIN_CAR_LAPS and len({k.driver_id for k in as_fast}) >= MIN_CAR_DRIVERS
                and known and gear > max(known)):
            signals.append({"signal": "gear", "value": int(gear), "known": int(max(known))})

    if tank:
        normal = usual(laps, lambda k: k.tank, TANK_TOLERANCE * tank, tank, driver_id, MIN_CAR_LAPS, MIN_CAR_DRIVERS)
        if normal is not None and abs(normal - tank) > TANK_TOLERANCE * tank:
            signals.append({"signal": "tank", "value": round(tank, 1), "known": round(normal, 1)})

    hybrid = own.get("hybrid")
    known = [k.trace["car"].get("hybrid") for k in others if isinstance(k.trace["car"].get("hybrid"), bool)]
    if isinstance(hybrid, bool) and len(known) >= MIN_LAPS and all(value is not hybrid for value in known):
        signals.append({"signal": "hybrid", "value": int(hybrid), "known": int(not hybrid)})
    return [("car_signals_mismatch", {"signals": signals})] if signals else []


def similarity(a: Tuple[int, np.ndarray], b: Tuple[int, np.ndarray]) -> float:
    """Share (0..1) of the marks at which two laps are the same recording. 0 when they cannot be compared."""
    pa, pb = _common(a, b)
    if len(pa) < COPY_MARKS_MIN or len(pa) < COPY_OVERLAP * max(len(a[1]), len(b[1])):
        return 0.0
    va, vb = pa["v"] / 100.0, pb["v"] / 100.0
    moving = (va > 1.0) & (vb > 1.0)
    if moving.sum() < COPY_MARKS_MIN or float(np.std(va)) < COPY_SPEED_VARIES_MPS:
        return 0.0
    factor = float(np.median(vb[moving] / va[moving]))
    if not COPY_SPEED_FACTOR[0] <= factor <= COPY_SPEED_FACTOR[1]:
        return 0.0
    heading = pa["head"] / 1e4
    dx, dz = (pb["x"].astype(float) - pa["x"]) / 100.0, (pb["z"].astype(float) - pa["z"]) / 100.0
    line = np.abs(dx * np.cos(heading) - dz * np.sin(heading))      # across the direction of travel
    same = ((line <= COPY_LINE_M) & (np.abs(vb / factor - va) <= COPY_SPEED_MPS)
            & (np.abs(pa["steer"].astype(float) - pb["steer"]) / 1e4 <= COPY_STEER))
    return float(same.mean())


def closest(own, prints) -> Optional[Tuple[float, Known]]:
    """(similarity, the stored lap) of the most similar one; of equal ones the oldest."""
    return max(((similarity(own, points), lap) for lap, points in prints), key=lambda x: (x[0], -x[1].lap_id), default=None)


def fingerprints(refs: References) -> List[Tuple[Known, Tuple[int, np.ndarray]]]:
    return [(known, points) for known, points in ((k, lap_trace.unpack(k.trace)) for k in refs.track) if points is not None]


def _copy(own, prints, driver_id) -> List[Result]:
    best = closest(own, prints)
    if best is None or best[0] < COPY_SHARE:
        return []
    share, lap = best
    return [("telemetry_near_copy", {"share_pct": int(round(100 * share)), "lap_id": lap.lap_id, "own": lap.driver_id == driver_id})]


def compare(lap: lap_trace.LapTrace, refs: References, *, driver_id: Optional[int] = None, sector_times=None,
            sector_tolerance_s: float = 1.0, tank: Optional[float] = None) -> List[Result]:
    """Every rule of this module for one lap."""
    out = _length(lap.stored, refs, driver_id)
    own = lap_trace.unpack(lap.stored)
    if own is not None:
        prints = fingerprints(refs)
        out += _path(own, prints, driver_id)
        out += _copy(own, prints, driver_id)
    if not out:                    # on another layout (or in a copied lap) the sector boundaries say nothing new
        out += _sectors(lap, refs, driver_id, sector_times, sector_tolerance_s)
    return out + _car(lap.stored, refs, driver_id, tank)
