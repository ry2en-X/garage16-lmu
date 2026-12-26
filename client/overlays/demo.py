"""demo.py — a made-up moment on track: for the preview in the settings and for the windows in edit mode (LMU may be closed)."""

from __future__ import annotations

import math
from functools import lru_cache

from client.overlays.corners import Corner, Result
from client.overlays.reference import Reference
from client.overlays.settings import SOURCES
from client.overlays.shared import STATE_FIELDS, Block
from client.overlays.stint import Lap
from client.overlays.view import View
from client.strategy.live import example

LENGTH, STEP = 2400.0, 2.0
CORNERS = ((420.0, 90.0, 3, 0.55), (900.0, 150.0, 5, -0.30), (1500.0, 75.0, 2, 0.75), (2050.0, 170.0, 5, 0.25))   # apex, km/h, gear, steering
TOP_KMH = 265.0
HERE = 1455.0                 # braking for the third corner


def _lap(shift: float, share: float) -> dict:
    """Speed, pedals and steering over the distance; `shift` metres later than the reference, `share` of its brake."""
    channels = {"speed": [], "throttle": [], "brake": [], "steering": [], "gear": []}
    for index in range(int(LENGTH / STEP)):
        dist = index * STEP - shift
        apex, slow, gear, steer = min(CORNERS, key=lambda corner: abs(dist - corner[0]))
        away = dist - apex
        speed = min(math.sqrt(slow ** 2 + (-away * 520.0 if away < 0 else away * 190.0)), TOP_KMH)
        braking = -115.0 < away < -8.0 and speed < TOP_KMH
        channels["speed"].append(speed)
        channels["brake"].append(share * min((away + 115.0) / 8.0, 1.0) * min((-8.0 - away) / 70.0, 1.0) * 100.0 if braking else 0.0)
        channels["throttle"].append(min(max((away - 6.0) / 45.0, 0.0), 1.0) * 100.0 if away > 0 else 100.0 if away < -125.0 else 0.0)
        channels["steering"].append(steer * 60.0 * math.exp(-(away / 45.0) ** 2))
        channels["gear"].append(gear if abs(away) < 60 else 7)
    return channels


@lru_cache(maxsize=1)
def reference() -> Reference:
    channels = _lap(0.0, 0.9)
    times = [0.0]
    for speed in channels["speed"][1:]:
        times.append(times[-1] + STEP / (speed / 3.6))
    corners = tuple(Corner(apex, apex - 115.0, slow, gear) for apex, slow, gear, _ in CORNERS)
    return Reference(0, 107.321, 0.0, STEP, times, channels, driver_name="", length=LENGTH, corners=corners, _speeds=(70.0, 70.0),
                     x=[index * STEP for index in range(len(times))], y=[0.0] * len(times))        # a straight line, to be left of


STATE_TYPE = Block(bytes(1024), 0, "State", STATE_FIELDS).type


class DemoView(View):
    """Always the same moment: 0.18 s ahead, braking a little later than the reference."""

    def __init__(self, source: str) -> None:
        super().__init__()
        driven, lap = _lap(6.0, 1.0), reference()
        for index in range(int((HERE - 300) / STEP), int(HERE / STEP) + 1):
            dist = index * STEP
            values = {field: 0 for field, _ in STATE_FIELDS}
            values.update(et=100.0 + dist / 60.0, dist=dist, lap_time=lap.time_at(dist) - 0.18, speed=driven["speed"][index] / 3.6,
                          throttle=driven["throttle"][index] / 100, brake=driven["brake"][index] / 100, steering=driven["steering"][index] / 100,
                          gear=4, pos_x=dist, pos_z=0.8, lap=7, session=10, count_lap_flag=2, lap_serial=1, context_serial=1, fuel=52.0, last_lap_time=107.8)
            self.take(STATE_TYPE(**values), 0.0)
        self.source = source
        self.use({key: lap for key, _ in SOURCES}, extra={"track_limits": [{"at": HERE + 120.0, "exact": True, "laps": 3}],
                                                    "goal": {"target_time": 107.0},
                                                    "race_pace": {"steps": [107.3, 108.4, 109.5, 110.5, 111.6, 112.7, 113.7, 114.8], "patch": "1.4+", "as_of": "2026-12-22"}})
        self.stint.laps = [Lap(seconds, 3.1, 2.4) for seconds in (109.4, 108.9, 109.2, 108.8, 109.1)]
        self.corners.latest = Result(2, 0.12, -8.0, 0.0)
        self.corners.worst = Result(3, 0.31, -12.0, 0.0)

    def strategy_advice(self) -> tuple:
        return example()

    def every(self, name: str, seconds: float) -> bool:
        return True
