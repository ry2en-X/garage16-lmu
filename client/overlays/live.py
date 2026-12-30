"""live.py — where the car is in its lap, frame by frame. Runs in the telemetry loop of the client, after the recording.

The lap analysis on the server (server/analysis/distance_axis.py) decides what "position" means, this does the same live:
LMU refreshes the lap distance about 5 times a second; each new value is taken as it is, in between the speed carries the
position on. The clock of a lap starts when the car crosses the line, worked out from the first value after it.

`hidden` says when a comparison would show something wrong: pit lane, out lap, a lap that was not seen from its start
(joined on track, restart, jump), and after a spin or driving backwards for the rest of the lap.
V1.2: beside the track LMU's lap distance jumps back by itself (it is the nearest point of the centre path, a car 25 m away has
several): then the comparison only rests until the car is past the furthest point again. MENU: the driver is not in the
car (LMU's in_realtime).
"""

from __future__ import annotations

import math
import time
from math import sqrt
from typing import Optional

from client.telemetry.position import LapDistance
from client.overlays.shared import MENU, NOT_FROM_LINE, OUT_LAP, PITS, REVERSED, SPUN

CLOCK_BACK_S = 1.0             # as the parser: the session clock went back = a restart
GAP_MAX_S = 1.0                # no data for longer: what happened meanwhile is not known
CARRY_MAX_S = 0.5              # as the server (EXTRAPOLATE_MAX_S): this long the speed alone carries the position on
RESET_DROP_M = 500.0           # as the parser: a drop by more than this is the finish line
START_AT_LINE_M = 60.0         # as lap_clock.py: the first value after the line lies within this
NEAR_LINE_M = 250.0            # … and the last one before it within this of the end
JUMP_M = 150.0
BACKWARDS_M = 3.0
SPIN_MIN_MPS = 5.0
DRIVES_MPS, DRIVES_S = 10.0, 3.0   # the driver himself this fast for this long: he is in the car, whatever in_realtime says

NAN = math.nan
NO_WEAR = (NAN,) * 4


def _wear(tele) -> tuple:
    """Tread left of the four tyres (FL, FR, RL, RR), as LMU says it: 1 = new."""
    wheels = getattr(tele, "wheel", None)
    return NO_WEAR if wheels is None else tuple(wheels[index].wear for index in range(4))


