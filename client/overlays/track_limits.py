"""track_limits.py — a warning before places where the driver has lost laps himself, and "this lap does not count".

"Does not count" is only ever LMU's own word (its invalidation flag, or its flag not to count the lap or its time); steps
and penalties alone send a lap to review on Garage16, so they are not told as a verdict. The places come with the reference
laps (server/api/v1/overlays.py): where the lap file shows the car off the track ("exact"), or only where LMU reported it,
which is a few seconds later, so there the warning starts earlier and ends before that point."""

from __future__ import annotations

import math
from typing import Optional

from client.i18n import N_, t
from client.overlays.base import Overlay
from client.overlays.shared import NOT_FROM_LINE, OUT_LAP, PITS

SETTLE_S = 1.5                              # LMU may clear the flags of the lap before a few frames late
EXACT_M, REPORTED_M = (250.0, 0.0), (450.0, 50.0)          # warn from this far ahead of the place down to this


def why_not_counted(view) -> Optional[str]:
    """The reason when LMU does not count the running lap, else None."""
    state = view.state
    if not view.on_track or state.hidden & (PITS | OUT_LAP | NOT_FROM_LINE) or math.isnan(state.lap_time) or state.lap_time < SETTLE_S:
        return None
    if state.invalidated:
        reason = t("LMU has declared it invalid")
    elif state.count_lap_flag == 0:
        reason = t("LMU counts neither lap nor time")
    elif state.count_lap_flag == 1:
        reason = t("LMU does not count its time")
    else:
        return None
    return f"{reason} ({t('track limits')})" if state.steps > view.lap_steps else reason


def place_ahead(view) -> Optional[tuple]:
    """(metres to go, laps lost there) of the next place to warn of now."""
    if not view.comparable:
        return None
    reference, dist, best = view.reference, view.state.dist, None
    for place in view.extra.get("track_limits") or ():
        try:
            ahead = float(place["at"]) - dist
            far, near = EXACT_M if place.get("exact") else REPORTED_M
            laps = int(place["laps"])
        except (KeyError, TypeError, ValueError):
            continue
        if ahead < near and reference is not None and reference.length > 0:
            ahead += reference.length                  # just behind the line
        if near <= ahead <= far and (best is None or ahead < best[0]):
            best = ahead, laps
    return best


class TrackLimitsOverlay(Overlay):
    key = "track_limits"
    title = N_("Track limits")
    about = N_("A warning before places where you have lost laps yourself, and at once when the running lap does not count.")
    size, least, spot = (330, 74), (220, 50), (0.5, 0.24)

    def layout(self, width: int, height: int) -> None:
        canvas, look, p = self.canvas, self.look, self.look.palette
        self._told = ""
        self.edge = canvas.create_rectangle(0, 0, max(round(width * 0.02), 4), height, fill=p.signal, width=0)
        self.head = canvas.create_text(width / 2, height * 0.34, text="", fill=p.text, font=look.font("display", min(height * 0.3, width * 0.064), bold=True))
        self.detail = canvas.create_text(width / 2, height * 0.74, text="", fill=p.muted, font=look.font("body", min(height * 0.2, width * 0.045)))

    def draw(self, view) -> bool:
        p = self.look.palette
        reason = why_not_counted(view)
        place = place_ahead(view) if reason is None else None
        if reason is not None:
            self.set(self.head, text=t("Lap does not count"), fill=p.signal_text)
            self.set(self.detail, text=reason)
        elif place is not None:
            ahead, laps = place
            if view.every("track_limits", 0.2) or self._told != "place":
                metres = int(round(ahead / 10.0)) * 10
                self.set(self.head, text=t("Track limits in {0} m", metres) if metres >= 20 else t("Track limits ahead"), fill=p.text)
                self.set(self.detail, text=t("a lap lost here before") if laps == 1 else t("{0} laps lost here before", laps))
        self._told = "reason" if reason is not None else "place" if place is not None else ""
        return bool(self._told)
