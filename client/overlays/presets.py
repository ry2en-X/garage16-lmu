"""presets.py — ready-made compilations for the kind of session: Qualifying, Race, Training.

While the windows are being arranged (edit mode) and the compilations switch by themselves, the overlays of all three are
there, so that each can be put in its place without the session for it.

A compilation is only offered once every overlay in it exists (offered()); until then the settings tab does not show the
section and `by_session` cannot be switched on. Keys that do not exist (yet) are simply not shown."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from client.i18n import N_
from client.overlays.settings import OverlaySettings

QUALIFYING, RACE, TRAINING = "qualifying", "race", "training"


@dataclass(frozen=True)
class Preset:
    key: str
    title: str
    overlays: Tuple[str, ...]


PRESETS = (
    Preset(QUALIFYING, N_("Qualifying"), ("delta", "next_corner", "track_limits")),
    Preset(RACE, N_("Race"), ("strategy", "stint", "target", "track_limits")),
    Preset(TRAINING, N_("Training"), ("delta", "inputs", "biggest_loss")),
)


def for_session(session: Optional[int]) -> Preset:
    """LMU's session types: 0 test day, 1-4 practice, 5-8 qualifying, 9 warm-up, 10-13 race."""
    session = session if isinstance(session, int) else 0
    key = RACE if 10 <= session <= 13 else QUALIFYING if 5 <= session <= 8 else TRAINING
    return next(preset for preset in PRESETS if preset.key == key)


def offered(existing: Tuple[str, ...]) -> Tuple[Preset, ...]:
    return tuple(preset for preset in PRESETS if all(key in existing for key in preset.overlays))


def shown_keys(settings: OverlaySettings, session: Optional[int], existing: Tuple[str, ...], editing: bool = False) -> Tuple[str, ...]:
    """The overlays to show now, in the order of the registry."""
    wanted = settings.shown
    if settings.by_session:
        wanted = tuple(key for preset in PRESETS for key in preset.overlays) if editing else for_session(session).overlays
    return tuple(key for key in existing if key in wanted)
