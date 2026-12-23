#!/usr/bin/env python3
"""V1.0.9: how well do the reported lap times fit the telemetry, and how many stored laps would the new rules
send to the review? Reads only: nothing is changed, no lap is judged again.

  python -m server.ops.check_lap_integrity                  # the difference between telemetry and lap time
  python -m server.ops.check_lap_integrity --details 30     # ... and the 30 laps that are off the most
  python -m server.ops.check_lap_integrity --compare        # also the comparison with other laps (slower)
  python -m server.ops.check_lap_integrity --limit 500      # only the newest 500 laps
  python -m server.ops.check_lap_integrity --json           # the numbers as JSON

Every lap's difference is measured exactly as at the upload (server/laps/lap_trace.py lap_clock,
server/laps/lap_decision.py time_difference): the telemetry from the line to the last sample before the
next lap, minus the reported time. Printed are the median, the 95 % and 99 % values and the maximum, per client
version, and how many laps would wait for an admin with a limit of 0.3, 0.5 and 1.0 s. With these numbers
GARAGE16_LAP_TIME_TOLERANCE_S is decided.

--compare runs the rules of server/laps/lap_compare.py on every lap against the laps stored before it, and shows
how similar the most similar earlier lap is (a copy is reported from 65 % on). It needs the comparison figures,
which the server fills in by itself in the background after the update to V1.0.9 (server/ops/figures_refresh.py).

A lap whose file is missing or damaged is counted and skipped. One lap is in memory at a time; what is kept per
lap is a handful of numbers."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterator, List, Optional

import numpy as np

from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import integrity, lap_compare, lap_decision, lap_trace
from server.laps.official import is_official
from server.laps.validation import trailing_reset

LIMITS_S = (0.3, 0.5, 1.0)
BATCH = 100
MISSING, UNREADABLE, UNKNOWN = "file missing", "file not readable", "duration not measurable"

_COLUMNS = (Lap.id, Lap.driver_id, Lap.track_name, Lap.car_model, Lap.car_name, Lap.lap_time, Lap.sector_times, Lap.is_valid,
            Lap.review_status, Lap.client_version, Lap.telemetry_path, Lap.check_inputs, Lap.lap_context)


def _laps(db, limit: Optional[int]) -> Iterator:
    """The laps newest first, a batch at a time (never all rows at once)."""
    before, left = None, limit
    while left is None or left > 0:
        query = db.query(*_COLUMNS).order_by(Lap.id.desc())
        if before is not None:
            query = query.filter(Lap.id < before)
        rows = query.limit(BATCH if left is None else min(BATCH, left)).all()
        db.rollback()                      # no transaction stays open while the files are read
        if not rows:
            return
        yield from rows
        before = rows[-1].id
        left = None if left is None else left - len(rows)


def _columns(path: Path) -> Optional[Dict[str, np.ndarray]]:
    import pyarrow.parquet as pq

    from server.analysis.telemetry_analysis import check_limits, read_raw

    try:
        with pq.ParquetFile(path) as parquet:
            check_limits(parquet)          # before anything is decoded
            return read_raw(path, lap_trace.COLUMNS, parquet)
    except Exception:  # noqa: BLE001 — a damaged file is counted, never the end of the run
        return None


def _numbers(values: List[float]) -> dict:
    size = np.abs(np.asarray(values, dtype=float))
    return {"laps": int(size.size), "median": round(float(np.median(size)), 3), "p95": round(float(np.percentile(size, 95)), 3),
            "p99": round(float(np.percentile(size, 99)), 3), "max": round(float(size.max()), 3),
            "signed_median": round(float(np.median(values)), 3)}


def measure(db, *, limit: Optional[int] = None, compare: bool = False, details: int = 10, progress=None) -> dict:
    skipped, codes, held = Counter(), Counter(), Counter()
    versions: Dict[str, List[float]] = {}
    counting: List[float] = []
    similar: List[float] = []
    worst: List[dict] = []
    read = 0
    for lap in _laps(db, limit):
        read += 1
        if progress and read % 200 == 0:
            progress(read)
        path, problem = integrity.resolve_inside_storage(lap.telemetry_path)
        if problem or not path.is_file():
            skipped[MISSING] += 1
            continue
        columns = _columns(path)
        if columns is None:
            skipped[UNREADABLE] += 1
            continue
        try:
            inputs = lap.check_inputs if isinstance(lap.check_inputs, dict) else {}
            tail = max(int(inputs.get("tail_samples") or 0), trailing_reset(columns.get("lap_dist"), columns.get("t")))
            clock = lap_trace.lap_clock(columns, tail)
            difference = lap_decision.time_difference(clock, lap.lap_time)
        except Exception:  # noqa: BLE001
            clock = difference = None
        if difference is None:
            skipped[UNKNOWN] += 1
            continue
        version = str(lap.client_version or "unknown")[:16]
        versions.setdefault(version, []).append(difference)
        counts = is_official(lap)
        if not counts:
            continue
        counting.append(difference)
        for seconds in {*LIMITS_S, settings.lap_time_tolerance_s}:
            if seconds > 0 and abs(difference) > lap_decision.time_limit(lap.lap_time, seconds):
                held[seconds] += 1
        if details > 0:
            worst.append({"lap_id": lap.id, "track": lap.track_name, "car": lap.car_model or lap.car_name, "client": version,
                          "lap_time": round(lap.lap_time, 3), "telemetry_s": round(clock.measured, 3), "difference_s": round(difference, 3)})
            if len(worst) > 4 * details:
                worst = sorted(worst, key=lambda w: -abs(w["difference_s"]))[:details]
        if compare:
            try:
                trace = lap_trace.compute(columns, tail=tail, sector_times=lap.sector_times)
                refs = lap_compare.load(db, lap.track_name, lap.car_model, before_lap_id=lap.id)
                db.rollback()
                if trace is None:
                    continue
                for code, _ in lap_compare.compare(trace, refs, driver_id=lap.driver_id, sector_times=lap.sector_times,
                                                   tank=lap_compare.tank_of(lap.lap_context)):
                    codes[code] += 1
                own = lap_trace.unpack(trace.stored)
                near = lap_compare.closest(own, lap_compare.fingerprints(refs)) if own is not None else None
                if near is not None:
                    similar.append(100.0 * near[0])
            except Exception:  # noqa: BLE001
                skipped["comparison failed"] += 1
    out = {"laps_read": read, "skipped": dict(skipped), "limit_now_s": settings.lap_time_tolerance_s,
           "per_client": {v: _numbers(d) for v, d in sorted(versions.items())},
           "all": _numbers([d for ds in versions.values() for d in ds]) if versions else None,
           "counting": _numbers(counting) if counting else None,
           "would_be_held": {str(s): held[s] for s in sorted({*LIMITS_S, settings.lap_time_tolerance_s}) if s > 0},
           "worst": sorted(worst, key=lambda w: -abs(w["difference_s"]))[:max(details, 0)]}
    if compare:
        out["comparison"] = {"laps": sum(1 for _ in counting), "findings": dict(codes),
                             "most_similar_earlier_lap_pct": _numbers(similar) if similar else None}
    return out


def report(result: dict) -> str:
    lines = [f"{result['laps_read']} laps read"
             + "".join(f", {n} x {reason}" for reason, n in sorted(result["skipped"].items())), ""]
    if result["all"] is None:
        return "\n".join(lines + ["Nothing to measure."])
    head = f"{'':<22}{'laps':>7}{'median':>9}{'95 %':>9}{'99 %':>9}{'max':>9}{'middle*':>9}"

    def row(name, n):
        return f"{name:<22}{n['laps']:>7}{n['median']:>9.3f}{n['p95']:>9.3f}{n['p99']:>9.3f}{n['max']:>9.3f}{n['signed_median']:>9.3f}"

    lines += ["Difference between telemetry and reported lap time, in seconds (without its sign)", head]
    lines += [row(f"client {v}", n) for v, n in result["per_client"].items()]
    lines += [row("all laps", result["all"])]
    if result["counting"]:
        lines += [row("laps that count today", result["counting"])]
    lines += ["  * with its sign: positive = the telemetry is longer than the reported time", "",
              "Laps that count today and would wait for an admin:"]
    for seconds, n in result["would_be_held"].items():
        share = 100.0 * n / max(result["counting"]["laps"] if result["counting"] else 0, 1)
        lines.append(f"  limit {seconds} s: {n} ({share:.1f} %)" + ("   <- set now" if float(seconds) == result["limit_now_s"] else ""))
    if result["worst"]:
        lines += ["", "Off the most:"]
        lines += [f"  lap {w['lap_id']}: {w['track']} / {w['car']}, client {w['client']}: reported {w['lap_time']} s, "
                  f"telemetry {w['telemetry_s']} s (difference {w['difference_s']:+} s)" for w in result["worst"]]
    if "comparison" in result:
        c = result["comparison"]
        lines += ["", f"Comparison with the laps stored before ({c['laps']} laps that count today):"]
        lines += [f"  {code}: {n}" for code, n in sorted(c["findings"].items())] or ["  nothing found"]
        if c["most_similar_earlier_lap_pct"]:
            s = c["most_similar_earlier_lap_pct"]
            lines.append(f"  most similar earlier lap: median {s['median']:.0f} %, 95 % below {s['p95']:.0f} %, 99 % below {s['p99']:.0f} %, "
                         f"highest {s['max']:.0f} % (reported from {100 * lap_compare.COPY_SHARE:.0f} % on)")
    return "\n".join(lines + ["", "Nothing was changed."])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--details", type=int, default=10)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    with SessionLocal() as db:
        result = measure(db, limit=args.limit, compare=args.compare, details=args.details,
                         progress=lambda n: print(f"  {n} laps ...", file=sys.stderr))
        db.rollback()
    print(json.dumps(result, indent=2) if args.json else report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
