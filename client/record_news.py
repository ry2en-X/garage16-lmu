"""record_news.py — new Garage16 Bests of other drivers since the last look (V1.0.9).

Only when the driver chose "also new Garage16 Bests by others" (client/config.py record_level() == "all") the upload loop
(client/main.py) asks with every health request: GET /api/v1/laps/record-news?since=<until of the last answer>
-> {"until": iso, "total": n, "records": [{lap_id, driver_name, track_name, car_model, lap_time, previous_best, at}]}.
The same pattern as client/review_news.py: `until` is the server's clock and is remembered, the very first answer brings no
old records. With another choice the remembered time is dropped, so that switching it on later starts at that moment. A server
before 1.0.9 has no such address: nothing is said, nothing is shown.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional, Tuple

import requests

from client.api_paths import url_for
from client.gui.status import RECORD_GARAGE16, Record, format_time
from client.i18n import N_
from client.tracks import short_track_name

logger = logging.getLogger("garage16.record_news")

PATH = "/api/v1/laps/record-news"
SETTING_KEY = "record_news_until"
MAX_LINES = 3            # more records than this at once: one line with the number of the rest

NEW_BEST = N_("New Garage16 Best by {0}: {1}, {2}, {3}")
MORE_BESTS = N_("{0} more new Garage16 Bests by other drivers.")


@dataclass(frozen=True)
class RecordNews:
    until: str
    total: int = 0
    records: Tuple[Record, ...] = ()


def fetch(api_url: str, auth_token: str, since: Optional[str], timeout: float = 10) -> Optional[RecordNews]:
    """None: no answer, an older server, or an answer that makes no sense. Never raises."""
    try:
        resp = requests.get(url_for(api_url, PATH), params={"since": since} if since else None, timeout=timeout,
                            headers={"Authorization": f"Bearer {auth_token}"}, allow_redirects=False)
        if resp.status_code != 200:
            return None
        body = resp.json()
        records = []
        for r in body["records"]:
            lap_time, before = float(r["lap_time"]), r.get("previous_best")
            records.append(Record(RECORD_GARAGE16, lap_time, str(r["track_name"]), str(r["car_model"] or ""), int(r["lap_id"]), str(r["driver_name"]) or "?",
                                  float(before) - lap_time if before is not None else None))
        return RecordNews(str(body["until"]), max(int(body["total"]), len(records)), tuple(records))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):      # RequestException is an OSError
        logger.debug("No record news", exc_info=True)
        return None


def lines(news: RecordNews) -> List[Tuple[str, tuple, Optional[int]]]:
    """[(text, args, lap id or None)] for the activity list, where they can be read after the race."""
    shown = news.records[:MAX_LINES]
    out: List[Tuple[str, tuple, Optional[int]]] = [
        (NEW_BEST, (r.driver, short_track_name(r.track) or r.track, r.car, format_time(r.lap_time)), r.lap_id) for r in shown]
    if news.total > len(shown):
        out.append((MORE_BESTS, (news.total - len(shown),), None))
    return out
