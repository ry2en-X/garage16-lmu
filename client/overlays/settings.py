"""settings.py — what the driver chose for the overlays, and where he put them.

Two files next to client_config.json, each with exactly one writer, so that the two processes never overwrite each other:
    overlays.json          the client (the settings tab): which overlays, source, opacity, keys, compilations
    overlays_layout.json   the overlay process (edit mode): {"delta": {"x", "y", "w", "h"}, …}, as client/gui/placement.py saves
An unreadable file counts as empty, an unusable value as the standard."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Dict, Optional, Tuple

from client import config
from client.i18n import N_

logger = logging.getLogger("garage16.overlays")

MY_BEST, MY_REFERENCE, TEAM_BEST, GARAGE16_BEST = "my_best", "my_reference", "team_best", "garage16_best"
SOURCES = ((MY_BEST, N_("Your best lap")), (MY_REFERENCE, N_("Your reference lap")), (TEAM_BEST, N_("Team Best")), (GARAGE16_BEST, N_("Garage16 Best")))
SOURCE_LABELS = dict(SOURCES)
OPACITIES = (100, 90, 80, 70, 60, 50, 40)


@dataclass(frozen=True)
class OverlaySettings:
    shown: Tuple[str, ...] = ()              # keys of registry.OVERLAYS; nothing is on until the driver switches it on
    source: str = MY_BEST
    opacity: int = 90                        # percent
    keys: bool = True                        # Shift + F8 / F9 (hotkeys.py)
    by_session: bool = False                 # presets.py: the compilation follows the kind of session

    @property
    def wanted(self) -> bool:
        """Whether the overlay process has anything to do."""
        return bool(self.shown) or self.by_session

    def switched(self, key: str, on: bool) -> "OverlaySettings":
        rest = tuple(other for other in self.shown if other != key)
        return replace(self, shown=rest + (key,) if on else rest)


def _folder() -> Path:
    return config.CONFIG_PATH.parent


def _read(name: str) -> dict:
    try:
        data = json.loads((_folder() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(name: str, data: dict) -> None:
    path = _folder() / name
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        beside = path.with_name(path.name + ".tmp")
        beside.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(beside, path)
    except OSError:
        logger.warning("Could not save %s", name)


SETTINGS_FILE, LAYOUT_FILE = "overlays.json", "overlays_layout.json"


def load() -> OverlaySettings:
    data, standard = _read(SETTINGS_FILE), OverlaySettings()
    shown, source, opacity = data.get("shown"), data.get("source"), data.get("opacity")
    return OverlaySettings(
        shown=tuple(dict.fromkeys(key for key in shown if isinstance(key, str))) if isinstance(shown, list) else (),
        source=source if source in SOURCE_LABELS else standard.source,
        opacity=opacity if opacity in OPACITIES else standard.opacity,
        keys=data.get("keys") is not False, by_session=data.get("by_session") is True)


def save(settings: OverlaySettings) -> None:
    _write(SETTINGS_FILE, {**asdict(settings), "shown": list(settings.shown)})


@dataclass
class Layout:
    """Where the windows are, in the overlay process."""
    places: Dict[str, dict] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Layout":
        return cls({key: value for key, value in _read(LAYOUT_FILE).items() if isinstance(value, dict)})

    def get(self, key: str) -> Optional[dict]:
        return self.places.get(key)

    def put(self, key: str, place: dict) -> None:
        if self.places.get(key) != place:
            self.places[key] = place
            _write(LAYOUT_FILE, self.places)

    def clear(self) -> None:
        self.places = {}
        forget_places()


def forget_places() -> None:
    try:
        (_folder() / LAYOUT_FILE).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove %s", LAYOUT_FILE)
