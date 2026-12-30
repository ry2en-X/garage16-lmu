"""live.py — the tracker together with the two files, for the overlay process: what an overlay asks while driving."""

from __future__ import annotations

import time
from typing import Optional

from client.overlays.shared import text
from client.strategy import calc, figures as figures_module, store
from client.strategy.tracker import SessionTracker


def names_of(context) -> tuple:
    """(track, car) of shared.CONTEXT_FIELDS, as the history names them."""
    return text(context.track_name), text(context.vehicle_model) or text(context.vehicle_name)


class LiveStrategy:
    def __init__(self) -> None:
        self.tracker = SessionTracker()
        self.files = store.Files()
        self.track = self.car = ""
        self._answer: Optional[tuple] = None
        self._again = 0.0

    def feed(self, state) -> None:
        self.tracker.feed(state)

    def know(self, context) -> None:
        self.track, self.car = names_of(context)
        self.tracker.track_length = float(context.track_length)

    def figures(self) -> figures_module.Figures:
        self.files.look(self.track, self.car)
        return figures_module.choose(self.files.rules, self.files.kept, self.tracker, key=store.combination(self.track, self.car))

    def advice(self) -> Optional[tuple]:
        """(Advice, Figures) in a race, None otherwise."""
        if not self.tracker.race:
            return None
        begin = time.monotonic()
        if begin < self._again:
            return self._answer
        found = self.figures()
        advice = figures_module.advice(found, self.tracker)
        took = time.monotonic() - begin
        # a 24-hour race on tyres that get slower takes a third of a second to work out: never more than 5 % of the time
        self._again = begin + 20 * took if took > 0.025 else 0.0
        self._answer = None if advice is None else (advice, found)
        return self._answer


def example() -> tuple:
    """For the preview and the edit mode."""
    use = calc.Use(108.9, 4.75, 2.78)
    race = calc.Race(60.0)
    now = calc.Now(0.6, 58.0, 36.0, 2350.0, None, 0, 1200.0)
    return calc.advise(race, use, now, tank=110.0), figures_module.Figures(use, tank=110.0, race=race)
