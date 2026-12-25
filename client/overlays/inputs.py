"""inputs.py — throttle, brake and steering live, and behind them, pale, what the reference did at the same metres.

The picture is a strip of the track: the upright line is the car, to the left what was driven, to the right what comes
(only of the reference). Both laps are drawn over the distance, so an earlier brake is an earlier brake, whatever the time."""

from __future__ import annotations

from typing import List

from client.i18n import N_
from client.overlays.base import Overlay

BEHIND_M, AHEAD_M = 240.0, 80.0


class InputsOverlay(Overlay):
    key = "inputs"
    title = N_("Inputs")
    about = N_("Throttle, brake and steering, with those of the reference lap at the same place in pale.")
    size, least, spot = (440, 120), (220, 70), (0.5, 0.86)

    def layout(self, width: int, height: int) -> None:
        canvas, p = self.canvas, self.look.palette
        pad = max(round(height * 0.07), 4)
        bar = max(round(height * 0.12), 6)
        gear_size = min(height * 0.42, width * 0.12)
        side = 2 * bar + pad + max(round(gear_size * 0.9), 2 * pad) + 2 * pad         # the bars and the gear on the right
        self.left, self.right = pad, width - side
        self.here = self.left + (self.right - self.left) * BEHIND_M / (BEHIND_M + AHEAD_M)
        self.scale = (self.right - self.left) / (BEHIND_M + AHEAD_M)
        self.top, self.bottom = pad, round(height * 0.64)                            # the pedals
        self.steer_middle, self.steer_reach = height * 0.82, height * 0.18 - pad     # the steering below them
        canvas.create_line(self.left, self.bottom, self.right, self.bottom, fill=p.hairline)
        canvas.create_line(self.left, self.steer_middle, self.right, self.steer_middle, fill=p.hairline)
        thick, thin = max(round(height / 48), 2), max(round(height / 60), 2)
        pale = self.look.pale
        nowhere = (-10, -10, -10, -10)
        self.lines = {}
        for kind, colors, wide in (("reference", (pale(p.muted, 0.7), pale(p.valid_fill), pale(p.signal_text)), thin),
                                   ("live", (p.text, p.valid_fill, p.signal_text), thick)):
            for channel, color in zip(("steering", "throttle", "brake"), colors):
                self.lines[kind, channel] = canvas.create_line(*nowhere, fill=color, width=wide)
        canvas.create_line(self.here, self.top, self.here, height - pad, fill=p.outline)
        x = self.right + pad
        self.bars = {}
        for channel, color in (("brake", p.signal), ("throttle", p.valid_fill)):
            canvas.create_rectangle(x, self.top, x + bar, height - pad, fill=p.raised, width=0)
            fill = canvas.create_rectangle(x, height - pad, x + bar, height - pad, fill=color, width=0)
            mark = canvas.create_rectangle(*nowhere, fill=pale(p.text, 0.75), width=0)
            self.bars[channel] = (fill, mark, x, x + bar)
            x += bar + pad
        self.bar_top, self.bar_bottom = self.top, height - pad
        self.gear = canvas.create_text((x + width - pad) / 2, height / 2, text="", fill=p.text, font=self.look.font("mono", gear_size, bold=True))

    # ------------------------------------------------------------------ drawing

    def _pedal_y(self, share: float) -> float:
        return self.bottom - min(max(share, 0.0), 1.0) * (self.bottom - self.top)

    def _steer_y(self, share: float) -> float:
        return self.steer_middle - min(max(share, -1.0), 1.0) * self.steer_reach     # right = up, as in the LapTime Analyzer

    def _line(self, kind: str, channel: str, points: List[float]) -> None:
        item = self.lines[kind, channel]
        self.set(item, state="normal" if len(points) >= 4 else "hidden")
        if len(points) >= 4:
            self.canvas.coords(item, points)

    def draw(self, view) -> bool:
        if not view.on_track:
            return False
        state, reference = view.state, view.reference
        sign = reference.steer_sign if reference is not None else 1.0
        # steering is shown at the scale of what was needed lately: full lock would be a flat line on a fast track
        widest = max((abs(point[3]) for point in view.trace), default=0.0)
        at = view.reference_dist()
        place = 0
        steering = reference.channels.get("steering") if reference is not None and at is not None else None
        if steering:
            place = int((at - reference.start) / reference.step)
            widest = max(widest, max((abs(v) for v in steering[max(place - 120, 0):place + 41]), default=0.0) / 100.0)
        gain = 1.0 / max(widest * 1.1, 0.15)

        paths = {channel: [] for channel in ("throttle", "brake", "steering")}
        for travelled, throttle, brake, steer in view.trace:
            x = self.here - (view.travelled - travelled) * self.scale
            if x >= self.left:
                paths["throttle"] += (x, self._pedal_y(throttle))
                paths["brake"] += (x, self._pedal_y(brake))
                paths["steering"] += (x, self._steer_y(steer * sign * gain))
        for channel, points in paths.items():
            self._line("live", channel, points)
        self._draw_reference(reference, at, gain)

        for channel, value in (("throttle", state.throttle), ("brake", state.brake)):
            fill, mark, x0, x1 = self.bars[channel]
            tall = self.bar_bottom - self.bar_top
            self.move(fill, x0, round(self.bar_bottom - min(max(value, 0.0), 1.0) * tall), x1, self.bar_bottom)
            wanted = reference.value(channel, at) if reference is not None and at is not None else None
            if wanted is None:
                self.set(mark, state="hidden")
            else:
                y = round(self.bar_bottom - min(max(wanted / 100.0, 0.0), 1.0) * tall)
                self.set(mark, state="normal")
                self.move(mark, x0 - 2, y - 1, x1 + 2, y + 1)
        self.set(self.gear, text="R" if state.gear < 0 else "N" if state.gear == 0 else str(state.gear))
        return True

    def _draw_reference(self, reference, at, gain: float) -> None:
        """Straight from the reference's own points; across the line from the end of the lap to its beginning."""
        channels = reference.channels if reference is not None and at is not None else {}
        for channel in ("throttle", "brake", "steering"):
            values = channels.get(channel)
            points: List[float] = []
            if values:
                step, start, total = reference.step, reference.start, len(values)
                stride = max(round(3.0 / step), 1)
                lengths = (reference.length, 0.0, -reference.length)      # the lap before, this one, the next
                for shift in lengths:
                    first = max(int((at - BEHIND_M + shift - start) / step), 0)
                    last = min(int((at + AHEAD_M + shift - start) / step) + 1, total)
                    first += -first % stride                              # always the same points, or the line would tremble
                    for index in range(first, last, stride):
                        x = self.here + (start + index * step - shift - at) * self.scale
                        if self.left <= x <= self.right:
                            value = values[index] / 100.0
                            points += (x, self._steer_y(value * gain) if channel == "steering" else self._pedal_y(value))
            self._line("reference", channel, points)
