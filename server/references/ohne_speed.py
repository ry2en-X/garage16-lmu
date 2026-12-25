"""
server/references/ohne_speed.py — V1.1: the reference lap times of "Ohne Speed" (a public Google Sheet).

Once a day the server fetches the sheet's CSV output, checks it and stores it (table reference_times). Used with
the permission of Ohne Speed (24.12.2026); every answer names the source, its link, the patch and the date.

  * columns are found by their headings, blocks by their class title. A block without a title that names exactly
    class Garage16 has is left out: a missing reference is better than a wrong one.
  * tracks and classes are assigned by the fixed tables below. Whatever they do not list has no reference.
  * a failed fetch, another layout or implausible values change nothing: the last good state stays, the reason is
    in the log and in Admin -> Operations (`references`).

Two different things, never mixed: `hotlap` is what a best lap is compared with, `pace` (100 to 107 %) what the
median of a stint's clean laps is compared with. A reference is never a record.
"""

from __future__ import annotations

import csv
import http.client
import io
import json
import logging
import re
import statistics
import threading
import time
import unicodedata
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.catalog.catalog import layout_label, venue_for
from server.core.env import env
from server.core.models import AppSetting, ReferenceTime

logger = logging.getLogger("garage16.references")

SOURCE = "ohne_speed"
SOURCE_NAME = "Ohne Speed"
_SHEET = ("https://docs.google.com/spreadsheets/d/e/2PACX-1vTN03UvJDm99byA6vQPZHKOCYVvfxLu1zkJAzdaKyROykzEKY2-"
          "Xl1rl1q5znZEf36m88dxMKsY2eaO/")
SOURCE_URL = _SHEET + "pubhtml"
CSV_URL = _SHEET + "pub?gid=1766901750&single=true&output=csv"

TIMEOUT_S = 20.0                # one connect / read
TOTAL_S = 60.0                  # the whole download
MAX_BYTES = 2 * 1024 * 1024
EVERY = timedelta(hours=24)     # a good state is this old before it is fetched again
RETRY = timedelta(hours=6)      # after a failure

STATE_KEY = "references_ohne_speed"     # app_settings: how the last run ended

# ---------------------------------------------------------------- fixed assignment

# The sheet's class title (letters and digits) -> Garage16's class; None = a class Garage16 does not have, its block is
# left out. A bare "LMP2" is not listed: it does not say which.
CLASS_TITLES: Dict[str, Optional[str]] = {
    "LMH": "Hypercar", "HYPERCAR": "Hypercar", "LMP2ELMS": "LMP2 ELMS", "LMP2WEC": "LMP2 WEC", "LMP3": "LMP3",
    "GTE": "GTE", "LMGTE": "GTE", "LMGT3": "GT3", "GT3": "GT3", "NASCAR": "NASCAR",
}

