"""registry.py — the overlays there are, in the order of the settings tab. One line per module."""

from __future__ import annotations

from typing import Dict, Tuple, Type

from client.overlays.base import Overlay
from client.overlays.biggest_loss import BiggestLossOverlay
from client.overlays.delta import DeltaOverlay
from client.overlays.inputs import InputsOverlay
from client.overlays.next_corner import NextCornerOverlay
from client.overlays.racing_line import RacingLineOverlay
from client.overlays.stint import StintOverlay
from client.overlays.strategy import StrategyOverlay
from client.overlays.target import TargetOverlay
from client.overlays.track_limits import TrackLimitsOverlay

OVERLAYS: Tuple[Type[Overlay], ...] = (
    DeltaOverlay,
    InputsOverlay,
    NextCornerOverlay,
    BiggestLossOverlay,
    TrackLimitsOverlay,
    TargetOverlay,
    StintOverlay,
    StrategyOverlay,
    RacingLineOverlay,
)
BY_KEY: Dict[str, Type[Overlay]] = {overlay.key: overlay for overlay in OVERLAYS}
KEYS: Tuple[str, ...] = tuple(BY_KEY)
