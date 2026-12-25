"""The Ohne Speed sheet in small, as CSV: its real structure (22.12.2026: seven blocks, all heading rows, the helper
columns at the right), a part of its tracks and invented times, but for the three hotlaps the V1.1 brief names."""
from __future__ import annotations

import csv
import io

WIDTH = 27
TRACKS = {"Bahrain (wec)": 1.111, "Bahrain (paddock)": 0.8, "Circuit de la Sarthe": 2.2, "Circuit de la Sarthe (straight)": 2.05,
          "Fuji (chicane)": 0.95, "Fuji (classic)": 0.9, "Imola": 0.96, "Monza": 1.0, "Monza (curvagrande)": 0.93, "Paul Ricard": 1.15,
          "Paul Ricard (1A v2)": 1.08, "Qatar": 1.06, "Silverstone (GP)": 1.1, "Silverstone (International)": 0.6, "Spa": 1.3}
# title, class at the end of each row, invented time for Monza, has the headings "Class avgW" / "Fastest car"
BLOCKS = (("L M G T 3", "LMGT3", 110.0, True, True), ("L M H", "LMH", 94.22, True, True), ("L M P 3", "LMP3", 102.0, False, True),
          ("L M P 2   E L M S", "LMP2elms", 96.0, False, False), ("L M P 2   W E C", "LMP2wec", 98.0, False, False),
          ("N A S C A R", "NASCAR", 112.0, True, True), ("G T E", "GTE", 107.0, True, True))
KNOWN = {("LMH", "Monza"): 94.22, ("LMP2elms", "Imola"): 90.0, ("LMH", "Bahrain (wec)"): 104.65}
CALCULATED = {("NASCAR", "Fuji (classic)"), ("GTE", "Silverstone (GP)")}
CLASSES = 7                     # those Garage16 has


def _row(**cells) -> list:
    row = [""] * WIDTH
    for at, value in cells.items():
        row[int(at[1:])] = value
    return row


def clock(seconds: float) -> str:
    seconds = round(seconds, 2)
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


def line(track: str, tag: str, hotlap: float, patch: str = "1.4+", calculated: bool = False) -> list:
    pace = [clock(hotlap * 1.005 * p / 100) for p in range(100, 108)]
    if calculated:
        middle = ["N/A", "calculated:", *pace, "", "0:00.00", "", "#DIV/0!"]
    else:
        middle = [patch, clock(hotlap), *pace, "Some Car (v1.5)", clock(hotlap - 0.2), "-0.20%", clock(hotlap + 0.1)]
    return [track + tag, track, *middle, tag, "9", *["100%"] * 8, "30%"]


def table(date: str = "2026.12.22") -> list:
    rows = [_row(c1="You can contact me on my channel:", c5="https://example.org/"), _row(c1=f"Last updated: {date}. 10:28 CET"),
            _row(c2="Thanks for the source for laptimes:", c3="A", c12="ACC spreadsheet"),
            _row(c4="IF consistent, the following percentages more or less means:", c12="AC EVO spreadsheet")]
    for i, (title, tag, base, average, car) in enumerate(BLOCKS):
        rows += [_row()] if i else []
        rows += [_row(c4=title, c21="Treshold"),
                 _row(c3="Hotlap/Q", c4="R a c e   p a c e", c18="1%", c19="1%", c20="48%", c25="33%", c26="50%"),
                 _row(c4="Alien", c5="Competitive", c6="Good", c8="Midpack", c10="Tail-ender", c11="Offline", c21="Data readiness"),
                 ["", "Track", "Patch", "Class avgW" if average else "", "~100%", *(f"{p}%" for p in range(101, 108)),
                  *(["Fastest car", "Laptime", "Best/Avg"] if car else [""] * 3), "", "", "",
                  "0.5+", "1.0+", "1.1+", "1.2+", "1.2+", "1.24+", "1.3 +", "1.4+", "1.5+"]]
        rows += [line(t, tag, KNOWN.get((tag, t), base * f), calculated=(tag, t) in CALCULATED) for t, f in TRACKS.items()]
    return rows


def text(rows: list) -> str:
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue()


def is_data(row: list) -> bool:
    return len(row) == WIDTH and bool(row[0])


def find(rows: list, tag: str, track: str) -> list:
    """The row of `track` in the block of `tag` (to change it in place)."""
    return next(row for row in rows if row[0] == track + tag)