# (key, venue, layout words in the sheet, layout words in LMU's track strings: alternatives). "" = no layout named.
# The words must be the same set; whatever is not listed has no reference ("Silverstone" or "Circuit Paul Ricard" alone).
# Where the two name a layout differently:
#   Bahrain       LMU's plain Bahrain is the sheet's "(wec)".
#   Fuji, Le Mans both know two layouts and name one of them alike ("classic") or by the same thing (LMU "Mulsanne",
#                 the sheet "(straight)": the long straight without chicanes); the other two belong together.
#   Paul Ricard   LMU's "ELMS" is the sheet's row without an addition: the others are named 1A, 1A v2, 1A v2 short and
#                 3A, and real laps fit no other (Porsche 963, 1:50.4 over 5.8 km: 102 % of it, 110 % of 1A v2).
#   Silverstone   "WEC" and "ELMS" are both LMU's Grand Prix Circuit.
TRACKS: Tuple[Tuple[str, str, str, Tuple[str, ...]], ...] = (
    ("bahrain-wec", "Bahrain", "wec", ("",)),
    ("bahrain-endurance", "Bahrain", "endurance", ("endurance",)),
    ("bahrain-outer", "Bahrain", "outer", ("outer",)),
    ("bahrain-paddock", "Bahrain", "paddock", ("paddock",)),
    ("barcelona", "Barcelona", "", ("",)),
    ("le-mans", "Le Mans", "", ("",)),
    ("le-mans-mulsanne", "Le Mans", "straight", ("mulsanne",)),
    ("cota", "COTA", "", ("",)),
    ("cota-national", "COTA", "national", ("national",)),
    ("daytona", "Daytona", "", ("",)),
    ("fuji", "Fuji", "chicane", ("",)),
    ("fuji-classic", "Fuji", "classic", ("classic",)),
    ("imola", "Imola", "", ("",)),
    ("indianapolis", "Indianapolis", "", ("", "motor")),
    ("interlagos", "Interlagos", "", ("",)),
    ("laguna-seca", "Laguna Seca", "", ("",)),
    ("long-beach", "Long Beach", "", ("",)),
    ("monza", "Monza", "", ("",)),
    ("monza-curva-grande", "Monza", "curvagrande", ("curva grande", "curvagrande")),
    ("paul-ricard-elms", "Paul Ricard", "", ("elms",)),
    ("paul-ricard-1a", "Paul Ricard", "1a", ("1a",)),
    ("paul-ricard-1a-v2", "Paul Ricard", "1a v2", ("1a v2",)),
    ("paul-ricard-1a-v2-short", "Paul Ricard", "1a v2 short", ("1a v2 short",)),
    ("paul-ricard-3a", "Paul Ricard", "3a", ("3a",)),
    ("portimao", "Portimão", "", ("",)),
    ("qatar", "Lusail", "", ("",)),
    ("qatar-short", "Lusail", "short", ("short",)),
    ("road-atlanta", "Road Atlanta", "", ("",)),
    ("sebring", "Sebring", "", ("",)),
    ("sebring-school", "Sebring", "school", ("school",)),
    ("silverstone-gp", "Silverstone", "gp", ("gp", "gp wec", "gp elms", "gp wec elms")),
    ("silverstone-national", "Silverstone", "national", ("national",)),
    ("silverstone-international", "Silverstone", "international", ("international",)),
    ("spa", "Spa", "", ("",)),
    ("watkins-glen", "Watkins Glen", "", ("",)),
    ("watkins-glen-short", "Watkins Glen", "short", ("short",)),
)
_BY_LMU = {(venue, frozenset(words.split())): key for key, venue, _, lmu in TRACKS for words in lmu}
_BY_SHEET = {(venue, frozenset(sheet.split())): key for key, venue, sheet, _ in TRACKS}
_VENUES = {venue for _, venue, _, _ in TRACKS}


def _words(text: str) -> FrozenSet[str]:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return frozenset(re.findall(r"[a-z0-9]+", folded))


def _layout(name: str) -> Tuple[str, FrozenSet[str]]:
    venue, words = venue_for(name), _words(layout_label(name))
    if venue == "Silverstone":
        # the catalog drops these as words that name no layout; here they are the layout
        whole = _words(name)
        if "international" in whole:
            words |= {"international"}
        if "gp" in whole or {"grand", "prix"} <= whole:
            words |= {"gp"}
    return venue, words


def track_key(raw_track: str) -> Optional[str]:
    """The sheet track that belongs to LMU's track string; None = no reference."""
    return _BY_LMU.get(_layout(raw_track))


def _sheet_key(name: str) -> Optional[str]:
    return _BY_SHEET.get(_layout(name))


# ---------------------------------------------------------------- comparing (pure)

PERCENTS = tuple(range(100, 108))
LEVELS = {100: "Alien", 101: "Competitive", 102: "Good", 103: "Good", 104: "Midpack", 105: "Midpack",
          106: "Tail-ender", 107: "Offline"}


def hotlap_percent(best_lap: Optional[float], hotlap: Optional[float]) -> Optional[float]:
    """A best lap in percent of the reference hotlap (101.8 = 1.8 % slower). Only for best laps, never for stints."""
    if not best_lap or not hotlap or best_lap <= 0 or hotlap <= 0:
        return None
    return round(best_lap / hotlap * 100.0, 1)


