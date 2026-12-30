"""shared.py — the piece of memory the client and its overlay process share.

Four blocks, each written by exactly one side and read by the other, without any lock:

    STATE     client -> overlays   the car now, with every telemetry frame
    CONTEXT   client -> overlays   track and car, only when they change
    CONTROL   client -> overlays   a sign of life, "settings changed", edit mode, "end"
    STATUS    overlays -> client   a sign of life, edit mode, measurements

A block carries a counter in front (odd while it is being written) and a checksum. A reader copies the block and takes it
only when the counter was even, is still the same afterwards and the checksum fits; otherwise it looks once more or keeps
what it had. The writer never waits.

On Windows the area is a named mapping in memory (no file), elsewhere (development, tests) a file in the temp folder.
"""

from __future__ import annotations

import mmap
import os
import struct
import sys
import tempfile
import uuid
import zlib
from collections import namedtuple
from pathlib import Path
from typing import Optional

SIZE = 4096
LAYOUT = 1                                   # goes into the area's name: both sides are always the same program version
_HEAD = struct.Struct("=QI")                 # counter, checksum
_COUNTER = struct.Struct("=Q")
READ_TRIES = 4

# hidden: why there is no meaningful position in the lap or no lap time (0 = everything can be compared)
PITS, OUT_LAP, NOT_FROM_LINE, SPUN, REVERSED = 1, 2, 4, 8, 16
MENU = 32                                    # the driver is not in the car: garage menu, monitor

STATE_FIELDS = (
    ("written", "d"),            # time.perf_counter() of the writer: the same clock in both processes
    ("et", "d"),                 # LMU's session clock of this frame, s
    ("dist", "d"),               # metres from the line, with every frame (LMU's own value comes 5 times a second)
    ("lap_time", "d"),           # seconds since the line, NaN when the lap was not seen beginning there
    ("last_lap_time", "d"),      # LMU's time of the lap before; <= 0: none
    ("speed", "f"),              # m/s
    ("throttle", "f"), ("brake", "f"), ("clutch", "f"),          # 0..1
    ("steering", "f"),           # -1..1, LMU's sign
    ("rpm", "f"), ("fuel", "f"), ("virtual_energy", "f"),        # litres; 0..1
    ("pos_x", "f"), ("pos_y", "f"), ("pos_z", "f"),              # world, m (y is up)
    ("path_lateral", "f"), ("track_edge", "f"),                  # m from LMU's centre path; NaN = not known
    ("session_left", "f"),       # s
    ("gear", "i"), ("lap", "i"), ("session", "i"), ("game_phase", "i"), ("place", "i"),
    ("steps", "i"), ("penalties", "i"), ("pitstops", "i"), ("max_laps", "i"),
    ("lap_serial", "I"),         # goes up with every lap that begins (also after a restart)
    ("context_serial", "I"),     # goes up with every new session, track or car
    ("hidden", "I"),             # PITS | OUT_LAP | …
    ("invalidated", "B"),        # LMU's own flag for the running lap
    ("count_lap_flag", "B"),     # 2 = lap and time count
    ("in_pits", "B"),
    ("wear_fl", "f"), ("wear_fr", "f"), ("wear_rl", "f"), ("wear_rr", "f"),      # tread left, 1 = new; NaN = not known (V1.2.1)
)
CONTEXT_FIELDS = (("serial", "I"), ("session", "i"), ("track_length", "d"), ("track_name", "64s"), ("vehicle_name", "64s"),
                  ("vehicle_model", "64s"), ("veh_file", "64s"), ("vehicle_class", "32s"))
CONTROL_FIELDS = (("beat", "I"), ("settings_serial", "I"), ("edit_serial", "I"), ("places_serial", "I"), ("edit", "B"), ("quit", "B"))
STATUS_FIELDS = (("beat", "I"), ("pid", "I"), ("editing", "B"), ("keys_failed", "B"), ("fps", "f"), ("delay_ms", "f"), ("delay_max_ms", "f"),
                 ("cpu_percent", "f"), ("draw_ms", "f"), ("read", "Q"), ("missed", "Q"), ("discarded", "Q"),
                 ("reference", "i"), ("reference_time", "d"))


class Block:
    """One block of the area. write() on its one writing side, read() on the other."""

    def __init__(self, memory, offset: int, name: str, fields):
        self._memory, self._offset = memory, offset
        self._struct = struct.Struct("=" + "".join(code for _, code in fields))
        self.type = namedtuple(name, [field for field, _ in fields])
        self._data = slice(offset + _HEAD.size, offset + _HEAD.size + self._struct.size)
        self.end = self._data.stop
        self.discarded = 0            # reads thrown away because the writer was at work
        self._counter = _COUNTER.unpack(memory[offset:offset + 8])[0] & ~1

    def write(self, *values) -> None:
        data = self._struct.pack(*values)
        memory, offset = self._memory, self._offset
        self._counter += 1
        memory[offset:offset + 8] = _COUNTER.pack(self._counter)
        memory[self._data] = data
        memory[offset + 8:offset + _HEAD.size] = zlib.crc32(data).to_bytes(4, sys.byteorder)
        self._counter += 1
        memory[offset:offset + 8] = _COUNTER.pack(self._counter)

    def counter(self) -> int:
        """Goes up by two with every write: whether there is anything new, without copying it."""
        return _COUNTER.unpack(self._memory[self._offset:self._offset + 8])[0]

    def read(self):
        """The whole block, or None: nothing written yet, or the writer was in the middle of it every time."""
        memory, offset = self._memory, self._offset
        for _ in range(READ_TRIES):
            head = memory[offset:offset + _HEAD.size]
            counter, checksum = _HEAD.unpack(head)
            if counter == 0:
                return None
            data = memory[self._data]
            if counter & 1 or memory[offset:offset + _HEAD.size] != head or zlib.crc32(data) != checksum:
                self.discarded += 1
                continue
            return self.type._make(self._struct.unpack(data))
        return None


class Area:
    """The shared memory. The client makes it (Area.create()), the overlay process opens it by name."""

    def __init__(self, name: str, create: bool = False):
        self.name, self._owner = name, create
        if sys.platform == "win32":
            self._memory = mmap.mmap(-1, SIZE, tagname=name)
        else:
            flags = os.O_RDWR | (os.O_CREAT | os.O_EXCL if create else 0)
            handle = os.open(name, flags, 0o600)
            try:
                if create:
                    os.ftruncate(handle, SIZE)
                self._memory = mmap.mmap(handle, SIZE)
            finally:
                os.close(handle)
        self.state = Block(self._memory, 0, "State", STATE_FIELDS)
        self.context = Block(self._memory, 1024, "Context", CONTEXT_FIELDS)
        self.control = Block(self._memory, 2048, "Control", CONTROL_FIELDS)
        self.status = Block(self._memory, 3072, "Status", STATUS_FIELDS)

    @classmethod
    def create(cls) -> "Area":
        name = f"Garage16Overlays{LAYOUT}-{uuid.uuid4().hex}"
        return cls("Local\\" + name if sys.platform == "win32" else str(Path(tempfile.gettempdir()) / name), create=True)

    def close(self) -> None:
        try:
            self._memory.close()
        except (BufferError, ValueError):
            pass
        if self._owner and sys.platform != "win32":
            Path(self.name).unlink(missing_ok=True)


def text(raw: Optional[bytes]) -> str:
    return (raw or b"").split(b"\x00", 1)[0].decode("utf-8", errors="replace")
