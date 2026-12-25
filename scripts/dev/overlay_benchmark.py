"""What do the overlays cost? A made-up car is driven in real time through the client's real telemetry loop, once without and
once with the overlay process, and both are measured. Needs a screen (or xvfb-run); no LMU, no server.

    xvfb-run -a -s "-screen 0 1920x1080x24" python -m scripts.dev.overlay_benchmark --seconds 40

lost = telemetry frames of the game (50 a second) that are missing in the recorded samples. Must be the same without overlays."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from client.lmu.structs import TelemInfoV01, VehicleScoringInfoV01
from client.telemetry.reader import Frame, LMUSharedMemoryReader

GAME_HZ, SCORING_EVERY = 50.0, 10
TRACK_M = 5200.0


class Game(LMUSharedMemoryReader):
    """LMU's place in the telemetry loop: what read() answers follows the clock on the wall."""

    def __init__(self):
        super().__init__()
        from tests.helpers.reference_lap import Corner, simulate

        self.lap = simulate(TRACK_M, [Corner(900, 95), Corner(1900, 150), Corner(3000, 80), Corner(4300, 120)])
        self.begin = time.perf_counter() + 2.0                     # two seconds before the line
        self.tele, self.scoring = TelemInfoV01(), VehicleScoringInfoV01()
        self.tele.vehicle_name, self.tele.vehicle_model = b"Test Car #1", b"Test Car"
        self.scoring.count_lap_flag, self.scoring.veh_filename, self.scoring.vehicle_class = 2, b"TEST_CAR", b"Hyper"
        self.session = SimpleNamespace(track_name=b"Test Ring", session=5, ambient_temp=20.0, track_temp=30.0, lap_dist=TRACK_M, current_et=0.0)
        self.ended, self.asked = False, []

    def open(self):
        self._view = SimpleNamespace(close=lambda: None)

    def reopen(self):
        pass

    def game_version(self):
        return 1

    def read_vehicle_catalog(self):
        return []

    def read(self):
        if self.ended:
            raise SystemExit                                       # ends the telemetry loop's thread
        number = int((time.perf_counter() - self.begin) * GAME_HZ) if time.perf_counter() >= self.begin else -int((self.begin - time.perf_counter()) * GAME_HZ) - 1
        moment, lap, tele = number / GAME_HZ, self.lap, self.tele
        laps, inside = divmod(moment, lap.lap_time)
        at = lambda values: float(np.interp(inside, lap.t, values))                  # noqa: E731
        tele.elapsed_time, tele.lap_number = 100.0 + moment, int(laps) + 2
        tele.local_vel.z, tele.unfiltered_throttle, tele.unfiltered_brake = -at(lap.v), at(lap.throttle), at(lap.brake)
        tele.unfiltered_steering, tele.gear, tele.engine_rpm = 0.5 * np.sin(at(lap.d) / 150.0), 1 + int(at(lap.v) / 12), 7000.0
        scored = (number // SCORING_EVERY) * SCORING_EVERY / GAME_HZ
        self.scoring.lap_dist = min(float(np.interp(scored % lap.lap_time, lap.t, lap.d)), TRACK_M)
        self.scoring.last_lap_time = lap.lap_time
        tele.pos.x, tele.pos.z = self.scoring.lap_dist, 0.8 * np.sin(at(lap.d) / 90.0)          # beside the reference's straight line
        tele.fuel, tele.virtual_energy = 90.0 - 3.0 * moment / lap.lap_time, 1.0 - 0.03 * moment / lap.lap_time
        self.asked.append(time.perf_counter())
        return Frame(TelemInfoV01.from_buffer_copy(tele), VehicleScoringInfoV01.from_buffer_copy(self.scoring), self.session)


def store_reference(lap) -> None:
    """The same lap as "Garage16 Best" on this PC, as if the server had sent it."""
    from client.config import ClientConfig, CONFIG_PATH
    from client.overlays.reference import FORMAT, Key, Store

    config = ClientConfig("http://127.0.0.1:9", "token", "secret")
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(vars(config)), encoding="utf-8")
    grid = np.arange(0.0, TRACK_M, 2.0)
    channels = {"speed": np.interp(grid, lap.d, lap.v) * 3.6, "throttle": np.interp(grid, lap.d, lap.throttle) * 100, "brake": np.interp(grid - 15, lap.d, lap.brake) * 100,
                "steering": 50 * np.sin(grid / 150.0), "gear": np.full(len(grid), 4.0)}
    store = Store.for_config(config)
    store.keep({"format": FORMAT, "lap_id": 1, "lap_time": lap.lap_time, "own": False, "driver_name": "Test", "start": 0.0, "step": 2.0, "first": 0,
                "times": np.interp(grid, lap.d, lap.t).tolist(), "channels": {key: values.tolist() for key, values in channels.items()},
                "steer_sign": 1.0, "x": grid.tolist(), "y": [0.0] * len(grid), "mirrored": False})
    corners = [{"apex": corner.brake_at + 90.0, "brake": corner.brake_at, "speed": corner.release_kmh, "gear": 3} for corner in lap.corners]
    extra = {"goal": {"target_time": lap.lap_time}, "track_limits": [{"at": corner.brake_at, "exact": True, "laps": 2} for corner in lap.corners],
             "race_pace": {"steps": [lap.lap_time + step for step in range(8)], "patch": "1.4+", "as_of": "2026-12-22"}}
    store.write_index(Key("Test Ring", "Test Car #1", "TEST_CAR", "Test Car"),
                      {"garage16_best": {"lap_id": 1, "lap_time": lap.lap_time, "corners": corners}, "my_best": {"lap_id": 1, "corners": corners}}, extra)