def race_pace_level(median: Optional[float], pace: Optional[Sequence[float]]) -> Optional[dict]:
    """The median of a stint's clean laps against the race pace (the times for 100 to 107 %). Never for best laps.

    A level is reached when the median is not slower than its slowest step: up to 100 % Alien, 101 Competitive,
    103 Good, 105 Midpack, 106 Tail-ender, everything slower Offline. `seconds_to_next`: how much quicker the
    median has to be for the next better level (None for Alien)."""
    if not median or median <= 0 or not pace or len(pace) != len(PERCENTS):
        return None
    limits: Dict[str, float] = {}
    for percent, limit in zip(PERCENTS, pace):
        limits[LEVELS[percent]] = limit         # the slowest step of a level counts
    names = list(limits)
    at = next((i for i, name in enumerate(names) if median <= limits[name] + 1e-6), len(names) - 1)
    better = names[at - 1] if at else None
    return {"level": names[at], "percent": round(median / pace[0] * 100.0, 1), "next_level": better,
            "seconds_to_next": round(median - limits[better], 3) if better else None}


# ---------------------------------------------------------------- reading the sheet

class SheetError(Exception):
    """The sheet cannot be used. The text is short and safe to show to an admin."""


@dataclass
class Row:
    car_class: str
    track_key: str
    track_label: str
    patch: Optional[str]
    hotlap: Optional[float]
    pace: List[float]
    calculated: bool


@dataclass
class Sheet:
    rows: List[Row] = field(default_factory=list)
    sheet_date: Optional[date] = None
    skipped: List[Tuple[str, str]] = field(default_factory=list)    # (class, track key) with implausible values
    unassigned: List[str] = field(default_factory=list)             # track names without an assignment
    untitled_blocks: int = 0


MIN_CLASSES = 3
MIN_ROWS = 10                   # assigned tracks per class
MAX_BAD_SHARE = 0.1
MIN_KEPT_SHARE = 0.7            # of the rows stored before
MIN_S, MAX_S = 25.0, 600.0
MAX_PACE_OVER_HOTLAP = 1.08

_TIME = re.compile(r"(?<![\d:.,])(?:0?0:)?(?:(\d{1,2}):)?(\d{1,2})[.,](\d{1,3})(?![\d:.,])")
_LEVEL = re.compile(r"(?<!\d)(10[0-7])\s*%|^\s*(10[0-7])\s*$")
_DATE = re.compile(r"(?<!\d)(20\d\d)[./-](\d{1,2})[./-](\d{1,2})(?!\d)")
_NO_VALUE = re.compile(r"n\s*/\s*a\b", re.I)
_PATCH = re.compile(r"^\s*v?(\d{1,2}\.\d{1,3}\+?)\s*$")


def _seconds(cell: str) -> Optional[float]:
    found = _TIME.search(re.sub(r"calculated\s*:", " ", cell, flags=re.I))
    if not found:
        return None
    minutes, seconds, fraction = found.groups()
    if minutes and int(seconds) >= 60:
        return None
    value = int(minutes or 0) * 60 + int(seconds) + int(fraction) / 10 ** len(fraction)
    return value if MIN_S <= value <= MAX_S else None


def _title(cell: str) -> Optional[str]:
    """The class title in a cell, as in CLASS_TITLES. The sheet writes it with spaces ("L M P 2   E L M S"); its data rows
    carry the class once more ("LMP2elms")."""
    key = re.sub(r"[^A-Z0-9]", "", cell.upper()) if len(cell) <= 40 else ""
    return key if key in CLASS_TITLES else None


def _zone_title(zone: List[List[str]]) -> Optional[str]:
    """The class title nearest above a block's first row; None without a clear one."""
    for row in reversed(zone):
        titles = {t for t in map(_title, row) if t}
        if titles:
            return titles.pop() if len(titles) == 1 else None
    return None


@dataclass
class _Columns:
    track: int
    patch: int
    hotlap: int
    pace: List[int]


