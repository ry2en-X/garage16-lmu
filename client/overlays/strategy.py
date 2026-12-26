"""strategy.py — the race from here on: how far the energy goes, when to stop, how much to fill up, what saves a stop.
The arithmetic is client/strategy/calc.py, the words are client/strategy/texts.py."""

from __future__ import annotations

from client.i18n import N_
from client.overlays.base import Overlay
from client.strategy import texts


class StrategyOverlay(Overlay):
    key = "strategy"
    title = N_("Strategy")
    about = N_("In a race: how many laps energy and fuel last, the pit window, how much to fill up and what saves a stop.")
    size, least, spot = (360, 128), (260, 92), (0.15, 0.39)
    in_pits = True                           # a made-up filling while standing at the pump would be believed

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        self._said = False
        self._colors = {"": p.text, "good": p.valid, "warn": p.gold, "bad": p.signal_text}

        def line(share: float, size: float, kind: str = "body", bold: bool = False) -> int:
            return canvas.create_text(width / 2, height * share, text="", fill=p.text, font=look.font(kind, min(height * size, width * size * 0.36), bold=bold))
        self.lines = (line(0.14, 0.115), line(0.39, 0.15, "display", True), line(0.64, 0.13, "body", True), line(0.87, 0.115))

    def draw(self, view) -> bool:
        if not view.in_car:
            return False
        if not view.every("strategy", 0.5):
            return self._said
        found = view.strategy_advice()
        self._said = found is not None
        if found is None:
            return False
        for item, (text, color) in zip(self.lines, texts.advice_lines(*found)):
            self.set(item, text=text, fill=self._colors[color])
        return True
