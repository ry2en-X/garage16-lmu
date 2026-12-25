"""next_corner.py — before a corner the reference's braking point, gear and lowest speed, after it what it cost.

The braking point told is known as soon as the corner is over; the time only when the next braking zone is reached, because
the lap analysis counts a corner up to there (corners.py)."""

from __future__ import annotations

from typing import Optional

from client.i18n import N_, t
from client.overlays.base import Overlay
from client.overlays.corners import Result
from client.overlays.delta import delta_text

RESULT_S = 6.0                # this long the finished corner is told
APPROACH_M = 150.0            # the bar fills over this distance before the braking point
WORTH_M = 3.0                 # braking points closer than this are the same (measurement)
TOO_EARLY_S = 0.02


def brake_text(result: Result) -> str:
    """"8 m too early" and the like; empty when the braking point was the reference's."""
    diff = result.brake_diff
    if diff is None or abs(diff) < WORTH_M:
        return ""
    metres = round(abs(diff))
    if diff > 0:
        return t("braked {0} m later", metres)
    if result.loss is not None and result.loss > TOO_EARLY_S:
        return t("braked {0} m too early", metres)
    return t("braked {0} m earlier", metres)


def result_text(result: Result) -> str:
    loss = "" if result.loss is None else f"{delta_text(result.loss)} s"
    return " · ".join(part for part in (t("Corner {0}", result.n), loss, brake_text(result)) if part)


def next_corner(corners, dist: float) -> Optional[int]:
    """The index of the corner whose apex comes next."""
    if not corners:
        return None
    return next((i for i, corner in enumerate(corners) if corner.apex > dist), 0)


class NextCornerOverlay(Overlay):
    key = "next_corner"
    title = N_("Next corner")
    about = N_("Before a corner: braking point, gear and lowest speed of the reference lap. After it: what you lost or won there.")
    size, least, spot = (300, 112), (190, 72), (0.18, 0.13)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        pad = max(round(height * 0.08), 4)
        small = look.font("body", min(height * 0.14, width * 0.052))
        self.left, self.right = pad, width - pad
        self.bar_top, self.bar_bottom = height * 0.64, height * 0.69
        self.name = canvas.create_text(pad, height * 0.14, text="", anchor="w", fill=p.muted, font=small)
        self.distance = canvas.create_text(width - pad, height * 0.14, text="", anchor="e", fill=p.text, font=small)
        self.figures = canvas.create_text(width / 2, height * 0.42, text="", fill=p.text, font=look.font("mono", min(height * 0.24, width * 0.09), bold=True))
        self.track = canvas.create_rectangle(self.left, self.bar_top, self.right, self.bar_bottom, fill=p.raised, width=0)
        self.bar = canvas.create_rectangle(self.left, self.bar_top, self.left, self.bar_bottom, fill=p.muted, width=0)
        self.last = canvas.create_text(width / 2, height * 0.85, text="", fill=p.muted, font=look.font("body", min(height * 0.135, width * 0.047)))

    def draw(self, view) -> bool:
        reference, p = view.reference, self.look.palette
        if reference is None or not reference.corners or not view.comparable:
            return False
        dist = view.state.dist
        index = next_corner(reference.corners, dist)
        corner = reference.corners[index]
        away = lambda metre: metre - dist + (reference.length if metre < dist and corner.apex <= dist else 0.0)  # noqa: E731
        braking = None if corner.brake is None else away(corner.brake)
        if view.every("next_corner", 0.1):
            self.set(self.name, text=t("Corner {0}", index + 1))
            if braking is None:
                where = t("no braking · apex in {0} m", _rounded(away(corner.apex)))
            elif braking > 5.0:
                where = t("braking point in {0} m", _rounded(braking))
            elif braking > -15.0:
                where = t("braking point")
            else:
                where = t("apex in {0} m", _rounded(away(corner.apex)))
            self.set(self.distance, text=where)
            gear = "" if corner.gear is None else t("Gear {0}", corner.gear) + "  "
            self.set(self.figures, text=f"{gear}{corner.speed:.0f} km/h")
        share = 0.0 if braking is None else min(max(1.0 - braking / APPROACH_M, 0.0), 1.0)
        self.move(self.bar, self.left, self.bar_top, round(self.left + share * (self.right - self.left)), self.bar_bottom)
        self.set(self.bar, fill=p.signal if share >= 1.0 else p.muted)
        result = view.corners.latest
        if result is None or result.loss is not None and view.now - result.at > RESULT_S:
            self.set(self.last, text="")
        else:
            loss = result.loss
            color = p.muted if loss is None or abs(loss) < 0.005 else p.valid if loss < 0 else p.signal_text
            self.set(self.last, text=result_text(result), fill=color)
        return True


def _rounded(metres: float) -> int:
    step = 10 if metres >= 100.0 else 5
    return int(max(round(metres / step), 0) * step)
