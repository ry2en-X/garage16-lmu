"""target.py — the lap time the running lap is heading for, against the driver's goal for this track and car.

Heading for = the reference lap's time plus the delta here (the Delta overlay's figure), so it is the finished lap time
if the rest is driven as the reference drove it. The goal is the one set on the website, loaded with the reference laps."""

from __future__ import annotations

from typing import Optional

from client.gui.status import format_time
from client.i18n import N_, t
from client.overlays.base import Overlay
from client.overlays.delta import delta_text

NUMBER_EVERY_S = 0.5


def goal_of(view) -> Optional[float]:
    goal = view.extra.get("goal")
    value = goal.get("target_time") if isinstance(goal, dict) else None
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


class TargetOverlay(Overlay):
    key = "target"
    title = N_("Goal")
    about = N_("The lap time you are heading for, against your goal for this track and car.")
    size, least, spot = (250, 92), (170, 62), (0.82, 0.27)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        self.head = canvas.create_text(width / 2, height * 0.17, text=t("Expected lap time"), fill=p.muted,
                                       font=look.font("body", min(height * 0.15, width * 0.055)))
        self.figures = canvas.create_text(width / 2, height * 0.50, text="", fill=p.text, font=look.font("mono", min(height * 0.36, width * 0.13), bold=True))
        self.detail = canvas.create_text(width / 2, height * 0.83, text="", fill=p.muted, font=look.font("body", min(height * 0.17, width * 0.062)))

    def draw(self, view) -> bool:
        goal, delta = goal_of(view), view.delta()
        if not view.comparable:
            return False
        p, heading = self.look.palette, None if delta is None else view.reference.lap_time + delta
        if view.every("target", NUMBER_EVERY_S):
            self.set(self.figures, text="–" if heading is None else format_time(round(heading, 2))[:-1])      # hundredths: it is a forecast
            if goal is None:
                self.set(self.detail, text=t("No goal for this track and car"), fill=p.muted)
            elif heading is None:
                self.set(self.detail, text=t("No reference lap yet") if not view.loading else t("Goal {0}", format_time(goal)), fill=p.muted)
            else:
                gap = heading - goal
                self.set(self.detail, text=f"{t('Goal {0}', format_time(goal))}   {delta_text(gap)} s",
                         fill=p.valid if round(gap, 2) <= 0 else p.signal_text)     # as it reads
        return goal is not None or heading is not None