class Run:
    """`seconds` of driving through client.main.telemetry_loop. every(second, manager): called once a second."""

    def __init__(self, folder: Path, shown: tuple, seconds: float, every=lambda second, manager: None):
        from client.main import telemetry_loop
        from client.overlays.manager import OverlayManager
        from client.overlays.settings import GARAGE16_BEST, OverlaySettings
        from client.telemetry.recorder import LapRecorder

        self.game, self.samples, self.states = Game(), [], []
        store_reference(self.game.lap)
        recorder = LapRecorder(data_dir=str(folder))
        self.saved = []
        recorder.save = lambda lap: (self.saved.append(lap), None)[1]
        manager = self.manager = OverlayManager()
        manager.change(OverlaySettings(shown=shown, source=GARAGE16_BEST))
        app = SimpleNamespace(push=lambda update: None)
        from client.telemetry import parser as parser_module

        build, seen = parser_module.LapParser._build_sample, self.samples

        def sample(parser, frame):
            made = build(parser, frame)
            seen.append(frame.telemetry.elapsed_time)
            return made
        parser_module.LapParser._build_sample = sample
        thread = threading.Thread(target=telemetry_loop, args=(app, recorder), kwargs={"reader": self.game, "overlays": manager}, daemon=True)
        cpu, began = time.process_time(), time.perf_counter()
        thread.start()
        try:
            for second in range(int(seconds)):
                time.sleep(max(began + second + 1 - time.perf_counter(), 0))
                status = manager.status()
                if status is not None:
                    self.states.append(status)
                every(second, manager)
        finally:
            self.game.ended = True
            thread.join(5)
            self.cpu_percent = 100 * (time.process_time() - cpu) / (time.perf_counter() - began)
            parser_module.LapParser._build_sample = build
            manager.close()
        recorded = sorted({round((moment - 100.0) * GAME_HZ) for moment in self.samples})
        self.expected = recorded[-1] - recorded[0] + 1
        self.lost = self.expected - len(recorded)
        self.gaps_ms = sorted((1000 * (b - a) for a, b in zip(self.game.asked, self.game.asked[1:])), reverse=True)   # between two looks at the game


def cost_per_frame(frames: int = 20000) -> tuple:
    """Microseconds of the telemetry loop per new frame: (switched off, switched on)."""
    from client.overlays.live import LiveLap
    from client.overlays.manager import OverlayManager
    from client.overlays.shared import Area

    game, manager = Game(), OverlayManager()
    made = game.read()
    out = []
    for on in (False, True):
        if on:
            manager._area, manager._live = Area.create(), LiveLap()
        began = time.perf_counter()
        for number in range(frames):
            made.telemetry.elapsed_time = number * 0.02
            manager.frame(made)
        out.append(1e6 * (time.perf_counter() - began) / frames)
    manager._area.close()
    return tuple(out)


def main() -> int:
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--seconds", type=float, default=40)
    args = options.parse_args()
    from client.overlays import registry

    off, on = cost_per_frame()
    print(f"telemetry loop per frame: {off:.2f} us switched off, {on:.1f} us switched on")
    for shown in ((), ("delta",), ("delta", "inputs"), registry.KEYS):
        with tempfile.TemporaryDirectory() as folder:
            run = Run(Path(folder), shown, args.seconds)
        print(f"{('all ' + str(len(shown))) if len(shown) > 2 else '+'.join(shown) or 'no overlay':>14}: client {run.cpu_percent:.1f} % CPU, lost {run.lost} of {run.expected} frames")
        states = [state for state in run.states[4:] if state.fps]
        if states:
            def mean(name):
                return sum(getattr(state, name) for state in states) / len(states)
            print(f"{'':>14}  overlay process {mean('cpu_percent'):.1f} % CPU, {mean('fps'):.1f} pictures/s, drawing {mean('draw_ms'):.2f} ms, delay {mean('delay_ms'):.1f} ms "
                  f"(worst {max(state.delay_max_ms for state in states):.1f}), states skipped {sum(s.missed for s in states)}, torn {states[-1].discarded}")
    return 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        os.environ.setdefault("GARAGE16_CONFIG_DIR", home)
        os.environ.setdefault("GARAGE16_DATA_DIR", str(Path(home) / "laps"))
        sys.exit(main())
