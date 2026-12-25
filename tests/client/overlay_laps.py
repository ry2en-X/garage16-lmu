"""Simulated laps (tests/helpers/reference_lap.py) as the overlays see them live, and as the lap analysis sees them recorded."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from client.lmu.structs import TelemInfoV01
from client.overlays import corners as corners_module
from client.overlays import reference as ref
from client.overlays.live import LiveLap
from client.overlays.shared import Area
from client.overlays.view import View
from client.telemetry.reader import Frame
from tests.helpers.reference_lap import TRACK_M, Corner, record, simulate

# the driven lap and the reference: small differences, one braking much too early, one much later with a slow exit
PAIRS = {
    "close": ([Corner(812.37, 118.0), Corner(2033.9, 171.0), Corner(3301.15, 92.0)], [Corner(824.61, 118.0), Corner(2041.2, 178.0), Corner(3301.15, 92.0)]),
    "early": ([Corner(760.0, 112.0), Corner(1975.0, 150.0), Corner(3301.15, 92.0)], [Corner(830.0, 122.0), Corner(2045.0, 180.0), Corner(3305.0, 92.0)]),
    "late": ([Corner(852.0, 100.0), Corner(2050.0, 185.0), Corner(3330.0, 75.0)], [Corner(812.0, 122.0), Corner(2035.0, 170.0), Corner(3295.0, 98.0)]),
}


def analysed(tmp_path, lap, name, phase):
    """The recording of a lap as the server loads it."""
    from server.analysis.telemetry_analysis import load_lap

    path = tmp_path / f"{name}.parquet"
    record(lap, phase=phase).to_parquet(path)
    return load_lap(path, list(ref.CHANNELS))


def reference_from(tmp_path, lap, lap_id=7):
    """The reference as the client builds it from the server's two answers."""
    from dataclasses import replace

    from server.analysis.comparison import _compute_comparison
    from server.api.v1.overlays import corners_of

    series = analysed(tmp_path, lap, "reference", 0.37)
    row = SimpleNamespace(lap_time=lap.lap_time, sector_times=[], client_version="1.1.0")
    answer = _compute_comparison(series, None, row, None, list(ref.CHANNELS), float(series.dist[0]), float(series.dist[-1]), ref.STEP_M, ref.MAX_POINTS)
    built = ref.build(ref.compact(answer, {"lap_id": lap_id, "lap_time": lap.lap_time}), lap.length)
    return replace(built, corners=corners_module.parse(corners_of(series))), series


class Car:
    """Frame by frame through the client's live.LiveLap, as the telemetry loop feeds it (50 Hz, lap distance at 5 Hz)."""

    def __init__(self, track=TRACK_M, session=5):
        self.live, self.tele, self.track = LiveLap(), TelemInfoV01(), track
        self.session = SimpleNamespace(track_name=b"Test", session=session, lap_dist=track)
        self.clock, self.number, self.frames = 1000.0, 2, 0
        self.fuel, self.energy = 80.0, 1.0
        self.scoring = dict(lap_dist=0.0, in_pits=False, last_lap_time=0.0, count_lap_flag=2)
        area = Area.create()
        self.type = area.state.type
        area.close()

    def frame(self, dist, speed, *, brake=0.0, throttle=0.0, gear=6, invalidated=0, steps=0, fuel=60.0, virtual_energy=0.0, pos=(0.0, 0.0), **scoring):
        tele = self.tele
        self.clock += 0.02
        if self.frames % 10 == 0 or dist < self.scoring["lap_dist"] - 500:
            self.scoring["lap_dist"] = dist
        self.frames += 1
        self.scoring.update(scoring)
        tele.elapsed_time, tele.local_vel.z, tele.lap_number = self.clock, -speed, self.number
        tele.unfiltered_brake, tele.unfiltered_throttle, tele.gear = brake, throttle, gear
        tele.lap_invalidated, tele.track_limits_steps, tele.fuel, tele.virtual_energy = invalidated, steps, fuel, virtual_energy
        tele.pos.x, tele.pos.z = pos
        values = self.live.feed(Frame(telemetry=tele, scoring=SimpleNamespace(**self.scoring), session=self.session))
        return self.type._make(values)

    def run_up(self, lap, seconds=2.0):
        speed = float(lap.v[0])
        for moment in np.arange(-seconds, 0.0, 0.02):
            yield self.frame(self.track + float(moment) * speed, speed)

    def lap(self, lap, burn=0.0, drain=0.0, **what):
        """One whole lap from the line; the clock stands so that the next lap follows without a gap.
        `burn` litres and `drain` (share of the virtual energy) are used up over the lap."""
        for moment in np.arange(0.0, lap.lap_time, 0.02):
            share = moment / lap.lap_time
            yield self.frame(float(np.interp(moment, lap.t, lap.d)), float(np.interp(moment, lap.t, lap.v)),
                             brake=float(np.interp(moment, lap.t, lap.brake)), throttle=float(np.interp(moment, lap.t, lap.throttle)),
                             fuel=self.fuel - burn * share, virtual_energy=max(self.energy - drain * share, 0.0), **what)
        self.number += 1
        self.fuel, self.energy = self.fuel - burn, self.energy - drain


def view_of(reference, source="my_best"):
    view = View()
    view.use({source: reference})
    view.source = source
    return view


def pair(name, length=TRACK_M):
    driven, other = PAIRS[name]
    return simulate(length, driven), simulate(length, other)