def _columns(zone: List[List[str]]) -> Optional[_Columns]:
    """Where the columns are, by the headings above a block; None without the row of percentages."""
    pace: Dict[int, int] = {}
    for row in zone:
        found: Dict[int, int] = {}
        for i, cell in enumerate(row):
            match = _LEVEL.search(cell)
            if match:
                found.setdefault(int(match.group(1) or match.group(2)), i)
        if len(found) == len(PERCENTS):
            pace = found
    if not pace:
        return None
    order = [pace[p] for p in PERCENTS]
    if order != sorted(order):
        return None

    def column(*patterns: str) -> Optional[int]:
        for pattern in patterns:
            for row in reversed(zone):          # the heading nearest to the rows, not a note above the block
                hits = [i for i, cell in enumerate(row[:order[0]]) if re.match(pattern, cell, re.I)]
                if hits:
                    return hits[0] if len(hits) == 1 else None
        return None

    track, patch, hotlap = column(r"tracks?$"), column(r"(game )?patch\b"), column(r"hot ?lap", r"class (average|avg)")
    if track is None or patch is None or hotlap is None or len({track, patch, hotlap}) != 3:
        return None
    return _Columns(track, patch, hotlap, order)


def _plausible(hotlap: Optional[float], pace: List[Optional[float]]) -> bool:
    if any(t is None for t in pace):
        return False
    times = [t for t in pace if t is not None]
    if any(b <= a for a, b in zip(times, times[1:])) or not 1.05 <= times[-1] / times[0] <= 1.09:
        return False
    # the sheet rounds to hundredths
    return hotlap is None or hotlap - 0.02 <= times[0] <= hotlap * MAX_PACE_OVER_HOTLAP


def parse(text: str) -> Sheet:
    """The sheet's CSV -> its checked rows. Raises SheetError when it does not look like the known sheet."""
    try:
        table = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text))]
    except csv.Error as exc:
        raise SheetError(f"not a CSV table ({exc})") from exc
    sheet = Sheet()
    dates = [m for row in table[:10] for cell in row for m in _DATE.finditer(cell)]
    if dates:
        try:
            sheet.sheet_date = date(*(int(part) for part in dates[0].groups()))
        except ValueError:
            pass

    zone: List[List[str]] = []          # the rows since the last row of a block
    columns: Optional[_Columns] = None
    title: Optional[str] = None
    car_class: Optional[str] = None
    blocks: List[str] = []              # classes seen
    keys: set = set()                   # tracks of the current block
    rows: Dict[Tuple[str, str], Row] = {}
    bad: set = set()
    for cells in table:
        # a block's columns: its own headings, else those of the block above
        here = (_columns(zone) if zone else None) or columns
        name = cells[here.track] if here and len(cells) > here.track else ""
        if here is None or len(cells) <= here.pace[-1]:
            zone.append(cells)
            continue
        pace = [_seconds(cells[i]) for i in here.pace]
        if not name or not any(t is not None for t in pace):
            if not (name and venue_for(name) in _VENUES):   # a track without any time still belongs to its block
                zone.append(cells)
            continue
        key = _sheet_key(name)
        if zone or name in keys:
            # Everything after a gap is a new block. Without a title of its own it belongs to no class — its
            # rows must never slip into the class above.
            columns, title, keys = here, _zone_title(zone), set()
            zone = []
            car_class = CLASS_TITLES[title] if title else None
            if title is None:
                sheet.untitled_blocks += 1
            elif car_class is None:
                logger.debug("No class for %s", title)
            elif car_class in blocks:
                raise SheetError(f"two blocks for {car_class}")
            else:
                blocks.append(car_class)
        keys.add(name)
        if car_class is None:
            continue
        if key is None:
            if name not in sheet.unassigned:
                sheet.unassigned.append(name)
            continue
        hot_cell, patch_cell = cells[here.hotlap], cells[here.patch]
        hotlap, patch = _seconds(hot_cell), _PATCH.match(patch_cell)
        # "N/A" and "calculated:": nobody drove it, the source worked it out
        calculated = (hotlap is None or bool(_NO_VALUE.match(patch_cell)) or bool(_NO_VALUE.match(hot_cell))
                      or any("calculated" in cell.lower() for cell in cells))
        # a hotlap cell with something else in it than a time or "N/A" / "calculated" is a changed sheet
        readable = hotlap is not None or not hot_cell or bool(_NO_VALUE.match(hot_cell)) or "calculated" in hot_cell.lower()
        # the class at the end of the row is the cross-check for the title above the block
        named = {CLASS_TITLES[t] for t in map(_title, cells) if t}
        if named - {car_class} or (car_class, key) in rows or (car_class, key) in bad or not readable or not _plausible(hotlap, pace):
            bad.add((car_class, key))
            continue
        rows[car_class, key] = Row(car_class, key, name[:80], patch.group(1) if patch else None, hotlap,
                                   [t for t in pace if t is not None], calculated)
    for pair in bad:
        rows.pop(pair, None)
    sheet.rows, sheet.skipped = list(rows.values()), sorted(bad)
    if columns is None:
        raise SheetError("the column headings were not found")
    _check(sheet, blocks)
    return sheet


