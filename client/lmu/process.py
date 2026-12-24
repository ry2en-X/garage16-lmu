"""process.py — is the game running? Only to word the hint while Garage16 waits for LMU (client/gui/app.py): "LMU is
running, but its shared memory is missing" may only be said when the game really is running.

Windows: a snapshot of the process list through ctypes (no extra process, no package). Everywhere else, and when the
list cannot be read, the answer is None = "not known" — the window then claims nothing about the game.
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

logger = logging.getLogger("garage16.lmu_process")

# The process of the game as the Windows process list names it. "Le Mans Ultimate.exe" is what SimHub and the game's
# own folder show; "LMU.exe" is kept as well. Upper and lower case do not matter. As long as the name is not certain,
# nothing in the window says "LMU is not running" — only "not found yet" (client/gui/status.py).
PROCESS_NAMES = ("le mans ultimate.exe", "lmu.exe")


def lmu_is_running(names=PROCESS_NAMES, lister=None) -> Optional[bool]:
    """True / False, or None when it cannot be told. `lister` gives the exe names of all processes (the test's stand-in
    for the Windows process list)."""
    if lister is None:
        if sys.platform != "win32":
            return None
        lister = _windows_process_names
    try:
        found = lister()
    except Exception:  # noqa: BLE001 — a hint, never a reason to stop
        logger.debug("Process list not read", exc_info=True)
        return None
    if found is None:
        return None
    wanted = {name.lower() for name in names}
    return any(str(name).lower() in wanted for name in found)


class ProcessWatch:
    """Is the game gone? (V1.0.7) "Not in the process list" only counts once the game was seen there in this run:
    until then its name may simply be another one than PROCESS_NAMES, and nothing is claimed."""

    def __init__(self, check=lmu_is_running) -> None:
        self._check = check
        self.seen = False

    def look(self) -> Optional[bool]:
        """True = runs, False = was closed, None = not known."""
        running = self._check()
        if running:
            self.seen = True
            return True
        return False if running is False and self.seen else None


def _windows_process_names():  # pragma: no cover — Windows only (ToolHelp32 through ctypes)
    """The exe names of all processes, or None when the snapshot cannot be taken."""
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)                 # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return None
    names = []
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(ProcessEntry)
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            names.append(entry.szExeFile)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return names
