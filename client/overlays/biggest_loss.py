"""biggest_loss.py — after a lap the one corner that cost the most (corners.py: the same figures as the lap analysis).

Only for a lap driven from the line in one go with every corner measured; otherwise "the most" would mean nothing."""

from __future__ import annotations

from client.i18n import N_, t
from client.overlays.base import Overlay
from client.overlays.delta import delta_text
from client.overlays.next_corner import brake_text

SHOW_S = 15.0                 # after the line
WORTH_S = 0.05                # a corner that cost less is not worth looking at while driving


class BiggestLossOverlay(Overlay):
    key = "biggest_loss"
    title = N_("Biggest time loss")
    about = N_("After a lap: the one corner that cost the most against the reference lap.")
    size, least, spot = (260, 92), (170, 62), (0.82, 0.13)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        self.head = canvas.create_text(width / 2, height * 0.17, text=t("Biggest time loss"), fill=p.muted,
                                       font=look.font("body", min(height * 0.16, width * 0.06)))
        self.figures = canvas.create_text(width / 2, height * 0.50, text="", fill=p.text, font=look.font("mono", min(height * 0.29, width * 0.092), bold=True))
        self.detail = canvas.create_text(width / 2, height * 0.83, text="", fill=p.text, font=look.font("body", min(height * 0.16, width * 0.06)))

    def draw(self, view) -> bool:
        worst = view.corners.worst
        if worst is None or worst.loss < WORTH_S or view.now - worst.at > SHOW_S or not view.on_track:
            return False
        self.set(self.figures, text=f"{t('Corner {0}', worst.n)}  {delta_text(worst.loss)} s")
        self.set(self.detail, text=brake_text(worst))
        return True
