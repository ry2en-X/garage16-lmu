"""live_status.py — tells the window what is happening now, without slowing down the recording.

The telemetry loop sees 60 frames per second; track, car, session and lap number change a few times per
hour. This compares the raw values and builds an update only when one of them changed (until 1.0.5 the loop
decoded the texts and queued an update for every frame). Used by the telemetry thread only.
"""

from __future__ import annotations

from typing import Optional

from client.gui.status import LMU_DRIVING, LMU_ERROR, LMU_MENU, LMU_NO_DATA, LMU_STILL, LMU_WAITING, StatusUpdate

from .reader import model_text


def _decode(raw) -> str:
    return bytes(raw).decode(errors="ignore").strip("\x00")


class LiveStatus:
    def __init__(self) -> None:
        self._shown = None          # raw values of the last update, or the name of a state

    def driving(self, frame) -> Optional[StatusUpdate]:
        """Call for every frame. An update when something changed, otherwise None."""
        tele, session = frame.telemetry, frame.session
        now = (tele.lap_number, session.session, session.track_name, tele.vehicle_name)
        if now == self._shown:
            return None
        self._shown = now
        return StatusUpdate(
            connected=True, lmu_state=LMU_DRIVING, track_name=_decode(session.track_name), car_name=_decode(tele.vehicle_name),
            car_model=model_text(getattr(tele, "vehicle_model", b"")), lap_number=tele.lap_number, session_type=session.session,
        )

    def in_menu(self) -> Optional[StatusUpdate]:
        """LMU runs, but there is no car of the player (menu, garage, replay)."""
        return self._state(LMU_MENU, connected=True)

    def still(self) -> Optional[StatusUpdate]:
        """The shared memory is there, but its content does not change: paused, or closed (V1.0.7)."""
        return self._state(LMU_STILL, connected=False)

    def waiting(self, log_line: Optional[str] = None) -> Optional[StatusUpdate]:
        """LMU has not been found (it may not run, or not be recognised). Asked every 5 seconds, told (and logged) once."""
        return self._state(LMU_WAITING, connected=False, log_line=log_line)

    def no_data(self, log_line: Optional[str] = None) -> Optional[StatusUpdate]:
        """LMU runs, but its shared memory cannot be opened."""
        return self._state(LMU_NO_DATA, connected=False, log_line=log_line)

    def error(self, log_line: Optional[str] = None) -> Optional[StatusUpdate]:
        return self._state(LMU_ERROR, connected=False, log_line=log_line)

    def _state(self, state: str, connected: bool, log_line: Optional[str] = None) -> Optional[StatusUpdate]:
        if self._shown == state:
            return None
        self._shown = state
        return StatusUpdate(connected=connected, lmu_state=state, log_line=log_line)