def _check(sheet: Sheet, blocks: List[str]) -> None:
    if len(blocks) < MIN_CLASSES:
        raise SheetError(f"only {len(blocks)} class blocks found, at least {MIN_CLASSES} expected")
    if len(sheet.skipped) > MAX_BAD_SHARE * (len(sheet.rows) + len(sheet.skipped)):
        raise SheetError(f"{len(sheet.skipped)} rows with implausible values")
    times = {name: {r.track_key: r.pace[0] for r in sheet.rows if r.car_class == name} for name in blocks}
    for name, found in times.items():
        if len(found) < MIN_ROWS:
            raise SheetError(f"only {len(found)} tracks for {name}, at least {MIN_ROWS} expected")
    # A prototype is quicker than a GT3 on every circuit: swapped titles show here
    for name in ("Hypercar", "LMP2 ELMS", "LMP2 WEC", "LMP3"):
        both = times.get(name, {}).keys() & times.get("GT3", {}).keys()
        if both and statistics.median(times[name][k] / times["GT3"][k] for k in both) >= 1.0:
            raise SheetError(f"{name} is slower than GT3")


# ---------------------------------------------------------------- fetching

def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == "docs.google.com" or host.endswith(".googleusercontent.com"))


class _GoogleOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise SheetError("redirected to an address that is not Google's")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str = CSV_URL) -> str:
    """The CSV text. Only https, only Google's hosts, bounded in time and size."""
    if not _allowed(url):
        raise SheetError("address not allowed")
    request = urllib.request.Request(url, headers={"User-Agent": "Garage16-Server", "Accept": "text/csv"})
    deadline = time.monotonic() + TOTAL_S
    try:
        with urllib.request.build_opener(_GoogleOnly).open(request, timeout=TIMEOUT_S) as answer:
            if "text/csv" not in (answer.headers.get("Content-Type") or "").lower():
                raise SheetError("the answer is not a CSV file")
            data = bytearray()
            while chunk := answer.read1(65536):
                data += chunk
                if len(data) > MAX_BYTES:
                    raise SheetError("the answer is too large")
                if time.monotonic() > deadline:
                    raise SheetError("the download took too long")
    except (OSError, ValueError) as exc:        # URLError, HTTPError and timeouts are OSErrors
        code = getattr(exc, "code", None)
        raise SheetError(f"not reachable ({f'HTTP {code}' if code else type(exc).__name__})") from exc
    except http.client.HTTPException as exc:
        raise SheetError(f"not reachable ({type(exc).__name__})") from exc
    try:
        return bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SheetError("the answer is not UTF-8") from exc


# ---------------------------------------------------------------- storing

def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def store(db: Session, sheet: Sheet, now: Optional[datetime] = None) -> int:
    """Replaces the stored state by this one (no commit). A row whose new values were implausible keeps its old ones."""
    now = now or _now()
    old = {(r.car_class, r.track_key): r for r in
           db.execute(select(ReferenceTime).where(ReferenceTime.source == SOURCE)).scalars()}
    gone = {c for c, _ in old} - {r.car_class for r in sheet.rows}
    if gone:
        raise SheetError(f"no block for {', '.join(sorted(gone))} any more")
    if len(sheet.rows) < MIN_KEPT_SHARE * len(old):
        raise SheetError(f"only {len(sheet.rows)} rows, {len(old)} before")
    for row in sheet.rows:
        entry = old.pop((row.car_class, row.track_key), None)
        if entry is None:
            entry = ReferenceTime(source=SOURCE, car_class=row.car_class, track_key=row.track_key)
            db.add(entry)
        entry.track_label, entry.patch, entry.hotlap = row.track_label, row.patch, row.hotlap
        entry.pace, entry.calculated = row.pace, row.calculated
        entry.sheet_date, entry.fetched_at = sheet.sheet_date, now
    for pair, entry in old.items():
        if pair not in sheet.skipped:
            db.delete(entry)
    return len(sheet.rows)


