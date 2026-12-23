"""
record_news.py — new Garage16 Bests of OTHER drivers, for the desktop client's record window (V1.0.9).

GET /api/v1/laps/record-news?since=<until of the last answer>, the same pattern as review_news (review.py): `until` is the
server's own clock, the client remembers it, so nothing is told twice. Only asked by clients whose driver chose "also new
Garage16 Bests by others".

What is told: per track and car the newest Garage16 Best event ("WR", records.py) in (since, until], and only when
  * its lap is still official (a lap an admin invalidated or holds is not news),
  * it is not the asking driver's own — when he was the last to break it, there is nothing to tell,
  * its driver is not locked (a deleted driver's events are deleted with him, driver_lifecycle.py),
  * there was a time to beat: the first lap ever on a track and car is no news, as in the Discord bot.
Reads by ix_record_events_created_at; nothing is written, and `announced_at` (the bot's outbox) is not touched.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from server.core.models import Driver, Lap, RecordEvent
from server.laps.official import official_filter
from server.laps.review import NEWS_LAG_S, _moment

LOOK_BACK = timedelta(days=14)    # a client that was off for longer is told the last two weeks, not a season
NEWS_EVENTS = 500                 # events looked at, newest first
NEWS_RECORDS = 10                 # records named in one answer; `total` says how many there were


def record_news(db: Session, driver_id: int, since: Optional[str], now: Optional[datetime] = None) -> dict:
    """Without a usable `since` only the starting point `until` is given: a new client is told no old records."""
    until = (now or datetime.now(timezone.utc)) - timedelta(seconds=NEWS_LAG_S)
    start = _moment(since) if since else None
    if start is None:
        return {"until": until.isoformat(), "total": 0, "records": []}
    if start >= until:                                  # asked again within the lag, or a clock that was put back
        return {"until": start.isoformat(), "total": 0, "records": []}
    naive = [at.astimezone(timezone.utc).replace(tzinfo=None) for at in (max(start, until - LOOK_BACK), until)]    # as the column holds it
    rows = (db.query(RecordEvent.driver_id, RecordEvent.created_at, RecordEvent.previous_best, RecordEvent.lap_id, Lap.track_name,
                     Lap.car_name, Lap.car_model, Lap.lap_time, Driver.display_name, Driver.is_locked)
            .join(Lap, Lap.id == RecordEvent.lap_id).join(Driver, Driver.id == RecordEvent.driver_id)
            .filter(RecordEvent.record_type == "WR", RecordEvent.created_at > naive[0], RecordEvent.created_at <= naive[1], official_filter())
            .order_by(RecordEvent.created_at.desc(), RecordEvent.id.desc()).limit(NEWS_EVENTS).all())
    newest: Dict[tuple, object] = {}
    for row in rows:
        newest.setdefault((row.track_name, row.car_model or row.car_name), row)
    # Sorted out only now: were a locked driver's record left out before, the one it replaced would be told as the new one
    told = [r for r in newest.values() if r.driver_id != driver_id and not r.is_locked and r.previous_best is not None]
    return {"until": until.isoformat(), "total": len(told), "records": [
        {"lap_id": r.lap_id, "driver_name": r.display_name, "track_name": r.track_name, "car_model": r.car_model or r.car_name,
         "lap_time": r.lap_time, "previous_best": r.previous_best, "at": r.created_at.replace(tzinfo=timezone.utc).isoformat()}
        for r in told[:NEWS_RECORDS]]}
