"""stint.py — the running stint: its pace against the levels of Ohne Speed, its consistency, the fuel per lap.

A stint begins after the pits (and with a new session). Clean laps only: driven from the line, not in or out of the pits,
counted by LMU; laps slower than 107 % of the median are left out, as in the Stint Analyzer. The level is the one of the
stint's median against the race pace (never a best lap), with the limits of server/references/ohne_speed.py; the consistency
is the Stint Analyzer's (spread around the trend, from 4 laps)."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from statistics import median
from typing import List, Optional, Sequence
from urllib.parse import urlsplit

from client.gui.status import format_time
from client.i18n import N_, language, t
from client.overlays.base import Overlay
from client.overlays.shared import NOT_FROM_LINE, OUT_LAP, PITS

OUTLIER = 1.07
CONSISTENCY_LAPS = 4
LEVEL_LAPS = 3                  # fewer say nothing about a pace
SETTLE_S = 1.5
LMU_LATE_S, SAME_LAP_S = 20.0, 0.5
# server/references/ohne_speed.py (PERCENTS 100 … 107, SOURCE_NAME); the address of the source comes from the server
LEVELS = ("Alien", "Competitive", "Good", "Good", "Midpack", "Midpack", "Tail-ender", "Offline")
SOURCE_NAME = "Ohne Speed"


def source_address(pace) -> Optional[str]:
    """The address of the source as the server sent it — only https on docs.google.com is ever opened."""
    address = pace.get("url") if isinstance(pace, dict) else None
    if not isinstance(address, str):
        return None
    parts = urlsplit(address)
    return address if parts.scheme == "https" and parts.netloc == "docs.google.com" else None


def pace_level(seconds: float, steps: Sequence[float]) -> Optional[dict]:
    """As server race_pace_level: {"level", "next_level", "seconds_to_next"}."""
    if len(steps) != len(LEVELS) or seconds <= 0:
        return None
    limits = {name: limit for name, limit in zip(LEVELS, steps)}           # the slowest step of a level counts
    names = list(limits)
    at = next((i for i, name in enumerate(names) if seconds <= limits[name] + 1e-6), len(names) - 1)
    better = names[at - 1] if at else None
    return {"level": names[at], "next_level": better, "seconds_to_next": seconds - limits[better] if better else None}


def consistency(times: Sequence[float]) -> Optional[float]:
    """1.4826 × the median distance from the Theil–Sen trend (web/js/stints/stats.js detrendedSpread)."""
    if len(times) < CONSISTENCY_LAPS:
        return None
    slope = median((times[j] - times[i]) / (j - i) for i in range(len(times)) for j in range(i + 1, len(times)))
    start = median(value - slope * i for i, value in enumerate(times))
    rest = [value - (start + slope * i) for i, value in enumerate(times)]
    middle = median(rest)
    return 1.4826 * median(abs(value - middle) for value in rest)


@dataclass(frozen=True)
class Lap:
    time: float
    fuel: Optional[float]           # litres used
    energy: Optional[float]         # % of the virtual energy used
    wear: Optional[tuple] = None    # % of the tread used, per tyre: FL, FR, RL, RR (V1.2.1)


def wear_of(state) -> Optional[tuple]:
    """Tread left of the four tyres, 0..1, None when LMU does not say."""
    wear = tuple(getattr(state, name, math.nan) for name in ("wear_fl", "wear_fr", "wear_rl", "wear_rr"))
    return wear if all(0.0 <= value <= 1.0 + 1e-6 for value in wear) and max(wear) > 0 else None


@dataclass(frozen=True)
class Summary:
    laps: int
    median: float
    spread: Optional[float]
    fuel: Optional[float]
    energy: Optional[float]


class StintTracker:
    def __init__(self) -> None:
        self.laps: List[Lap] = []
        self._context = self._last = None
        self._clean = False
        self._start: tuple = (math.nan, math.nan, None)
        self._waiting = False             # for LMU's own time of the last lap

    def feed(self, state) -> None:
        last, self._last = self._last, state
        if last is None or state.context_serial != self._context:
            self._context, self.laps, self._waiting, self._clean = state.context_serial, [], False, False
            return
        if state.lap_serial != last.lap_serial:
            if self._clean and last.count_lap_flag == 2 and not math.isnan(state.lap_time):
                # the lap clock at the line: both laps' clocks and LMU's time between the two states
                seconds = last.lap_time + (state.et - last.et) - state.lap_time
                self.laps.append(Lap(seconds, self._used(self._start[0], last.fuel, 1.0), self._used(self._start[1], last.virtual_energy, 100.0),
                                     self._worn(self._start[2], wear_of(last))))
                self._waiting = True
            self._clean = not math.isnan(state.lap_time)
            self._start = (state.fuel, state.virtual_energy, wear_of(state))
        if state.hidden & PITS:
            self.laps, self._waiting, self._clean = [], False, False
        if state.hidden & (PITS | OUT_LAP | NOT_FROM_LINE):
            self._clean = False
        elif state.invalidated and state.lap_time > SETTLE_S:
            self._clean = False
        if self._waiting and self.laps:
            if abs(state.last_lap_time - self.laps[-1].time) <= SAME_LAP_S:        # LMU writes it a little later
                self.laps[-1], self._waiting = replace(self.laps[-1], time=state.last_lap_time), False
            elif not state.lap_time < LMU_LATE_S:
                self._waiting = False

    @staticmethod
    def _used(before: float, after: float, scale: float) -> Optional[float]:
        used = (before - after) * scale
        return used if used > 0.001 else None                 # NaN, a refill or a car without it

    @staticmethod
    def _worn(before: Optional[tuple], after: Optional[tuple]) -> Optional[tuple]:
        """Per tyre; None when LMU says nothing or a tyre got better (changed, mended)."""
        if before is None or after is None:
            return None
        worn = tuple((old - new) * 100.0 for old, new in zip(before, after))
        return worn if all(0.0 <= value < 50.0 for value in worn) and max(worn) > 0 else None

    def summary(self) -> Optional[Summary]:
        if not self.laps:
            return None
        limit = median(lap.time for lap in self.laps) * OUTLIER
        clean = [lap for lap in self.laps if lap.time <= limit]
        fuel = [lap.fuel for lap in clean if lap.fuel is not None]
        energy = [lap.energy for lap in clean if lap.energy is not None]
        return Summary(len(clean), median(lap.time for lap in clean), consistency([lap.time for lap in clean]),
                       median(fuel) if fuel else None, median(energy) if energy else None)


def source_text(pace: dict) -> str:
    """Source, patch and date of the race pace — always shown with it."""
    parts = [SOURCE_NAME, t("patch {0}", pace["patch"]) if pace.get("patch") else t("patch not stated")]
    day = str(pace.get("as_of") or "")
    if len(day) == 10:
        parts.append(t("as of {0}", f"{day[8:]}.{day[5:7]}.{day[:4]}" if language() == "de" else day))
    if pace.get("calculated"):
        parts.append(t("calculated"))
    return " · ".join(parts)


class StintOverlay(Overlay):
    key = "stint"
    title = N_("Stint")
    about = N_("The pace of the running stint against the levels of Ohne Speed, its consistency and the fuel per lap.")
    size, least, spot = (330, 128), (240, 92), (0.14, 0.60)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        self._said = False

        def line(share: float, size: float, color: str, kind: str = "body", bold: bool = False) -> int:
            return canvas.create_text(width / 2, height * share, text="", fill=color,
                                      font=look.font(kind, min(height * size, width * size * 0.39), bold=bold))
        self.head = line(0.11, 0.11, p.muted)
        self.level = line(0.31, 0.13, p.text, "display", True)
        self.pace = line(0.52, 0.125, p.text, "mono")
        self.fuel = line(0.70, 0.115, p.text)
        self.from_ = line(0.90, 0.092, p.muted)

    def draw(self, view) -> bool:
        if not view.on_track:
            return False
        if not view.every("stint", 0.5):
            return self._said
        summary = view.stint.summary()
        self._said = summary is not None
        if summary is None:
            return False
        pace = view.extra.get("race_pace")
        level = None
        steps = pace.get("steps") if isinstance(pace, dict) else None
        if isinstance(steps, list) and all(isinstance(step, (int, float)) for step in steps):
            level = pace_level(summary.median, steps)
        self.set(self.head, text=t("Stint · 1 clean lap") if summary.laps == 1 else t("Stint · {0} clean laps", summary.laps))
        if level is None:
            self.set(self.level, text="")
            self.set(self.from_, text=t("No reference times for this track and class"))
        else:
            if summary.laps < LEVEL_LAPS:
                text = t("Level from {0} clean laps", LEVEL_LAPS)
            elif level["next_level"] is None:
                text = level["level"]
            else:
                text = f"{level['level']}   " + t("{0} s to {1}", f"{level['seconds_to_next']:.2f}", level["next_level"])
            self.set(self.level, text=text)
            self.set(self.from_, text=source_text(pace))
        spread = "" if summary.spread is None else f"   ±{summary.spread:.2f} s"
        self.set(self.pace, text=t("Median {0}", format_time(round(summary.median, 2))[:-1]) + spread)
        used = [f"{summary.fuel:.2f} l" if summary.fuel is not None else "", f"{summary.energy:.1f} % VE" if summary.energy is not None else ""]
        used = " · ".join(filter(None, used))
        self.set(self.fuel, text=t("{0} per lap", used) if used else "")
        return True
