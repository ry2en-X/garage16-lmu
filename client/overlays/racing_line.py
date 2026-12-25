"""racing_line.py — how far the car is left or right of the line the reference lap drove, in metres.

The reference's line is the one the LapTime Analyzer draws (GET /analysis/compare, the map: a point every 2 m). The car's
world position is put into the same plan view (mirrored where the analysis found the recording mirrored) and measured to
the nearest piece of the line around the same lap distance, as server/analysis/racing_line.line_offset does. Without a
decided orientation there is no left and right, so nothing is shown (reference.compact keeps no line then)."""

from __future__ import annotations

from typing import Optional

from client.i18n import N_, t
from client.overlays.base import Overlay

WINDOW_M = 50.0           # server: LINE_WINDOW_M
FURTHEST_M = 15.0         # server: LINE_MAX_OFFSET_M — further off is not "another line"
SCALE_M = 3.0             # the mark is at the edge from here
ON_LINE_M = 0.15


def offset_to_line(reference, dist: float, pos_x: float, pos_z: float) -> Optional[float]:
    """Metres, + = the car is LEFT of the reference line (seen in driving direction); None when that cannot be said."""
    xs, ys = reference.x, reference.y
    if xs is None or ys is None or len(xs) != len(ys) or len(xs) < 3:
        return None
    px, py = -pos_x if reference.mirrored else pos_x, pos_z
    centre = int(round((dist - reference.start) / reference.step))
    reach = int(WINDOW_M / reference.step) + 1
    first, last = max(centre - reach, 0), min(centre + reach, len(xs) - 1)
    if first >= last:
        return None
    nearest = min(range(first, last + 1), key=lambda i: (xs[i] - px) ** 2 + (ys[i] - py) ** 2)
    best = None
    for a in (nearest - 1, nearest):
        if a < 0 or a + 1 >= len(xs):
            continue
        sx, sy = xs[a + 1] - xs[a], ys[a + 1] - ys[a]
        length = sx * sx + sy * sy
        if length <= 0:
            continue
        share = min(max(((px - xs[a]) * sx + (py - ys[a]) * sy) / length, 0.0), 1.0)
        dx, dy = px - (xs[a] + share * sx), py - (ys[a] + share * sy)
        away = (dx * dx + dy * dy) ** 0.5
        if best is None or away < best[0]:
            best = away, sx * dy - sy * dx
    if best is None or best[0] > FURTHEST_M:
        return None
    return best[0] if best[1] > 0 else -best[0]


class RacingLineOverlay(Overlay):
    key = "racing_line"
    title = N_("Racing line")
    about = N_("How many metres you are left or right of the line of the reference lap.")
    size, least, spot = (240, 74), (160, 50), (0.5, 0.72)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        pad = max(round(width * 0.05), 4)
        self.middle, self.reach = width / 2, width / 2 - pad
        self.top, self.bottom = height * 0.62, height * 0.84
        line = (self.top + self.bottom) / 2
        canvas.create_line(pad, line, width - pad, line, fill=p.hairline, width=max(round(height / 30), 2))
        canvas.create_rectangle(self.middle - 1, self.top, self.middle + 1, self.bottom, fill=p.muted, width=0)          # the reference's line
        self.mark = canvas.create_rectangle(0, 0, 0, 0, fill=p.text, width=0)
        self.number = canvas.create_text(self.middle, height * 0.32, text="", fill=p.text, font=look.font("mono", min(height * 0.33, width * 0.1), bold=True))

    def draw(self, view) -> bool:
        reference = view.reference
        if reference is None or not view.comparable:
            return False
        offset = offset_to_line(reference, view.state.dist, view.state.pos_x, view.state.pos_z)
        if offset is None:
            return False
        x = round(self.middle - min(max(offset / SCALE_M, -1.0), 1.0) * self.reach)      # left of the line: left on screen
        half = max(round(self.reach * 0.035), 3)
        self.move(self.mark, x - half, self.top, x + half, self.bottom)
        if view.every("racing_line", 0.1):
            metres = f"{abs(offset):.1f}"
            text = t("on the line") if abs(offset) < ON_LINE_M else t("{0} m left", metres) if offset > 0 else t("{0} m right", metres)
            self.set(self.number, text=text)
        return True
