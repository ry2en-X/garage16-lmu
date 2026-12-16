"""client/opener.py — open a folder or a file with the program the system uses for it (Explorer, the text editor).
Used by the window's "Open log file", "Open log folder" and "Open folder" buttons. Never raises: False = it did not work."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger("garage16.opener")


def open_path(path, popen=subprocess.Popen) -> bool:
    path = Path(path)
    if not path.exists():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(str(path))                                    # noqa: S606 — a path of ours, not user input
        else:
            popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        return True
    except (OSError, ValueError):
        logger.warning("Could not open %s", path, exc_info=True)
        return False
