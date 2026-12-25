"""A drive in LMU as the client sees it, frame by frame, for the real LapParser (V1.1).

Models what matters at the finish line: the telemetry lap number changes at the line, the scoring lap distance
is refreshed only 5 times a second, the lap time arrives a moment later (or never). Every line crossing is known
exactly (`crossings`), so a measured lap time can be compared with the truth."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Dict, List, Optional

from client.lmu.structs import TelemInfoV01
from client.telemetry.parser import LapParser
from client.telemetry.reader import Frame

LENGTH = 4000.0
SCORING_S = 0.2
TIME_LATE_S = 0.3


class Drive:
    def __init__(self, parser: Optional[LapParser] = None, *, hz: float = 60.0, lap: int = 1, dist: float = 0.0, session: int = 10, start_et: float = 100.0):
        self.parser = parser or LapParser()
        self.step = 1.0 / hz
        self.et, self.dist, self.lap = start_et, dist, lap
        self.session = SimpleNamespace(track_name=b"Test Ring", session=session, ambient_temp=22.0, track_temp=30.0, lap_dist=LENGTH)
        self.seen_dist, self.seen_at = dist, start_et
        self.last_time, self.due = 0.0, None
        self.in_pits, self.flag = False, 2
        self.crossings: Dict[int, float] = {}          # lap number -> when that lap began at the line
        self.driven: set = set()                       # lap numbers the car really drove in
        self.laps: List = []
        self.gaps: List = []
        self.tele = TelemInfoV01()
        self.tele.vehicle_name = b"Test Car"

    def frame(self, speed: float) -> None:
        self.tele.lap_number, self.tele.elapsed_time = self.lap, self.et
        self.tele.local_vel.z = speed
        self.tele.unfiltered_throttle, self.tele.gear, self.tele.engine_rpm = 0.8, 4, 6000.0
        self.tele.pos.x = self.dist
        if not 0 <= self.et - self.seen_at < SCORING_S - 1e-9:
            self.seen_dist, self.seen_at = self.dist, self.et
        if self.due is not None and self.et >= self.due[0]:
            self.last_time, self.due = self.due[1], None
        t = self.last_time
        scoring = SimpleNamespace(last_lap_time=t, last_sector1=t * 0.3 if t > 0 else -1.0, last_sector2=t * 0.6 if t > 0 else -1.0, in_pits=self.in_pits,
                                  count_lap_flag=self.flag, lap_dist=self.seen_dist, vehicle_class=b"Hyper", veh_filename=b"397_25_499P", num_penalties=0)
        done = self.parser.feed(Frame(telemetry=self.tele, scoring=scoring, session=self.session))
        if done is not None:
            self.laps.append(done)
        self.gaps += self.parser.take_gaps()

    def drive(self, metres: float, speed: float = 50.0, *, timed: bool = True, written: bool = True, frames: bool = True) -> "Drive":
        """`timed`: LMU gives a time for a lap that ends on this stretch. `written=False`: it writes nothing at
        all there, the time of the lap before stays. `frames=False`: the client gets no data meanwhile."""
        goal = metres
        while goal > 1e-6:
            move = min(speed * self.step, goal)
            goal -= move
            self.driven.add(self.lap)
            if self.dist + move >= LENGTH - 1e-6:
                crossed = self.et + (LENGTH - self.dist) / speed
                began = self.crossings.get(self.lap)
                self.lap += 1
                self.crossings[self.lap] = crossed
                self.dist = max(self.dist + move - LENGTH, 0.0)
                if written:
                    self.due = (crossed + TIME_LATE_S, crossed - began if timed and began is not None else -1.0)
            else:
                self.dist += move
            self.et += move / speed
            if frames:
                self.frame(speed)
        return self

    def stand(self, seconds: float) -> "Drive":
        until = self.et + seconds
        while self.et < until:
            self.et += self.step
            self.frame(0.0)
        return self

    def to_garage(self, box: float = 100.0) -> "Drive":
        """Back to the pits from the menu: the car stands in its box at once, the lap number stays."""
        self.dist, self.in_pits = box, True
        return self.stand(3.0)

    def true_time(self, lap: int) -> float:
        return self.crossings[lap + 1] - self.crossings[lap]

    def numbers(self) -> List[int]:
        return [lap.lap_number for lap in self.laps]

    def gap_reasons(self) -> Dict[int, str]:
        return {gap.lap_number: gap.reason for gap in self.gaps}
