"""review_news.py — what an admin decided about this driver's laps since the last look (V1.0.7).

A lap that waits for the admin's review is uploaded and done as far as the client is concerned; until 1.0.6 a later
approval was only visible on the website. The upload loop (client/main.py) now asks the server every few minutes:
GET /api/v1/laps/review-news?since=<until of the last answer> -> {"waiting": n, "until": iso, "decisions": [...]}.
`until` is the server's own clock and is remembered in client_config.json, so nothing is told twice and nothing is missed
while Garage16 is closed. The very first answer brings no old decisions. A server before 1.0.7 has no such address:
nothing is said, nothing is shown.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional, Tuple

import requests

from client.api_paths import url_for
from client.i18n import N_
from client.gui.status import RECORD_GARAGE16, RECORD_PERSONAL, Notice, Record, format_time
from client.tracks import short_track_name

logger = logging.getLogger("garage16.review_news")

PATH = "/api/v1/laps/review-news"
SETTING_KEY = "review_news_until"
MAX_LINES = 3            # more decisions than this at once: one line with their number

APPROVED = N_("Lap {0} ({1}, {2}) was approved and counts now.")
APPROVED_GARAGE16 = N_("Lap {0} ({1}, {2}) was approved as a new Garage16 best!")
APPROVED_PERSONAL = N_("Lap {0} ({1}, {2}) was approved as a new personal best!")
REFUSED = N_("Lap {0} ({1}, {2}) was not approved and does not count.")
APPROVED_MANY = N_("{0} of your laps were approved and count now.")
REFUSED_MANY = N_("{0} of your laps were not approved and do not count.")


@dataclass(frozen=True)
class Decision:
    lap_id: int
    approved: bool
    lap_number: int
    track_name: str
    lap_time: float
    garage16_best: bool = False         # V1.0.8: what the approval made of the lap
    personal_best: bool = False

    @property
    def is_best(self) -> bool:
        return self.approved and (self.garage16_best or self.personal_best)


@dataclass(frozen=True)
class ReviewNews:
    waiting: int
    until: str
    decisions: Tuple[Decision, ...] = ()


def fetch(api_url: str, auth_token: str, since: Optional[str], timeout: float = 10) -> Optional[ReviewNews]:
    """None: no answer, an older server, or an answer that makes no sense. Never raises."""
    try:
        resp = requests.get(url_for(api_url, PATH), params={"since": since} if since else None, timeout=timeout,
                            headers={"Authorization": f"Bearer {auth_token}"}, allow_redirects=False)
        if resp.status_code != 200:
            return None
        body = resp.json()
        decisions = tuple(Decision(int(d["lap_id"]), d["decision"] == "clear", int(d["lap_number"]), str(d["track_name"]), float(d["lap_time"]),
                                   d.get("garage16_best") is True, d.get("personal_best") is True)
                          for d in body["decisions"])
        return ReviewNews(int(body["waiting"]), str(body["until"]), decisions)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):      # RequestException is an OSError; so is a missing certificate file
        logger.debug("No review news", exc_info=True)
        return None


def _values(d: Decision) -> tuple:
    return d.lap_number, short_track_name(d.track_name) or d.track_name, format_time(d.lap_time)


def _words(d: Decision) -> Tuple[str, tuple]:
    return (APPROVED_GARAGE16 if d.garage16_best else APPROVED_PERSONAL), _values(d)


def _rank(d: Decision) -> Tuple[int, float]:
    return int(d.garage16_best), -d.lap_time             # as status.best_hint(): a Garage16 best first, then the faster lap


def best_hint(decisions) -> Optional[Tuple[Notice, Tuple[int, float]]]:
    """V1.0.8: the hint at the top of the window when an approval made a lap a best (of several the better one)."""
    best = max((d for d in decisions if d.is_best), key=_rank, default=None)
    if best is None:
        return None
    text, values = _words(best)
    record = Record(RECORD_GARAGE16 if best.garage16_best else RECORD_PERSONAL, best.lap_time, best.track_name, lap_id=best.lap_id)
    return Notice("best", text, values, kind="best", closable=True, record=record), _rank(best)


def lines(decisions) -> List[Tuple[str, tuple, str, Optional[int]]]:
    """[(text, args, kind, lap id or None)] for the activity list."""
    bests = sorted((d for d in decisions if d.is_best), key=_rank, reverse=True)[:MAX_LINES]
    out = [(*_words(d), "best", d.lap_id) for d in bests]          # a best is always named, however many laps were decided
    for approved, one, many, kind in ((True, APPROVED, APPROVED_MANY, "good"), (False, REFUSED, REFUSED_MANY, "warn")):
        group = [d for d in decisions if d.approved is approved and d not in bests]
        if len(group) > MAX_LINES:
            out.append((many, (len(group),), kind, None))
        else:
            out += [(one, _values(d), kind, d.lap_id) for d in group]
    return out
