"""server/catalog/catalog.py — canonical class names and track (venue) grouping
.

Why this exists: the leaderboard dropdowns used to be built ONLY from laps
already uploaded, straight from LMU's raw strings. So (a) a class nobody had
driven yet simply didn't exist, (b) LMU's internal class name "Hyper" showed
up as-is, and (c) a track was whatever string LMU sent, with no notion that
"Fuji Speedway" and its layouts belong together and no way to search them.

What this module does — WITHOUT anyone having to enter tracks, cars or
classes by hand:

  * CLASSES: the six known LMU classes always exist (also before a single
    lap was driven), under readable names. `canonical_class(raw)` maps LMU's
    raw string to that name ("Hyper" -> "Hypercar"). A class we don't know
    is kept exactly as LMU sent it and simply appears in the catalog once a
    lap arrives (auto-learn) — nothing is ever dropped.
  * VENUES: a seeded list of tracks (with search keywords) so every known
    track is listed before its first lap. `venue_for(raw_track)` groups LMU's
    raw track strings — including every layout/variant it sends — under one
    venue. A track we don't know becomes its own venue, so it also shows up
    automatically. Layouts are never invented: they are exactly the raw
    strings LMU actually sent, discovered from real laps.
  * Cars are not listed here on purpose: a car is always tied to the class LMU
    reports for it on each lap, so cars and their class assignment are learned
    automatically from uploads.

The seeded lists are best-effort knowledge of LMU's content. A wrong or
missing entry is harmless (an unmatched venue just stays empty; an unknown
track/class is still auto-added) and is a one-line edit below.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional, Tuple

# ---------------------------------------------------------------- classes

# (display name, normalized aliases). Normalization = uppercase, letters and
# digits only, so "LMP2_ELMS", "LMP2 ELMS" and "lmp2elms" are the same key.
# Order = the order shown in the UI (fastest/top class first).
CLASSES: List[Tuple[str, Tuple[str, ...]]] = [
    ("Hypercar", ("HYPER", "HYPERCAR")),
    ("LMP2 WEC", ("LMP2WEC",)),
    # V1.0.9: LMU's bare "LMP2" is the ELMS car (the WEC one is sent as "LMP2_WEC")
    ("LMP2 ELMS", ("LMP2ELMS", "LMP2")),
    ("LMP3", ("LMP3",)),
    ("GTE", ("GTE", "LMGTE")),
    ("GT3", ("GT3", "LMGT3")),
    # V1.1: the Garage 56 Camaro of LMU 1.5. Which of these LMU sends is not confirmed; anything else is learned as before
    ("NASCAR", ("NASCAR", "NASCARCUP", "NASCARGARAGE56", "GARAGE56", "GARAGE56NASCAR", "G56")),
]

_CLASS_BY_ALIAS = {alias: display for display, aliases in CLASSES for alias in aliases}


def normalize_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def canonical_class(raw: Optional[str]) -> Optional[str]:
    """LMU's raw class string -> readable class name. Unknown classes are
    returned unchanged (stripped), so they are learned rather than lost."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    return _CLASS_BY_ALIAS.get(normalize_key(cleaned), cleaned)


def known_class_names() -> List[str]:
    return [display for display, _ in CLASSES]


def class_sort_key(name: str):
    order = {display: i for i, (display, _) in enumerate(CLASSES)}
    return (order.get(name, len(order)), name.lower())


# ----------------------------------------------------------------- venues

# (display name, search keywords). A keyword of 5+ characters matches as a
# substring of the compacted track string; shorter ones ("spa", "cota") must
# equal a whole word, so "spa" doesn't match "Espanya".
VENUES: List[Tuple[str, Tuple[str, ...]]] = [
    ("Bahrain", ("bahrain", "sakhir")),
    ("Barcelona", ("barcelona", "catalunya")),
    ("Le Mans", ("sarthe", "lemans")),
    ("COTA", ("cota", "americas")),
    ("Paul Ricard", ("paulricard", "ricard")),
    ("Daytona", ("daytona",)),
    ("Fuji", ("fuji",)),
    ("Long Beach", ("longbeach",)),
    ("Imola", ("imola", "enzoedino", "enzo")),
    ("Indianapolis", ("indianapolis",)),
    ("Interlagos", ("interlagos", "carlospace")),
    ("Lusail", ("lusail", "qatar")),
    ("Road Atlanta", ("roadatlanta", "michelin")),
    ("Monza", ("monza",)),
    ("Portimão", ("portimao", "algarve")),
    ("Sebring", ("sebring",)),
    # LMU reports each Silverstone layout as its own track ("Silverstone Grand Prix Circuit -
    # ELMS", "Silverstone National Circuit") — one venue with its layouts in the leaderboard
    ("Silverstone", ("silverstone",)),
    ("Spa", ("spa", "francorchamps")),
    ("Watkins Glen", ("watkinsglen", "watkins")),
    ("Laguna Seca", ("lagunaseca", "weathertech")),
]

