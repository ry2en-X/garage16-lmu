"""
server/api/v1/leaderboard.py — Two leaderboard views, per the requested
architecture:

  - Main leaderboard: track + class (e.g. "Hypercar", "LMGT3") — every
    car within that class competes together. GET /leaderboard/class/...
  - Sub-leaderboard: track + exact car model, ignoring team/livery/car
    number (car_name still carries those; car_model deliberately doesn't
    — see server/core/models.py). GET /leaderboard/car/...

Both share the same ranking query (each driver's single best *valid* lap
for the given filters, fastest first) — see _ranked_leaderboard.

car_class/car_model come from LMU's own VehicleScoringInfoV01 struct
(vehicle_class / veh_filename — see client/lmu/structs.py), populated by
clients V0.6.3+. Laps from older clients have these as NULL and won't
appear in either of these views — they still show up in a driver's own
/telemetry/laps.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.catalog.catalog import (
    canonical_class,
    class_sort_key,
    known_class_names,
    known_venue_names,
    layout_label,
    venue_for,
    venue_matches_query,
)
from server.catalog.display import track_display_map
from server.catalog.schemas import (
    CatalogClassOptionOut,
    CatalogLayoutOut,
    CatalogVenueOut,
)
from server.core.database import get_db
from server.core.models import Driver, Lap, RecordEvent, TeamMembership
from server.laps.leaderboard_ranking import ranked_leaderboard
from server.laps.official import official_filter
from server.laps.schemas import LeaderboardEntry, RecentActivityEntry

router = APIRouter(prefix="/public", tags=["leaderboard"])


@router.get("/activity", response_model=List[RecentActivityEntry])
def recent_activity(limit: int = 15, db: Session = Depends(get_db)) -> List[RecentActivityEntry]:
    """Most recent valid laps platform-wide, newest first — the landing
    page's "recent activity" section. Deliberately simple: no
    per-driver dedup, no filtering by class/car — just what's actually
    been happening lately, same spirit as a team's activity console but
    across the whole platform instead of one team."""
    stmt = (
        select(Lap.driver_id, Driver.display_name, Lap.track_name, Lap.car_name, Lap.lap_time, Lap.uploaded_at, Lap.id, Lap.car_model)
        .join(Driver, Driver.id == Lap.driver_id)
        .where(official_filter())
        .order_by(Lap.uploaded_at.desc())
        .limit(min(limit, 50))
    )
    # V1.2.1: the newest laps are among the highest ids; all laps are only sorted when too few of those count
    newest = db.query(func.max(Lap.id)).scalar() or 0
    rows = db.execute(stmt.where(Lap.id > newest - RECENT_IDS)).all() if newest > RECENT_IDS else []
    if len(rows) < min(limit, 50):
        rows = db.execute(stmt).all()
    # Which records each lap set (one query for all of them) — the landing page groups the
    # laps into sessions and marks the ones that brought a personal best or a Garage16 Best.
    lap_ids = [row[6] for row in rows]
    records: dict = {}
    if lap_ids:
        for rec_lap_id, rec_type in db.execute(
            select(RecordEvent.lap_id, RecordEvent.record_type).where(RecordEvent.lap_id.in_(lap_ids))
        ).all():
            types = records.setdefault(rec_lap_id, [])
            if rec_type not in types:
                types.append(rec_type)
    displays = track_display_map(db, {row[2] for row in rows}) if rows else {}   # V1.0.5 WP-E
    return [
        RecentActivityEntry(
            driver_id=driver_id, driver_name=name, track_name=track, car_name=car, track_display=displays.get(track),
            lap_time=lap_time, uploaded_at=uploaded_at.isoformat(), lap_id=lap_id, car_model=car_model,
            records=sorted(records.get(lap_id, []), key=lambda r: _RECORD_RANK.get(r, 9)),
        )
        for driver_id, name, track, car, lap_time, uploaded_at, lap_id, car_model in rows
    ]


RECENT_IDS = 2000               # so many of the newest uploads are looked through first

# most important record first (Garage16 Best, team best, personal best)
_RECORD_RANK = {"WR": 0, "TEAM_BEST": 1, "PR": 2}


def _board_filters(days: Optional[int], team_id: Optional[int]) -> list:
    """V1.0.5 WP-E: the optional filters of the public leaderboards — laps driven in the last `days` days (V1.2; before: uploaded)
    and/or only the drivers of one team (team membership is public: the driver profiles list it)."""
    filters: list = []
    # called as a plain function (server/llm/digest.py) the FastAPI Query() defaults are not resolved
    days = days if isinstance(days, int) else None
    team_id = team_id if isinstance(team_id, int) else None
    if days:
        filters.append(Lap.recorded_at >= int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp()))
    if team_id:
        filters.append(Lap.driver_id.in_(select(TeamMembership.driver_id).where(TeamMembership.team_id == team_id)))
    return filters


@router.get("/leaderboards/default")
def default_leaderboard(days: int = Query(default=30, ge=1, le=365), db: Session = Depends(get_db)) -> dict:
    """V1.0.5 WP-E: the combination (track + class) the leaderboard opens with: the one with the most
    different drivers — then the most laps — in the last `days` days. Without any lap in that time: the
    combination of the newest official lap ("latest"); on an empty server all fields are null.
    {track_name, car_class, drivers, laps, source: "busiest" | "latest" | null}. One aggregating query."""
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    row = db.execute(
        select(Lap.track_name, Lap.car_class, func.count(func.distinct(Lap.driver_id)), func.count(Lap.id))
        .where(official_filter(), Lap.car_class.is_not(None), Lap.uploaded_at >= cutoff)
        .group_by(Lap.track_name, Lap.car_class)
        .order_by(func.count(func.distinct(Lap.driver_id)).desc(), func.count(Lap.id).desc(),
                  func.max(Lap.uploaded_at).desc(), Lap.track_name)
        .limit(1)
    ).first()
    if row is not None:
        return {"track_name": row[0], "car_class": row[1], "drivers": row[2], "laps": row[3], "source": "busiest"}
    row = db.execute(
        select(Lap.track_name, Lap.car_class).where(official_filter(), Lap.car_class.is_not(None))
        .order_by(Lap.uploaded_at.desc(), Lap.id.desc()).limit(1)
    ).first()
    if row is None:
        return {"track_name": None, "car_class": None, "drivers": 0, "laps": 0, "source": None}
    return {"track_name": row[0], "car_class": row[1], "drivers": None, "laps": None, "source": "latest"}


@router.get("/leaderboards/class/{track_name}/{car_class}", response_model=List[LeaderboardEntry])
def class_leaderboard(
    track_name: str, car_class: str, limit: int = 20,
    days: Optional[int] = Query(default=None, ge=1, le=3650), team_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> List[LeaderboardEntry]:
    """Main leaderboard: best valid lap per driver for this track, across
    every car model within `car_class` (e.g. all Hypercars together,
    regardless of manufacturer). V1.0.5 WP-E: `days` = only laps of the last N days, `team_id` = only that
    team's drivers; every row also carries the driver's best sectors and theoretical best lap."""
    return ranked_leaderboard(
        db, [Lap.track_name == track_name, Lap.car_class == canonical_class(car_class), *_board_filters(days, team_id)],
        limit, sectors=True,
    )


@router.get("/leaderboards/car/{track_name}/{car_model}", response_model=List[LeaderboardEntry])
def car_leaderboard(
    track_name: str, car_model: str, limit: int = 20,
    days: Optional[int] = Query(default=None, ge=1, le=3650), team_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> List[LeaderboardEntry]:
    """Sub-leaderboard: best valid lap per driver for this exact track +
    car model, ignoring team/livery/car number (those live in car_name,
    not car_model — see server/core/models.py). Filters and sector columns as in class_leaderboard."""
    return ranked_leaderboard(
        db, [Lap.track_name == track_name, Lap.car_model == car_model, *_board_filters(days, team_id)],
        limit, sectors=True,
    )


# --- Catalog: real track/class/car names, discovered from actual uploads.
#
# Deliberately NOT a hand-maintained list of "every car/track LMU has" —
# LMU adds content over time, and keeping a static list in sync with that
# would be exactly the maintenance burden this avoids. Instead: whatever
# values real drivers have actually uploaded ARE the catalog. A brand-new
# car/track shows up here the moment someone's first lap on it lands,
# with zero code changes. The tradeoff: something nobody's driven yet
# obviously won't appear — that's fine, there's no leaderboard for it to
# join anyway until someone does.


@router.get("/catalog/tracks", response_model=List[str])
def catalog_tracks(db: Session = Depends(get_db)) -> List[str]:
    """Every track_name with at least one uploaded lap, alphabetical."""
    rows = db.execute(select(Lap.track_name).distinct().order_by(Lap.track_name)).all()
    return [r[0] for r in rows]


@router.get("/catalog/classes", response_model=List[str])
def catalog_classes(track_name: Optional[str] = None, db: Session = Depends(get_db)) -> List[str]:
    """Every car_class with at least one uploaded lap — optionally scoped
    to one track, which is what the leaderboard UI actually wants (no
    point offering a class nobody's driven at the selected track).
    car_class is NULL for laps from clients older than V0.6.3; those are
    excluded here the same way they're already excluded from the
    leaderboard itself."""
    stmt = select(Lap.car_class).distinct().where(Lap.car_class.is_not(None))
    if track_name:
        stmt = stmt.where(Lap.track_name == track_name)
    rows = db.execute(stmt.order_by(Lap.car_class)).all()
    return [r[0] for r in rows]


@router.get("/catalog/cars", response_model=List[str])
def catalog_cars(
    track_name: Optional[str] = None, car_class: Optional[str] = None, db: Session = Depends(get_db)
) -> List[str]:
    """Every car_model with at least one uploaded lap — optionally scoped
    to one track and/or one class. The car_class filter is
    what makes a real three-level cascade possible (Track → Class →
    Model, each narrowed by everything picked before it) instead of
    Model only ever being narrowed by Track — without it, picking
    "Hypercar" at Le Mans still offered every GT3 model driven there too.
    See catalog_classes for the same NULL-exclusion note."""
    stmt = select(Lap.car_model).distinct().where(Lap.car_model.is_not(None))
    if track_name:
        stmt = stmt.where(Lap.track_name == track_name)
    if car_class:
        stmt = stmt.where(Lap.car_class == canonical_class(car_class))
    rows = db.execute(stmt.order_by(Lap.car_model)).all()
    return [r[0] for r in rows]


@router.get("/catalog/venues", response_model=List[CatalogVenueOut])
def catalog_venues(q: Optional[str] = None, db: Session = Depends(get_db)) -> List[CatalogVenueOut]:
    """Every track — grouped by venue, with ALL layouts/variants LMU has sent
   . No manual list to maintain:

      - venues come from a seeded list (server/catalog/catalog.py), so a known track
        is listed even before its first lap (`layouts` empty, `lap_count` 0);
      - layouts are exactly the raw track strings found in uploaded laps, so
        every variant appears by itself the first time someone drives it;
      - a track we've never heard of is its own venue — it shows up too.

    `q` searches the venue name, its keywords and its layout names, ignoring
    case, accents and punctuation: q=fuji returns Fuji Speedway with every
    Fuji layout. Only valid laps count (the leaderboards only show those)."""
    rows = db.execute(
        select(Lap.track_name, func.count()).where(official_filter()).group_by(Lap.track_name)
    ).all()
    by_venue: dict = {}
    for track_name, count in rows:
        by_venue.setdefault(venue_for(track_name), []).append(CatalogLayoutOut(track_name=track_name, lap_count=count, layout=layout_label(track_name)))
    for known in known_venue_names():
        by_venue.setdefault(known, [])

    out = []
    for venue in sorted(by_venue, key=str.lower):
        layouts = sorted(by_venue[venue], key=lambda item: item.track_name.lower())
        if q and not venue_matches_query(venue, [layout.track_name for layout in layouts], q):
            continue
        out.append(CatalogVenueOut(venue=venue, lap_count=sum(item.lap_count for item in layouts), layouts=layouts))
    return out


@router.get("/catalog/class-options", response_model=List[CatalogClassOptionOut])
def catalog_class_options(track_name: Optional[str] = None, db: Session = Depends(get_db)) -> List[CatalogClassOptionOut]:
    """Every class, always: the six known LMU classes exist before any
    lap is driven, plus any other class LMU has sent, each with its number of
    valid laps (at `track_name` when given). The UI can then offer the whole
    list and just say "no laps yet" instead of hiding classes nobody drove."""
    stmt = select(Lap.car_class, func.count()).where(official_filter(), Lap.car_class.is_not(None))
    if track_name:
        stmt = stmt.where(Lap.track_name == track_name)
    counts = {name: count for name, count in db.execute(stmt.group_by(Lap.car_class)).all()}
    names = set(known_class_names()) | set(counts)
    return [CatalogClassOptionOut(name=name, lap_count=counts.get(name, 0)) for name in sorted(names, key=class_sort_key)]
