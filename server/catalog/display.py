"""server/catalog/display.py — V1.0.5 WP-E: one display name per raw track string, for every answer.

The venue name from the catalog, plus the layout as an addition where the venue has several layouts that
were really driven ("Silverstone · WEC"). The raw LMU string stays in `track_name` (links and queries
use it); the readable name travels next to it as `track_display`.
"""

from __future__ import annotations

from typing import Dict, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.catalog.catalog import track_display_name, venue_for
from server.core.models import Lap
from server.laps.official import official_filter


def track_display_map(db: Session, raws: Iterable[str] = ()) -> Dict[str, str]:
    """{raw track string: display name} for every driven track and each of `raws` (one query)."""
    driven = [r[0] for r in db.execute(select(Lap.track_name).where(official_filter()).distinct()).all()]
    per_venue: Dict[str, int] = {}
    for raw in driven:
        venue = venue_for(raw)
        per_venue[venue] = per_venue.get(venue, 0) + 1
    out = {raw: track_display_name(raw, per_venue.get(venue_for(raw), 1)) for raw in driven}
    for raw in raws:
        if raw not in out:
            out[raw] = track_display_name(raw, per_venue.get(venue_for(raw), 0) + 1)
    return _keep_names_apart(out)


def _keep_names_apart(names: Dict[str, str]) -> Dict[str, str]:
    """V1.0.6: two different raw strings never share one display name; those that would fall back to the raw string."""
    count: Dict[str, int] = {}
    for name in names.values():
        count[name] = count.get(name, 0) + 1
    return {raw: (raw if count[name] > 1 else name) for raw, name in names.items()}
