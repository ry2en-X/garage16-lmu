"""strategy.py — the race from here on: how far the energy goes, when to stop, how much to fill up, what saves a stop.
The arithmetic is client/strategy/calc.py, the words are client/strategy/texts.py."""

from __future__ import annotations

from client.i18n import N_
from client.overlays.base import Overlay
from client.strategy import texts


class StrategyOverlay(Overlay):
    key = "strategy"
    title = N_("Strategy")
    about = N_("In a race: how many laps energy and fuel last, the pit window, how much to fill up, how long the car stands for what, and what saves a stop.")
    size, least, spot = (370, 172), (270, 126), (0.155, 0.38)
    in_pits = True                           # a made-up filling while standing at the pump would be believed

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        self._said = False
        self._colors = {"": p.text, "good": p.valid, "warn": p.gold, "bad": p.signal_text}

        def line(share: float, size: float, kind: str = "body", bold: bool = False) -> tuple:
            pixels = min(height * size, width * size * 0.42)
            return canvas.create_text(width / 2, height * share, text="", fill=p.text, font=look.font(kind, pixels, bold=bold)), kind, pixels, bold
        self.lines = (line(0.1, 0.088), line(0.27, 0.118, "display", True), line(0.45, 0.1, "body", True), line(0.61, 0.088), line(0.76, 0.088),
                      line(0.91, 0.088, "body", True))

    def _fitting(self, text: str, kind: str, pixels: float, bold: bool):
        """The line's font, smaller when the text is wider than the window (German is longer than English)."""
        font = self.look.font(kind, pixels, bold)
        room = self.width * 0.95
        wide = font.measure(text)
        return font if wide <= room else self.look.font(kind, pixels * room / wide, bold)

    def draw(self, view) -> bool:
        if not view.in_car:
            return False
        if not view.every("strategy", 0.5):
            return self._said
        found = view.strategy_advice()
        self._said = found is not None
        if found is None:
            return False
        for (item, kind, pixels, bold), (text, color) in zip(self.lines, texts.advice_lines(*found)):
            self.set(item, text=text, fill=self._colors[color], font=self._fitting(text, kind, pixels, bold))
        return True