# V1.0.6 WP-11: the short name above is what every page shows; the full name stands small on the track page
# and is found by the search. client/tracks.py has the same short names (tests/client/test_v106_tracks.py).
VENUE_FULL_NAMES = {
    "Bahrain": "Bahrain International Circuit",
    "Barcelona": "Circuit de Barcelona-Catalunya",
    "Le Mans": "Circuit de la Sarthe (Le Mans)",
    "COTA": "Circuit of the Americas",
    "Paul Ricard": "Circuit Paul Ricard",
    "Daytona": "Daytona International Speedway Road Course",
    "Fuji": "Fuji Speedway",
    "Long Beach": "Grand Prix of Long Beach",
    "Imola": "Imola (Enzo e Dino Ferrari)",
    "Indianapolis": "Indianapolis Road Course",
    "Interlagos": "Interlagos (José Carlos Pace)",
    "Lusail": "Lusail International Circuit",
    "Road Atlanta": "Michelin Raceway Road Atlanta",
    "Monza": "Autodromo Nazionale Monza",
    "Portimão": "Portimão (Algarve)",
    "Sebring": "Sebring International Raceway",
    "Silverstone": "Silverstone",
    "Spa": "Spa-Francorchamps",
    "Watkins Glen": "Watkins Glen International",
    "Laguna Seca": "WeatherTech Raceway Laguna Seca",
}


def venue_full_name(venue: str) -> str:
    """The long name of a venue ("Le Mans" -> "Circuit de la Sarthe (Le Mans)"); an unknown venue is its own full name."""
    return VENUE_FULL_NAMES.get(venue, venue)


def _compact(text: str) -> str:
    """Lowercase, accents folded, letters and digits only."""
    import unicodedata

    folded = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", folded.lower())


def _tokens(text: str) -> set:
    import unicodedata

    folded = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return {t for t in re.split(r"[^a-z0-9]+", folded) if t}


def _keyword_matches(keyword: str, compact: str, tokens: set) -> bool:
    if len(keyword) >= 5:
        return keyword in compact
    return keyword in tokens


def venue_for(raw_track: str) -> str:
    """The venue a raw LMU track string belongs to. Unknown tracks are their
    own venue (auto-learn), spelled exactly as LMU sent them."""
    cleaned = (raw_track or "").strip()
    compact, tokens = _compact(cleaned), _tokens(cleaned)
    for display, keywords in VENUES:
        if any(_keyword_matches(k, compact, tokens) for k in keywords):
            return display
    return cleaned


# V1.0.5 WP-E: words that say nothing about WHICH layout a raw track string is
_LAYOUT_NOISE = {
    "circuit", "international", "internacional", "nazionale", "autodromo", "autodrom", "raceway", "speedway",
    "grand", "prix", "gp", "road", "course", "de", "la", "le", "of", "the", "do", "di", "des", "du", "and", "e",
}


def layout_label(raw_track: str) -> str:
    """V1.0.5 WP-E: the short layout name of a raw LMU track string, "" for the plain/main layout.

    "Silverstone Grand Prix Circuit - WEC/ELMS" -> "WEC/ELMS" (text after " - "), "Silverstone National
    Circuit" -> "National", "Circuit de la Sarthe Mulsanne" -> "Mulsanne", "Bahrain Paddock Circuit" ->
    "Paddock"; "Circuit de la Sarthe" / "Bahrain International Circuit" -> "". A track the catalog
    does not know is its own venue and has no layout label."""
    cleaned = (raw_track or "").strip()
    venue = venue_for(cleaned)
    if not cleaned or venue == cleaned:
        return ""
    if " - " in cleaned:
        return cleaned.rsplit(" - ", 1)[1].strip()
    known = _tokens(venue) | _tokens(venue_full_name(venue))
    for display, keywords in VENUES:
        if display == venue:
            known |= set(keywords)
    words = [w for w in re.split(r"[\s_]+", cleaned) if w]
    rest = [w for w in words if not (_tokens(w) <= (known | _LAYOUT_NOISE)) or not _tokens(w)]
    return " ".join(rest)


def track_display_name(raw_track: str, venue_layout_count: int = 1) -> str:
    """V1.0.5 WP-E: the one name every page shows for a raw track string: the venue name; where the
    venue has several layouts that were driven, with the layout as an addition ("Silverstone · WEC")."""
    venue = venue_for(raw_track)
    layout = layout_label(raw_track) if venue_layout_count > 1 else ""
    return f"{venue} · {layout}" if layout else venue


def short_track_name(raw_track: str) -> str:
    """V1.0.6 WP-11: the short name where no database is at hand (Discord, session report, client window):
    the short venue name, plus the layout whenever the raw string has one ("Silverstone · WEC")."""
    venue = venue_for(raw_track)
    layout = layout_label(raw_track)
    return f"{venue} · {layout}" if layout else venue


def known_venue_names() -> List[str]:
    return [display for display, _ in VENUES]


def venue_matches_query(venue: str, layouts: Iterable[str], query: str) -> bool:
    """Search: does `query` (any case, accents/punctuation ignored) match the
    venue's name, its search keywords, or any of its layout names?

    Typed-search semantics: a query of 5+ letters/digits matches anywhere in a
    name ("fuji speed" finds Fuji Speedway; "le mans" finds the Sarthe), while
    a SHORT query must match the START of a word — "fu" finds Fuji and "spa"
    finds Spa-Francorchamps, but "spa" does not match "Espanya"."""
    q = _compact(query)
    if not q:
        return True
    texts = [venue, venue_full_name(venue), *layouts]
    for display, keywords in VENUES:
        if display == venue:
            texts.extend(keywords)
    for text in texts:
        if len(q) >= 5 and q in _compact(text):
            return True
        if any(token.startswith(q) for token in _tokens(text)):
            return True
    return False


def track_matches_query(raw_track: str, query: str) -> bool:
    """For the 'find my laps at ...' filter: substring on the raw name OR on
    the venue it belongs to — so typing "fuji" finds every Fuji layout."""
    return venue_matches_query(venue_for(raw_track), [raw_track], query)
