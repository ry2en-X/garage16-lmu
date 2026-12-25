"""diagnostics.py — one ZIP file with everything that helps to find a problem, and nothing private (V1.0.7).

Made by the button in Settings -> Troubleshooting. It stays on this PC (laps folder/_debug); the driver looks at it and
sends it himself, Garage16 never does. Contents:
  info.json    versions, Windows, free space, the settings (an allowlist, never the login), how many laps wait / are
               uploaded / were refused and why; since V1.0.9 "shared_memory": how many looks at LMU's memory were torn
               (client/telemetry/reader.py read_stats(), since Garage16 was started)
  log*.txt     the client's log files, cleaned by redact()
What redact() removes: the login itself (auth token, client secret), everything that looks like a key, e-mail and IP
addresses, the Windows user name (also in paths) and the name of the PC. Lap files and telemetry are not in it.
"""

from __future__ import annotations

import getpass
import json
import logging
import platform
import re
import socket
import sys
import time
import zipfile
from pathlib import Path
from typing import Iterable, Optional, Tuple
from urllib.parse import urlsplit

logger = logging.getLogger("garage16.diagnostics")

# The only settings that go into the file, whatever else client_config.json holds one day
SETTINGS = ("theme", "language", "local_retention_days", "window", "compact_window", "debug_recording", "analysis_view",
            "minimize_to_tray", "record_window")
MAX_LOG_BYTES = 3_000_000

_PATTERNS = (
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer <removed>"),
    (re.compile(r"dpapi:[A-Za-z0-9+/=]+"), "<removed>"),
    (re.compile(r"(?i)(?<![A-Za-z])(token|secret|password|passwort|authorization|signature|api[_-]?key)\b(\"?\s*[:=]\s*\"?)[^\s\",;}]+"), r"\1\2<removed>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<e-mail>"),
    (re.compile(r"(?i)([a-z]:\\+users\\+)[^\\\s\"']+(?:[ ][^\\\s\"']+)*(?=\\)"), r"\1<user>"),
    (re.compile(r"(/(?:home|Users)/)[^/\s\"']+"), r"\1<user>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    (re.compile(r"\b(?:[0-9a-f]{1,4}:){3,7}[0-9a-f]{0,4}\b", re.I), "<ip>"),
    (re.compile(r"\b(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{32,}\b"), "<key>"),
)


def private_words(config=None) -> Tuple[str, ...]:
    """The exact texts that must not appear: the login, the user's name, the PC's name. Longest first."""
    words = [getattr(config, "auth_token", None), getattr(config, "client_secret", None), str(Path.home())]
    for ask in (getpass.getuser, socket.gethostname):
        try:
            words.append(ask())
        except Exception:  # noqa: BLE001 — no user name known: nothing to remove
            logger.debug("Name not known", exc_info=True)
    return tuple(sorted({w for w in words if w and len(w) >= 3}, key=len, reverse=True))


def redact(text: str, words: Iterable[str] = ()) -> str:
    for word in words:
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", "<removed>", text, flags=re.I)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def lap_counts(data_dir: Path) -> dict:
    counts = {"waiting": 0, "uploaded": 0, "refused": 0, "damaged": 0, "reasons": {}}
    for path in Path(data_dir).rglob("*.json"):
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError):
            counts["damaged"] += 1
            continue
        if meta.get("rejected"):
            counts["refused"] += 1
            reason = str(meta.get("rejected_reason") or "?")[:160]
            counts["reasons"][reason] = counts["reasons"].get(reason, 0) + 1
        else:
            counts["uploaded" if meta.get("uploaded") else "waiting"] += 1
    return counts


def collect(data_dir: Path, version: str, config=None, free_bytes: Optional[int] = None, extra: Optional[dict] = None) -> dict:
    from client.config import read_setting
    from client.lmu.process import lmu_is_running

    return {
        "format": "garage16-diagnostics/1", "made_at": time.strftime("%Y-%m-%d %H:%M:%S"), "client": version,
        "packaged": bool(getattr(sys, "frozen", False)), "system": platform.platform(), "python": platform.python_version(),
        "server": urlsplit(getattr(config, "api_url", "") or "").hostname,
        "free_mb": None if free_bytes is None else round(free_bytes / 1024 / 1024),
        "lmu_process_found": lmu_is_running(), "settings": {key: read_setting(key) for key in SETTINGS},
        "laps": lap_counts(data_dir), **(extra or {}),
    }


def write_export(folder: Path, info: dict, logs: Iterable[Path], words: Iterable[str] = ()) -> Path:
    """Writes the ZIP and returns its path. Raises OSError when that is not possible."""
    folder, words = Path(folder), tuple(words)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"garage16_diagnose_{time.strftime('%Y%m%d_%H%M%S')}.zip"
    try:
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("info.json", redact(json.dumps(info, indent=2, ensure_ascii=False), words))
            for index, log in enumerate(logs):
                try:
                    with open(log, "rb") as handle:
                        handle.seek(max(0, Path(log).stat().st_size - MAX_LOG_BYTES))
                        text = handle.read(MAX_LOG_BYTES).decode("utf-8", errors="replace")
                except OSError:
                    continue
                archive.writestr("log.txt" if index == 0 else f"log_{index}.txt", redact(text, words))
    except OSError:
        target.unlink(missing_ok=True)
        raise
    return target


def make_export(data_dir: Path, version: str, config=None, free_bytes: Optional[int] = None, extra: Optional[dict] = None) -> Path:
    from client.config import log_file_path
    from client.telemetry.debug_recording import FOLDER

    log = log_file_path()
    logs = [p for p in (log, log.with_name(log.name + ".1"), log.with_name(log.name + ".2"), log.with_name("garage16-overlays.log")) if p.exists()]
    return write_export(Path(data_dir) / FOLDER, collect(data_dir, version, config, free_bytes, extra), logs, private_words(config))
