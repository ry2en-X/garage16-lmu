#!/usr/bin/env python3
"""V1.0.5: finds laps whose time is exactly whole seconds while the sectors add up exactly (the three Le Mans
laps 467 / 471 / 949 looked like that) and compares the lap time with the telemetry's own duration.

  python -m server.ops.check_whole_second_laps            # list only (nothing is changed)
  python -m server.ops.check_whole_second_laps --apply    # add the warning "lap_time_whole_seconds" (severity info)
                                                           # to laps.validation, so the admin review lists them

The lap stays valid and keeps counting; --apply changes only the stored verdict and writes one audit event per lap."""
from __future__ import annotations

import argparse
import sys

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps.lap_decision import _whole_seconds
from server.ops import audit


def _t_column(path: str):
    try:
        import pandas as pd
        t = pd.read_parquet(path, columns=["t", "lap_dist"])
        return {"t": t["t"].to_numpy(dtype=float), "lap_dist": t["lap_dist"].to_numpy(dtype=float)}
    except Exception:  # noqa: BLE001 — a missing/unreadable file only means "no telemetry duration"
        return {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    changed = 0
    with SessionLocal() as db:
        for lap in db.query(Lap).filter(Lap.is_valid.is_(True)).order_by(Lap.id):
            if abs(lap.lap_time - round(lap.lap_time)) >= 0.0006:
                continue
            found = _whole_seconds(_t_column(lap.telemetry_path), 0, lap.lap_time, lap.sector_times)
            if not found:
                continue
            detail = found[0].detail
            print(f"lap {lap.id}: {lap.track_name} / {lap.car_model or lap.car_name}: {lap.lap_time} s, "
                  f"telemetry {detail.get('telemetry_s', '?')} s (difference {detail.get('difference_s', '?')} s)")
            validation = dict(lap.validation or {})
            if args.apply and not any(f.get("code") == "lap_time_whole_seconds" for f in validation.get("findings") or []):
                validation["findings"] = list(validation.get("findings") or []) + [found[0].as_dict()]
                lap.validation = validation
                db.add(lap)
                audit.append(db, "lap.revalidated", actor="system", lap_id=lap.id, driver_id=lap.driver_id,
                             detail={"added": "lap_time_whole_seconds", **detail})
                changed += 1
        if args.apply:
            db.commit()
    print(f"{'marked' if args.apply else 'would mark'}: {changed if args.apply else 'see list above'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
