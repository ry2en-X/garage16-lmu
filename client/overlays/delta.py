"""delta.py — the time difference to the reference at this point of the track, live."""

from __future__ import annotations

from client.gui.status import format_time
from client.i18n import N_, t
from client.overlays.base import Overlay
from client.overlays.settings import SOURCE_LABELS

RANGE_S = 1.0               # the bar is full at this difference
NUMBER_EVERY_S = 0.1


def delta_text(seconds: float) -> str:
    sign = "−" if round(seconds, 2) < 0 else "+" if round(seconds, 2) > 0 else ""
    return f"{sign}{abs(seconds):.2f}"


class DeltaOverlay(Overlay):
    key = "delta"
    title = N_("Delta")
    about = N_("Faster or slower than the reference lap at this point of the track.")
    size, least, spot = (220, 96), (130, 58), (0.5, 0.12)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        pad = max(round(height * 0.08), 3)
        self.bar_top, self.bar_bottom = height * 0.60, height * 0.72
        self.left, self.middle, self.right = pad, width / 2, width - pad
        self.track = canvas.create_rectangle(self.left, self.bar_top, self.right, self.bar_bottom, fill=p.raised, width=0)
        self.bar = canvas.create_rectangle(self.middle, self.bar_top, self.middle, self.bar_bottom, fill=p.muted, width=0)
        self.zero = canvas.create_rectangle(self.middle - 1, self.bar_top - 2, self.middle + 1, self.bar_bottom + 2, fill=p.text, width=0)
        self.number = canvas.create_text(self.middle, height * 0.30, text="", fill=p.text,
                                         font=look.font("mono", min(height * 0.44, width * 0.24), bold=True))
        self.caption = canvas.create_text(self.middle, height * 0.86, text="", fill=p.muted, font=look.font("body", min(height * 0.15, width * 0.07)))
        self.message = canvas.create_text(self.middle, height / 2, text="", fill=p.text, width=width - 2 * pad, justify="center",
                                          font=look.font("body", min(height * 0.18, width * 0.08)))

    def _say(self, text: str) -> None:
        for item in (self.track, self.bar, self.zero, self.number, self.caption):
            self.set(item, state="hidden" if text else "normal")
        self.set(self.message, text=text)

    def draw(self, view) -> bool:
        reference, p = view.reference, self.look.palette
        if reference is None:
            if not view.on_track or view.loading:
                return False
            self._say(t("No reference lap yet"))
            return True
        delta = view.delta()
        if delta is None:
            return False
        self._say("")
        color = p.text if abs(delta) < 0.005 else p.valid if delta < 0 else p.signal_text
        reach = min(abs(delta) / RANGE_S, 1.0) * (self.right - self.middle)
        # ahead: to the right in green; behind: to the left in red
        self.move(self.bar, *((self.middle, self.bar_top, round(self.middle + reach), self.bar_bottom) if delta < 0 else
                              (round(self.middle - reach), self.bar_top, self.middle, self.bar_bottom)))
        self.set(self.bar, fill=p.valid_fill if delta < 0 else p.signal)
        if view.every("delta", NUMBER_EVERY_S):
            self.set(self.number, text=delta_text(delta), fill=color)
            self.set(self.caption, text=f"{t(SOURCE_LABELS.get(view.source, ''))}  {format_time(reference.lap_time)}")
        return True
