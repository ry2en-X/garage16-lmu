"""
discord_bot/lookup.py — V1.0.6 WP-5: track and car names for the bot's slash commands.

Two jobs, both free of Discord types so they are testable without a Discord connection:

  * the suggestions of the autocomplete of `track` and `car` (/pb, /wr, /teambest, /leaderboard):
    at most 25, shown with the short name, the value sent is what the query needs;
  * turning what a person typed (also a short name, a part of a name, any case) into the one track
    and the one car the query needs — or saying that several match, so the bot asks instead of guessing.

The names come from the laps that count for the leaderboards (the same laps the bot's answers use),
so nothing is offered that the bot would not show anyway. One query fills a small cache that lives
CACHE_SECONDS; a key press never asks the database.
"""

from __future__ import annotations

import time
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.catalog.catalog import venue_for, venue_full_name, venue_matches_query
from server.catalog.display import track_display_map
from server.core.models import Lap
from server.laps.official import official_filter

CACHE_SECONDS = 60
MAX_CHOICES = 25            # Discord's limit for one autocomplete answer
MAX_LEN = 100               # Discord's limit for the name and the value of a choice
MAX_ASKED = 8               # how many candidates the "which one?" answer lists


def fold(text: Optional[str]) -> str:
    """Lowercase, accents folded, letters and digits only ("Spa-Francorchamps" -> "spafrancorchamps")."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return "".join(ch for ch in plain if ch.isalnum())


def _words(text: str) -> List[str]:
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    word, out = "", []
    for ch in plain:
        if ch.isalnum():
            word += ch
        elif word:
            out.append(word)
            word = ""
    if word:
        out.append(word)
    return out


def _clip(text: str, limit: int = MAX_LEN) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass
class Entry:
    value: str          # what the query needs (the track string LMU sent / the car model)
    label: str          # what a person reads
    laps: int = 0
    aliases: Tuple[str, ...] = ()     # more names that find it (the venue of a track)

    def texts(self) -> Tuple[str, ...]:
        return (self.label, self.value) + self.aliases


@dataclass
class Catalog:
    tracks: List[Entry] = field(default_factory=list)
    cars: List[Entry] = field(default_factory=list)                          # every car
    cars_by_track: Dict[str, List[Entry]] = field(default_factory=dict)      # track value -> its cars


def build_catalog(db: Session) -> Catalog:
    """One grouped query over the official laps (+ the display names of the tracks)."""
    rows = db.execute(
        select(Lap.track_name, func.coalesce(Lap.car_model, Lap.car_name), func.count(Lap.id))
        .where(official_filter())
        .group_by(Lap.track_name, func.coalesce(Lap.car_model, Lap.car_name))
    ).all()
    rows = [(t, c, int(n)) for t, c, n in rows if t and c]
    display = track_display_map(db, [t for t, _c, _n in rows])
    track_laps: Dict[str, int] = {}
    car_laps: Dict[str, int] = {}
    per_track: Dict[str, Dict[str, int]] = {}
    for track, car, laps in rows:
        track_laps[track] = track_laps.get(track, 0) + laps
        car_laps[car] = car_laps.get(car, 0) + laps
        per_track.setdefault(track, {})[car] = laps

    def entries(counts: Dict[str, int], label=lambda v: v, aliases=lambda v: ()) -> List[Entry]:
        items = [Entry(value=v, label=label(v), laps=n, aliases=aliases(v)) for v, n in counts.items()]
        items.sort(key=lambda e: (-e.laps, e.label.lower()))
        return items

    tracks = entries(track_laps, label=lambda v: display.get(v) or v, aliases=lambda v: (venue_for(v), venue_full_name(venue_for(v))))
    # two raw strings with the same short name: add the raw string so the two can be told apart
    seen: Dict[str, int] = {}
    for entry in tracks:
        seen[entry.label] = seen.get(entry.label, 0) + 1
    for entry in tracks:
        if seen[entry.label] > 1 and entry.value != entry.label:
            entry.label = f"{entry.label} ({entry.value})"
    return Catalog(
        tracks=tracks,
        cars=entries(car_laps),
        cars_by_track={t: entries(cars) for t, cars in per_track.items()},
    )


class CatalogCache:
    """The catalog, rebuilt at most every `seconds`. `loaded_at` is the time of the last build."""

    def __init__(self, seconds: float = CACHE_SECONDS):
        self.seconds = seconds
        self.catalog: Optional[Catalog] = None
        self.loaded_at = 0.0

    def fresh(self, now: Optional[float] = None) -> bool:
        return self.catalog is not None and (now if now is not None else time.monotonic()) - self.loaded_at < self.seconds

    def store(self, catalog: Catalog, now: Optional[float] = None) -> Catalog:
        self.catalog = catalog
        self.loaded_at = now if now is not None else time.monotonic()
        return catalog


# ------------------------------------------------------------------------------------ matching

def _rank(entry: Entry, text: str) -> Optional[int]:
    """0 = the typed text IS a name of the entry, 1 = starts one, 2 = starts a word of one,
    3 = is inside one (a short text only counts at the start of a word, like the site's search);
    None = no match."""
    q = fold(text)
    if not q:
        return 3
    best: Optional[int] = None

    def take(rank: int) -> None:
        nonlocal best
        if best is None or rank < best:
            best = rank

    for i, name in enumerate(entry.texts()):
        f = fold(name)
        if not f:
            continue
        if f == q:
            if i < 2:               # the label or the value itself
                return 0
            take(1)                 # only the venue: every layout of it fits equally
            continue
        if f.startswith(q):
            take(1)
        elif any(w.startswith(q) for w in _words(name)):
            take(2)
        elif len(q) >= 4 and q in f:
            take(3)
    if best is None and entry.aliases and venue_matches_query(entry.aliases[0], [entry.value], text):
        take(3)            # the catalog's search words ("le mans" finds the Sarthe)
    return best


def matches(entries: List[Entry], text: str) -> List[Entry]:
    """The entries that fit `text`, best fit first, then the most driven."""
    ranked = [(r, e) for e in entries if (r := _rank(e, text)) is not None]
    ranked.sort(key=lambda p: (p[0], -p[1].laps, p[1].label.lower()))
    return [e for _r, e in ranked]


def suggest(entries: List[Entry], text: str) -> List[Tuple[str, str]]:
    """[(name, value)] for the autocomplete: ≤ 25, name and value ≤ 100 characters."""
    out: List[Tuple[str, str]] = []
    for entry in matches(entries, text):
        if len(entry.value) > MAX_LEN or not entry.value:
            continue                # a value that long cannot be sent back
        out.append((_clip(entry.label), entry.value))
        if len(out) >= MAX_CHOICES:
            break
    return out


@dataclass
class Pick:
    """What a typed text became: `entry` (one match), `many` (several: ask), or neither (unknown)."""
    entry: Optional[Entry] = None
    many: List[Entry] = field(default_factory=list)


def resolve(entries: List[Entry], text: str) -> Pick:
    if not fold(text):
        return Pick()           # nothing to go by (empty, or only signs): not a name
    found = matches(entries, text)
    if not found:
        return Pick()
    if len(found) == 1:
        return Pick(entry=found[0])
    exact = [e for e in found if _rank(e, text) == 0]
    if len(exact) == 1:
        return Pick(entry=exact[0])
    return Pick(many=exact if len(exact) > 1 else found)


def car_entries(catalog: Catalog, track_value: Optional[str]) -> List[Entry]:
    """The cars driven on that track, or every car when no track is known."""
    if track_value and track_value in catalog.cars_by_track:
        return catalog.cars_by_track[track_value]
    return catalog.cars


def asked(kind: str, text: str, many: List[Entry]) -> str:
    """The answer when `text` fits several tracks or cars."""
    shown = [f"`{_clip(e.label, 60)}`" for e in many[:MAX_ASKED]]
    more = f" … and {len(many) - MAX_ASKED} more" if len(many) > MAX_ASKED else ""
    return (f"“{_clip(text, 60)}” fits several {kind}s: " + ", ".join(shown) + more
            + ". Pick one from the suggestions (or type more of the name) and run the command again.")
