"""
leaderboard_ranking.py — the ranked-leaderboard query, shared between
routers/leaderboard.py (global leaderboards) and routers/teams.py (team
leaderboards, V0.6.8). Extracted here because it's now genuinely used
from two places with identical logic — not a speculative abstraction.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from server.core.models import Driver, Lap
from server.core.versioning import data_level_for_client_version
from server.laps.official import official_filter
from server.laps.schemas import LeaderboardEntry


def ranked_leaderboard(
    db: Session, filters: Sequence[ColumnElement], limit: int, sectors: bool = False
) -> List[LeaderboardEntry]:
    """Each driver's single best *valid* lap matching `filters`, fastest
    first. Uses ROW_NUMBER() OVER (PARTITION BY driver_id ORDER BY
    lap_time, id) rather than a "GROUP BY driver_id, then join back on
    matching lap_time" — the latter can return more than one row for the
    same driver whenever two of their laps have the *exact* same
    lap_time (not rare, given rounded lap times), since the join only
    matches on (driver_id, lap_time), and neither condition alone is
    unique. Ranking by row number and keeping only rank 1 guarantees
    exactly one row per driver regardless of ties; the `Lap.id`
    tiebreaker just makes which of two identical times shows up
    deterministic rather than dependent on row storage order.
    """
    ranked = (
        select(
            Lap.id,
            Lap.driver_id,
            Lap.lap_time,
            Lap.sector_times,
            Lap.is_valid,
            Lap.uploaded_at,
            Lap.recorded_at,
            Lap.client_version,
            Lap.car_model,
            Lap.car_name,
            Lap.game_version,
            func.row_number()
            .over(partition_by=Lap.driver_id, order_by=(Lap.lap_time.asc(), Lap.id.asc()))
            .label("rank"),
        )
        .where(official_filter(), *filters)
        .subquery()
    )

    stmt = (
        select(
            ranked.c.id, ranked.c.driver_id, ranked.c.lap_time, ranked.c.sector_times, ranked.c.is_valid,
            ranked.c.uploaded_at, ranked.c.client_version, Driver.display_name, ranked.c.car_model, ranked.c.car_name,
            ranked.c.recorded_at, ranked.c.game_version,
        )
        .join(Driver, Driver.id == ranked.c.driver_id)
        .where(ranked.c.rank == 1)
        .order_by(ranked.c.lap_time.asc())
        .limit(min(limit, 100))
    )
    rows = db.execute(stmt).all()
    best = best_sectors_by_driver(db, filters, [r[1] for r in rows]) if sectors and rows else {}
    return [
        LeaderboardEntry(
            lap_id=lap_id,
            driver_id=driver_id,
            driver_name=display_name,
            lap_time=lap_time,
            sector_times=sector_times,
            is_valid=is_valid,
            uploaded_at=uploaded_at.isoformat(),
            driven_at=_driven_at(recorded_at, uploaded_at),
            data_level=data_level_for_client_version(client_version),
            best_sectors=best.get(driver_id, (None, None))[0],
            theoretical_best=_theoretical(best.get(driver_id, (None, None))[0], lap_time) if sectors else None,
            car_model=car_model,
            car_name=car_name,
            game_version=game_version,
        )
        for lap_id, driver_id, lap_time, sector_times, is_valid, uploaded_at, client_version, display_name, car_model, car_name, recorded_at, game_version in rows
    ]


def _driven_at(recorded_at: Optional[int], uploaded_at: datetime) -> str:
    """When the lap was driven, by the clock of the PC — never later than its upload (that clock may be wrong)."""
    if not recorded_at or recorded_at <= 0:
        return uploaded_at.isoformat()
    return min(datetime.fromtimestamp(recorded_at, timezone.utc).replace(tzinfo=None), uploaded_at.replace(tzinfo=None)).isoformat()


def _positive(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def best_sectors_by_driver(db: Session, filters: Sequence[ColumnElement], driver_ids: Sequence[int]) -> Dict[int, tuple]:
    """V1.0.5 WP-E: {driver_id: ([best S1, S2, S3], None)} — each driver's fastest sector over all their
    official laps matching `filters` (the same lap set as the ranking) in the car model of their fastest lap. One query, reduced in Python (the
    sectors sit in a JSON column; reading them in SQL would tie this to one database). A sector that is null
    or 0 (not timed) never counts as a best; a driver without any value for a sector gets None there."""
    if not driver_ids:
        return {}
    rows = db.execute(
        select(Lap.driver_id, Lap.sector_times, Lap.car_model, Lap.lap_time)
        .where(official_filter(), *filters, Lap.driver_id.in_(list(driver_ids)))
    ).all()
    # Only the car model of the driver's fastest lap (review finding K2): on a CLASS board a driver may
    # have driven several models — S1 of one car plus S2 of another is no lap any car could drive.
    model_of: Dict[int, tuple] = {}
    for driver_id, _sectors, car_model, lap_time in rows:
        if lap_time and (driver_id not in model_of or lap_time < model_of[driver_id][1]):
            model_of[driver_id] = (car_model, lap_time)
    out: Dict[int, tuple] = {}
    for driver_id, sector_times, car_model, _lap_time in rows:
        current = out.setdefault(driver_id, ([None, None, None], None))[0]
        if driver_id in model_of and car_model != model_of[driver_id][0]:
            continue
        if not isinstance(sector_times, list):
            continue
        for i, value in enumerate(sector_times[:3]):
            value = _positive(value)
            if value is not None and (current[i] is None or value < current[i]):
                current[i] = value
    return out


def _theoretical(best: Optional[List[Optional[float]]], lap_time: float) -> Optional[float]:
    """The sum of the three best sectors — only when all three exist, and never shown when it is
    not plausible (the sum is slower than the lap itself, i.e. the sectors do not add up to the lap time)."""
    if not best or any(v is None for v in best):
        return None
    total = round(sum(best), 3)
    return min(total, lap_time) if total <= lap_time + 0.002 else None