class LiveLap:
    def __init__(self) -> None:
        self.context_serial = self.lap_serial = 0
        self._context: Optional[tuple] = None
        self.track_length = 0.0
        self._et: Optional[float] = None
        self._realtime_works: Optional[bool] = None    # None: LMU never said yet that the driver is in the car
        self._drives_since: Optional[float] = None
        self._position = LapDistance()
        self._begin(None)

    # ------------------------------------------------------------------ laps

    def _begin(self, line_et: Optional[float]) -> None:
        self.lap_serial += 1
        self._line_et = line_et
        self._flags = 0 if line_et is not None else NOT_FROM_LINE
        self._pit_seen = False
        self._raw: Optional[float] = None
        self._raw_et = 0.0
        self._furthest = 0.0
        self._fell_back = False                       # LMU's distance jumped back beside the track
        self._dist, self._speed = 0.0, 0.0

    def _new_value(self, raw: float, et: float, speed: float, beside: bool = False) -> None:
        """LMU refreshed the lap distance. `beside`: the car is beyond the edge of the track."""
        before = self._raw
        if before is not None:
            crossed = before - raw > RESET_DROP_M or before < 0.0 <= raw
            carried = self._dist + 0.5 * (speed + self._speed) * max(et - self._et, 0.0)
            if crossed:
                ahead = self.track_length - carried if before >= 0 else 0.0
                clean = raw <= START_AT_LINE_M and et - self._et <= GAP_MAX_S and (self.track_length <= 0 or abs(ahead) <= NEAR_LINE_M)
                self._begin(et - raw / speed if clean and speed > 1.0 else et if clean else None)
            elif abs(raw - carried) > JUMP_M:
                self._flags |= NOT_FROM_LINE           # put somewhere else (garage, tow, restart of the lap)
                self._line_et = None
            elif raw < self._furthest - BACKWARDS_M:
                if beside or self._fell_back:
                    self._fell_back = True
                else:
                    self._flags |= REVERSED
            elif raw >= self._furthest:
                self._fell_back = False
        self._raw, self._raw_et, self._dist = raw, et, raw
        self._furthest = max(self._furthest, raw)

    @staticmethod
    def _beside(scoring) -> bool:
        lateral, edge = getattr(scoring, "path_lateral", NAN), getattr(scoring, "track_edge", NAN)
        return abs(edge) > 2.0 and abs(lateral) > abs(edge)              # False for NaN

    def _in_menu(self, scoring, session, et: float, speed: float) -> bool:
        """Should LMU never set in_realtime, the overlays must not stay away for ever: whoever drives is not in a menu."""
        if getattr(session, "in_realtime", True):
            self._realtime_works = True
            return False
        if self._realtime_works is None:
            if speed < DRIVES_MPS or getattr(scoring, "control", 0) != 0:          # 0 = the driver himself, not the AI
                self._drives_since = None
            elif self._drives_since is None or et < self._drives_since:
                self._drives_since = et
            elif et - self._drives_since >= DRIVES_S:
                self._realtime_works = False
        return self._realtime_works is not False

    # ------------------------------------------------------------------ one frame

    def feed(self, frame) -> Optional[tuple]:
        """The values of shared.STATE_FIELDS for this frame, None when it is the same moment as the one before."""
        tele, scoring, session = frame.telemetry, frame.scoring, frame.session
        et = float(tele.elapsed_time)
        context = (session.session, session.track_name, tele.vehicle_name)
        if context != self._context or (self._et is not None and et < self._et - CLOCK_BACK_S):
            self._context, self._et = context, None
            self.context_serial += 1
            self.track_length = float(getattr(session, "lap_dist", 0.0) or 0.0)
            self._begin(None)
        elif self._et is not None and et <= self._et:
            return None                                # the same telemetry again (the client asks more often than LMU writes)
        velocity = tele.local_vel
        vx, vy, vz = velocity.x, velocity.y, velocity.z
        speed = sqrt(vx * vx + vy * vy + vz * vz)
        raw = self._position(float(scoring.lap_dist), speed, et, getattr(session, "current_et", None))
        if self._et is None:
            self._et = et
        if raw != self._raw:
            self._new_value(raw, et, speed, self._beside(scoring))
        elif et - self._raw_et <= CARRY_MAX_S:
            self._dist += 0.5 * (speed + self._speed) * (et - self._et)
        if et - self._et > GAP_MAX_S:
            self._flags |= NOT_FROM_LINE
            self._line_et = None
        self._et, self._speed = et, speed

        in_pits = bool(scoring.in_pits)
        if in_pits:
            self._pit_seen = True
        elif speed > SPIN_MIN_MPS and abs(vx) > abs(vz):
            self._flags |= SPUN                        # the car slides sideways, whichever way LMU counts forward
        hidden = self._flags | (REVERSED if self._fell_back else 0) | (PITS if in_pits else OUT_LAP if self._pit_seen else 0)
        if self._in_menu(scoring, session, et, speed):
            hidden |= MENU
        return self._values(tele, scoring, session, et, speed, hidden, in_pits)

    def _values(self, tele, scoring, session, et: float, speed: float, hidden: int, in_pits: bool) -> tuple:
        position = tele.pos
        return (
            time.perf_counter(), et, self._dist, et - self._line_et if self._line_et is not None else NAN, scoring.last_lap_time,
            speed, tele.unfiltered_throttle, tele.unfiltered_brake, tele.unfiltered_clutch, tele.unfiltered_steering,
            tele.engine_rpm, tele.fuel, getattr(tele, "virtual_energy", NAN), position.x, position.y, position.z,
            getattr(scoring, "path_lateral", NAN), getattr(scoring, "track_edge", NAN), getattr(session, "session_time_remaining", NAN),
            tele.gear, tele.lap_number, session.session, getattr(session, "game_phase", 0), getattr(scoring, "place", 0),
            int(getattr(tele, "track_limits_steps", 0)), getattr(scoring, "num_penalties", 0), getattr(scoring, "num_pitstops", 0),
            getattr(session, "max_laps", 0), self.lap_serial & 0xFFFFFFFF, self.context_serial & 0xFFFFFFFF, hidden,
            1 if getattr(tele, "lap_invalidated", 0) else 0, scoring.count_lap_flag & 0xFF, 1 if in_pits else 0,
            *_wear(tele),
        )

    def context_values(self, frame) -> tuple:
        """The values of shared.CONTEXT_FIELDS: LMU's own texts, exactly as the recording sends them to the server."""
        tele, scoring, session = frame.telemetry, frame.scoring, frame.session
        return (self.context_serial, session.session, self.track_length, session.track_name[:63], tele.vehicle_name[:63],
                bytes(getattr(tele, "vehicle_model", b""))[:63], scoring.veh_filename[:63], scoring.vehicle_class[:31])
