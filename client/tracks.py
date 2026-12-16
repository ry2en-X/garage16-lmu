"""client/tracks.py — the short track name for the window ("Le Mans", "Spa"), from LMU's own string.

LMU reports "Circuit de la Sarthe" or "Silverstone Grand Prix Circuit - WEC/ELMS"; the website shows a
readable venue name for it (server/catalog/catalog.py). The client has its own small copy of that table:
no request to the server, so the name is there offline and from the first frame on. The keywords must
stay the server's — tests/client/test_v106_tracks.py compares both tables. A track that is not listed is
shown exactly as LMU sent it.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Tuple

# (name in the window, search keywords as in server/catalog/catalog.py VENUES)
VENUES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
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
    ("Silverstone", ("silverstone",)),
    ("Spa", ("spa", "francorchamps")),
    ("Watkins Glen", ("watkinsglen", "watkins")),
    ("Laguna Seca", ("lagunaseca", "weathertech")),
)
_NOISE = {
    "circuit", "international", "internacional", "nazionale", "autodromo", "autodrom", "raceway", "speedway",
    "grand", "prix", "gp", "road", "course", "de", "la", "le", "of", "the", "do", "di", "des", "du", "and", "e",
}
# Words of the venues' full names that are no layout ("Spa-Francorchamps", "José Carlos Pace")
_VENUE_WORDS = {
    "Bahrain": {"bahrain", "sakhir"}, "Le Mans": {"sarthe", "mans", "lemans", "24", "heures"},
    "COTA": {"americas", "cota"}, "Paul Ricard": {"paul", "ricard"}, "Fuji": {"fuji"},
    "Imola": {"imola", "enzo", "dino", "ferrari"}, "Interlagos": {"interlagos", "jose", "carlos", "pace"},
    "Lusail": {"lusail", "qatar"}, "Monza": {"monza"}, "Portimão": {"portimao", "algarve"},
    "Sebring": {"sebring"}, "Silverstone": {"silverstone"}, "Spa": {"spa", "francorchamps"},
    "Barcelona": {"barcelona", "catalunya"}, "Daytona": {"daytona"}, "Long Beach": {"long", "beach"},
    "Indianapolis": {"indianapolis"}, "Road Atlanta": {"michelin", "atlanta"}, "Watkins Glen": {"watkins", "glen"},
    "Laguna Seca": {"weathertech", "laguna", "seca"},
}


def _words(text: str) -> list:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return [w for w in re.split(r"[^a-z0-9]+", folded) if w]


def _layout(raw: str, venue: str) -> str:
    if " - " in raw:
        return raw.rsplit(" - ", 1)[1].strip()
    known = _NOISE | _VENUE_WORDS[venue]
    return " ".join(w for w in re.split(r"[\s_]+", raw) if w and not set(_words(w)) <= known)


@lru_cache(maxsize=64)
def short_track_name(raw: str) -> str:
    """"Circuit de la Sarthe" -> "Le Mans", "Silverstone National Circuit" -> "Silverstone · National"."""
    cleaned = (raw or "").strip()
    words = _words(cleaned)
    compact = "".join(words)
    for name, keywords in VENUES:
        if any((k in compact) if len(k) >= 5 else (k in words) for k in keywords):
            layout = _layout(cleaned, name)
            return f"{name} · {layout}" if layout else name
    return cleaned