def _state(db: Session) -> dict:
    entry = db.get(AppSetting, STATE_KEY)
    try:
        value = json.loads(entry.value) if entry else {}
    except ValueError:
        value = {}
    return value if isinstance(value, dict) else {}


def _save_state(db: Session, state: dict) -> None:
    value = json.dumps(state)
    entry = db.get(AppSetting, STATE_KEY)
    if entry is None:
        db.add(AppSetting(key=STATE_KEY, value=value))
    else:
        entry.value = value
    db.commit()


def refresh(db: Session, get: Optional[Callable[[], str]] = None, now: Optional[datetime] = None) -> dict:
    """Fetches, checks and stores the sheet; returns the state it saved. A SheetError ends in the state and the log,
    with the stored times untouched."""
    now = now or _now()
    state = {**_state(db), "checked_at": now.isoformat(timespec="seconds")}
    db.rollback()       # no open transaction (on SQLite: no lock) while the download runs
    try:
        sheet = parse((get or fetch)())
        count = store(db, sheet, now)
    except SheetError as exc:
        db.rollback()
        state.update(ok=False, error=str(exc)[:120])
        logger.warning("Reference times of %s not updated: %s. The last good state stays.", SOURCE_NAME, exc)
    else:
        state.update(ok=True, error=None, good_at=state["checked_at"], rows=count, skipped=len(sheet.skipped),
                     unassigned=len(sheet.unassigned), untitled_blocks=sheet.untitled_blocks)
        logger.info("Reference times of %s: %d stored, implausible: %s, tracks without assignment: %s, blocks without a class: %d",
                    SOURCE_NAME, count, sheet.skipped or "none", ", ".join(sheet.unassigned) or "none", sheet.untitled_blocks)
    _save_state(db, state)      # commits the new rows with it
    return state


def enabled() -> bool:
    return env("REFERENCE_TIMES", "1").strip().lower() not in ("0", "false", "no", "off")


def due(state: dict, now: datetime) -> bool:
    try:
        last = datetime.fromisoformat(state["checked_at"])
    except (KeyError, TypeError, ValueError):
        return True
    return not timedelta(0) <= now - last < (EVERY if state.get("ok") else RETRY)


def cycle(stop: Optional[threading.Event] = None) -> Optional[dict]:
    """The background task's round: fetches when the last run is a day old (after a failure: six hours)."""
    from server.core.database import SessionLocal

    with SessionLocal() as db:
        if (stop is not None and stop.is_set()) or not due(_state(db), _now()):
            return None
        return refresh(db)


def status(db: Session) -> dict:
    """For Admin -> Operations."""
    return {"source": SOURCE_NAME, "enabled": enabled(), **_state(db)}


def references_by_track(db: Session, raw_tracks: Iterable[str]) -> Dict[str, List[ReferenceTime]]:
    """As references(), for several tracks in one query: {raw track: rows}."""
    keys = {raw: track_key(raw) for raw in raw_tracks}
    wanted = {key for key in keys.values() if key is not None}
    rows = db.execute(select(ReferenceTime).where(ReferenceTime.source == SOURCE, ReferenceTime.track_key.in_(wanted))).scalars().all() if wanted else []
    return {raw: [row for row in rows if row.track_key == key] for raw, key in keys.items()}


def references(db: Session, raw_track: str, car_class: Optional[str] = None) -> List[ReferenceTime]:
    """The stored references for LMU's track string (and one class); empty when nothing is clearly assigned."""
    key = track_key(raw_track)
    if key is None:
        return []
    query = select(ReferenceTime).where(ReferenceTime.source == SOURCE, ReferenceTime.track_key == key)
    if car_class is not None:
        query = query.where(ReferenceTime.car_class == car_class)
    return list(db.execute(query).scalars())
