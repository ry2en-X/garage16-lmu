"""client/autostart.py — "start Garage16 with Windows", the same way the installer does it.

The installer (packaging/garage16.iss) puts ONE shortcut into the user's Startup folder:
    %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\Garage16.lnk
with no parameter ("open the window") or with `--minimized`. This module reads and writes exactly that shortcut, so the
installer and the settings window never contradict each other: what one sets, the other shows. The installer asks for
autostart only on a first installation; an update leaves the shortcut as the driver set it in the settings window.

  * Only for the installed program: when running from source (python -m client.main) there is no Garage16.exe to
    start, so autostart is "unavailable" and the settings window says so.
  * Reading parses the shortcut file itself (the documented Shell Link layout, MS-SHLLINK) — fast, no extra process.
  * Writing goes through Windows' own WScript.Shell COM object, called from PowerShell, because Python has no
    shortcut writer in its standard library. Nothing is installed; a failure is reported, never raised.
  * Everywhere but on Windows: unavailable, nothing is touched.
"""

from __future__ import annotations

import logging
import os
import queue
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("garage16.autostart")

OFF, WINDOW, MINIMIZED = "off", "window", "minimized"
MODES = (OFF, WINDOW, MINIMIZED)
SHORTCUT_NAME = "Garage16.lnk"
MINIMIZED_ARGUMENT = "--minimized"
POWERSHELL_TIMEOUT_S = 15

_HAS_TARGET_ID_LIST = 0x01
_HAS_LINK_INFO = 0x02
_HAS_NAME = 0x04
_HAS_RELATIVE_PATH = 0x08
_HAS_WORKING_DIR = 0x10
_HAS_ARGUMENTS = 0x20
_IS_UNICODE = 0x80


def startup_folder() -> Optional[Path]:
    """The user's Startup folder, None where there is none (not Windows)."""
    if sys.platform != "win32":
        return None
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def shortcut_path() -> Optional[Path]:
    folder = startup_folder()
    return folder / SHORTCUT_NAME if folder else None


def program_path() -> Optional[Path]:
    """The Garage16.exe that is running now; None when running from source (nothing to start)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return None


def available() -> bool:
    return sys.platform == "win32" and shortcut_path() is not None and program_path() is not None


def unavailable_reason() -> str:
    """"" when available(), else "not_windows" or "not_installed" (the window words them)."""
    if sys.platform != "win32":
        return "not_windows"
    return "" if available() else "not_installed"


def parse_arguments(data: bytes) -> Optional[str]:
    """The command line arguments stored in a .lnk file ("" when it has none), None when the file is not a readable
    shortcut. Follows MS-SHLLINK: header (76 bytes), optional ID list, optional LinkInfo, then the strings
    NAME, RELATIVE_PATH, WORKING_DIR, COMMAND_LINE_ARGUMENTS, each a 16-bit length (in characters) and the characters."""
    try:
        if len(data) < 76 or struct.unpack_from("<I", data, 0)[0] != 0x4C:
            return None
        flags = struct.unpack_from("<I", data, 20)[0]
        offset = 76
        if flags & _HAS_TARGET_ID_LIST:
            offset += 2 + struct.unpack_from("<H", data, offset)[0]
        if flags & _HAS_LINK_INFO:
            offset += struct.unpack_from("<I", data, offset)[0]
        width = 2 if flags & _IS_UNICODE else 1
        found = ""
        for flag in (_HAS_NAME, _HAS_RELATIVE_PATH, _HAS_WORKING_DIR, _HAS_ARGUMENTS):
            if not flags & flag:
                continue
            count = struct.unpack_from("<H", data, offset)[0]
            offset += 2
            raw = data[offset:offset + count * width]
            if len(raw) != count * width:
                return None
            offset += count * width
            if flag == _HAS_ARGUMENTS:
                found = raw.decode("utf-16-le" if width == 2 else "mbcs" if sys.platform == "win32" else "latin-1", errors="replace")
        return found
    except (struct.error, IndexError):
        return None


def get_mode(path: Optional[Path] = None) -> str:
    """"off" (no shortcut), "window" or "minimized" — what the installer's two radio buttons mean."""
    path = path or shortcut_path()
    if path is None or not path.is_file():
        return OFF
    try:
        arguments = parse_arguments(path.read_bytes())
    except OSError:
        return OFF
    return MINIMIZED if arguments is not None and MINIMIZED_ARGUMENT in arguments.split() else WINDOW


def _powershell_script() -> str:
    """The script is the same text every time. The paths come in through the environment ($env:…), never inside the
    script: no quotation mark of any kind (PowerShell also takes the typographic ’ ‘ ‚ ‛ as quotes) in a folder name can
    then break out of a string and become a command."""
    return (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:GARAGE16_LNK); "
        "$s.TargetPath = $env:GARAGE16_EXE; "
        "$s.Arguments = $env:GARAGE16_ARGS; "
        "$s.WorkingDirectory = $env:GARAGE16_DIR; "
        "$s.Save()"
    )


def _powershell_environment(shortcut: Path, program: Path, minimized: bool) -> dict:
    return {**os.environ, "GARAGE16_LNK": str(shortcut), "GARAGE16_EXE": str(program),
            "GARAGE16_ARGS": MINIMIZED_ARGUMENT if minimized else "", "GARAGE16_DIR": str(program.parent)}


def set_mode(mode: str, path: Optional[Path] = None, program: Optional[Path] = None, run=subprocess.run) -> bool:
    """Makes the Startup shortcut match `mode`. True when it does afterwards. Never raises."""
    if mode not in MODES:
        raise ValueError(f"unknown autostart mode {mode!r}")
    path = path or shortcut_path()
    program = program or program_path()
    if path is None:
        return False
    try:
        if mode == OFF:
            path.unlink(missing_ok=True)
            return True
        if program is None:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
        done = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _powershell_script()],
                   capture_output=True, timeout=POWERSHELL_TIMEOUT_S, check=False,
                   env=_powershell_environment(path, program, mode == MINIMIZED), **options)
        return done.returncode == 0 and path.is_file()
    except (OSError, subprocess.SubprocessError):
        logger.warning("Could not change the autostart shortcut", exc_info=True)
        return False


def set_mode_in_background(mode: str, on_done: Callable[[bool], None], schedule: Callable[[int, Callable[[], None]], object],
                           poll_ms: int = 100, **options) -> threading.Thread:
    """set_mode() on a thread of its own: PowerShell can take seconds (up to POWERSHELL_TIMEOUT_S), and the window must
    not stand still meanwhile. `on_done(ok)` is called on the caller's thread: `schedule(ms, function)` is the window's
    own timer (tkinter's widget.after), polled until the result is there — no tkinter call is ever made from the thread."""
    if mode not in MODES:
        raise ValueError(f"unknown autostart mode {mode!r}")
    results: "queue.Queue[bool]" = queue.Queue(maxsize=1)

    def work() -> None:
        try:
            results.put(set_mode(mode, **options))
        except Exception:  # noqa: BLE001 — set_mode never raises by design; whatever else, the window hears "failed"
            logger.exception("Autostart change failed")
            results.put(False)

    def poll() -> None:
        try:
            ok = results.get_nowait()
        except queue.Empty:
            schedule(poll_ms, poll)
            return
        on_done(ok)

    thread = threading.Thread(target=work, name="autostart", daemon=True)
    thread.start()
    schedule(poll_ms, poll)
    return thread
