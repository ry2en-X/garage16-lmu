"""
reader.py — Opens LMU's native shared memory ("LMU_Data") and yields one
Frame per tick for the player's own vehicle.

Corrected from an earlier version that targeted the classic third-party
rFactor2 plugin's two named files ($rFactor2SMMP_Telemetry$ /
$rFactor2SMMP_Scoring$) and a version-counter tearing check that doesn't
exist in this format. LMU exposes a single named mapping, "LMU_Data" (see
client/lmu/structs.py for the full provenance/confidence notes on the
struct layout), and signals updates via a companion named Windows Event,
"LMU_Data_Event" — not a per-buffer mVersionUpdateBegin/mVersionUpdateEnd
pair. There is nothing to spin-and-compare on these buffers.

CONFIRMED via real LMU verification (2026-09-25), reproduced
twice in clean, single-process runs: the previous approach
(`mmap.mmap(-1, size, tagname, access=mmap.ACCESS_READ)`) does NOT reliably
fail when LMU isn't running. It printed "Connected." and read 0 frames for
the entire run with LMU fully closed — the mapping was silently created
fresh (zero-filled) rather than raising, contradicting the assumption the
prior version of this module's docstring documented as unconfirmed. Fixed
by switching to the Win32 `OpenFileMappingW` API directly via ctypes (see
_MappedView below) — it can only OPEN an existing mapping, never create
one, so it has no such ambiguity. No new dependency (no pywin32 needed).

One thing this module still cannot verify without a real, running copy of
the game on Windows: whether waiting on the "LMU_Data_Event" object
(instead of this module's read-twice-and-compare fallback) is needed in
practice to avoid torn reads. Tracked as a follow-up in README.md rather
than guessed at here.
"""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass
from typing import Iterator, Optional

from client.lmu.structs import (
    SHARED_MEMORY_NAME,
    ScoringInfoV01,
    SharedMemoryObjectOut,
    TelemInfoV01,
    VehicleScoringInfoV01,
    validate_scoring_info,
)

# FILE_MAP_READ — grants read access to an existing mapping, matching the
# read-only relationship this client has to LMU's shared memory. This
# client never requests FILE_MAP_WRITE, so it can never corrupt what LMU
# writes even if something in this module were buggy.
_FILE_MAP_READ = 0x0004


def _get_last_error() -> object:
    """ctypes.get_last_error() only exists on Windows (it reads the
    thread-local Win32 error set by use_last_error=True calls) — this
    thin wrapper keeps the module importable and its error-path logic
    testable on any platform. On real Windows this calls the genuine
    function exactly as before; elsewhere it just can't retrieve a Win32
    error code (there isn't one), so it returns None for the diagnostic
    message rather than crashing this already-failing path."""
    fn = getattr(ctypes, "get_last_error", None)
    return fn() if fn is not None else None


class SharedMemoryNotFound(Exception):
    """Raised when LMU's shared memory segment can't be opened — the game
    isn't running, hasn't reached a session yet, or shared memory output
    isn't enabled in its settings."""


@dataclass
class Frame:
    telemetry: TelemInfoV01
    scoring: VehicleScoringInfoV01
    session: ScoringInfoV01


class _MappedView:
    """A Win32 OpenFileMappingW + MapViewOfFile pair, wrapped for this
    module's use. Replaces the earlier mmap.mmap()-based approach — see
    this module's docstring for why.

    OpenFileMappingW ONLY opens a mapping that already exists; it returns
    NULL (no handle) rather than creating one when it doesn't. That is
    exactly the "is LMU actually running" signal this module needs, with
    none of mmap.mmap()'s ambiguity between "opened an existing mapping"
    and "silently created a fresh one".

    Uses ctypes directly against kernel32 — no pywin32 dependency needed.
    """

    def __init__(self, name: str, size: int):
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.OpenFileMappingW.restype = ctypes.c_void_p
        self._kernel32.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        self._kernel32.MapViewOfFile.restype = ctypes.c_void_p
        self._kernel32.MapViewOfFile.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t,
        ]
        # BUGFIX (found via real Windows execution, 2026-09-26): without
        # explicit argtypes, ctypes falls back to its default marshalling
        # for a bare Python int argument — effectively a 32-bit int. A
        # real 64-bit process address/handle overflows that on every
        # call, so UnmapViewOfFile/CloseHandle crashed on every clean
        # shutdown (Ctrl+C, close()) with "int too long to convert" —
        # never surfaced before because nothing had exercised a real
        # close() against a real (large) address until this session's
        # actual Windows run.
        self._kernel32.UnmapViewOfFile.restype = ctypes.c_int
        self._kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        self._kernel32.CloseHandle.restype = ctypes.c_int
        self._kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

        self._size = size
        self._handle = self._kernel32.OpenFileMappingW(_FILE_MAP_READ, False, name)
        if not self._handle:
            raise SharedMemoryNotFound(
                f"Could not open shared memory '{name}' (OpenFileMappingW returned NULL, "
                f"GetLastError={_get_last_error()}) — is LMU running with shared "
                "memory output enabled, and in an active session?"
            )

        self._address = self._kernel32.MapViewOfFile(self._handle, _FILE_MAP_READ, 0, 0, size)
        if not self._address:
            error = _get_last_error()
            self._kernel32.CloseHandle(self._handle)
            self._handle = None
            raise SharedMemoryNotFound(
                f"Could not map view of shared memory '{name}' (MapViewOfFile failed, "
                f"GetLastError={error})."
            )

    def read_bytes(self) -> bytes:
        return ctypes.string_at(self._address, self._size)

    def close(self) -> None:
        if getattr(self, "_address", None):
            self._kernel32.UnmapViewOfFile(self._address)
            self._address = None
        if getattr(self, "_handle", None):
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


# V1.0.7: how long nothing may change in the shared memory before its content counts as standing still, and how
# often it is then opened anew. Windows keeps a mapping alive for as long as ANY program holds it — ours included:
# after the game was closed, our own view went on showing its last moment for ever ("Connected", a car on track).
STILL_AFTER_S = 2.0
REOPEN_EVERY_S = 2.0


class LMUSharedMemoryReader:
    def __init__(self, shared_memory_name: str = SHARED_MEMORY_NAME):
        self._name = shared_memory_name
        self._view: Optional[_MappedView] = None
        # Set by stream(still_after=...): True while the content does not change (paused, a quiet menu, or closed)
        self.still = False
        self.alive = False       # the content changed within the last seconds: the game really writes
        self.has_car = False     # the last look found a car of the player (also while everything stands still)
        # V1.0.9, measuring only: how often a look at the memory was thrown away because the game wrote in between.
        # Two plain counters of the reading thread; another thread only reads them (read_stats()).
        self.reads = 0
        self.torn_reads = 0
        self._size = ctypes.sizeof(SharedMemoryObjectOut)

    def open(self) -> None:
        if self._view is not None:
            return  # already open — stream() no longer redundantly reopens, see below
        self._view = self._open_map()

    def _open_map(self) -> _MappedView:
        """Opens the existing "LMU_Data" mapping. Raises SharedMemoryNotFound
        (from _MappedView) if it doesn't exist — see this module's and
        _MappedView's docstrings for why this no longer uses mmap.mmap()."""
        return _MappedView(self._name, self._size)

    def close(self) -> None:
        if self._view is not None:
            self._view.close()
            self._view = None

    def reopen(self) -> None:
        """Lets go of the mapping and opens it again. When only this client still held it, the game is gone and
        this raises SharedMemoryNotFound; when the game (or another tool) holds it, nothing is lost."""
        self.close()
        self.open()

    def read_stats(self) -> dict:
        """For the diagnostics file: looks at the shared memory since Garage16 was started, how many of them were torn and
        thrown away, and their share in percent (None before the first look)."""
        reads, torn = self.reads, self.torn_reads
        return {"reads": reads, "torn": torn, "torn_percent": round(100 * torn / reads, 4) if reads else None}

    def _activity_mark(self, frame: Optional[Frame]) -> object:
        """Something that changes as long as the game writes: the clock of the player's car, and without a car the
        whole session block (its clock, the number of cars, the track)."""
        if frame is not None:
            return (frame.telemetry.elapsed_time, getattr(frame.session, "current_et", None))
        address = getattr(self._view, "_address", None)
        if not address:
            return None
        info = SharedMemoryObjectOut.from_address(address).scoring.scoring_info
        return ctypes.string_at(ctypes.addressof(info), ctypes.sizeof(info))

    def _read_object(self) -> SharedMemoryObjectOut:
        """Read the whole top-level struct, guarding against a torn read
        by reading twice and comparing. This format doesn't expose a
        version-counter pair to check cheaply (see module docstring), so
        this is a full second read+compare rather than a 4-byte counter
        check — more expensive, but the only tearing guard available
        without adding a Win32 Event-wait dependency.
        """
        assert self._view is not None
        first = self._view.read_bytes()
        second = self._view.read_bytes()
        if first != second:
            # Torn read — the game wrote to the buffer between our two
            # reads. Caller retries on the next tick; this one is skipped.
            raise _TornRead()
        return SharedMemoryObjectOut.from_buffer_copy(first)

    @staticmethod
    def _stable_copy(live):
        """A private copy of one struct inside the shared memory, read twice and compared (the
        same torn-read guard as _read_object, for just the bytes that are used)."""
        address, size = ctypes.addressof(live), ctypes.sizeof(live)
        first = ctypes.string_at(address, size)
        if ctypes.string_at(address, size) != first:
            raise _TornRead()
        return type(live).from_buffer_copy(first)

    def _read_regions(self) -> Optional[Frame]:
        """Copies only what a Frame needs — the session info (ScoringInfoV01), the
        player's TelemInfoV01 (~1.9 KB) and the player's VehicleScoringInfoV01 — instead of the
        whole 317 KiB struct (all vehicles) three times per frame. Measured: ~296 µs and 58 MB/s
        of copying at 60 Hz before, a few µs now. The few integers needed to FIND those regions
        (player index, vehicle count, ids) are read straight from the live view; every region
        that is returned is a stable private copy."""
        live = SharedMemoryObjectOut.from_address(self._view._address)
        scoring_info = self._stable_copy(live.scoring.scoring_info)
        if not validate_scoring_info(scoring_info):
            return None
        telemetry = live.telemetry
        if not telemetry.player_has_vehicle:
            return None
        player_idx = telemetry.player_vehicle_idx
        if not (0 <= player_idx < telemetry.telem_info._length_):
            return None
        player_telemetry = self._stable_copy(telemetry.telem_info[player_idx])
        vehicles = live.scoring.veh_scoring_info
        num_vehicles = min(scoring_info.num_vehicles, vehicles._length_)
        for i in range(max(num_vehicles, 0)):
            if vehicles[i].id == player_telemetry.id:
                player_scoring = self._stable_copy(vehicles[i])
                if player_scoring.id != player_telemetry.id:
                    return None  # the slot changed hands between finding and copying it
                return Frame(telemetry=player_telemetry, scoring=player_scoring, session=scoring_info)
        return None

    def game_version(self) -> Optional[int]:
        """LMU's own version number (SharedMemoryGeneric.game_version), None when it cannot be read. For the
        debug recording's file header (client/telemetry/debug_recording.py) and, since V1.1, for every lap. It is a
        plain integer; how it relates to names like "1.5" is not documented, so it is only ever shown as that number."""
        view = self._view
        if view is None or not getattr(view, "_address", None):
            return None
        try:
            return int(SharedMemoryObjectOut.from_address(view._address).generic.game_version)
        except Exception:  # noqa: BLE001
            return None

    def read_vehicle_catalog(self) -> list:
        """Every car in the session as [{"veh_file", "model", "class", "name"}].

        Called every few seconds (not per frame) by the telemetry loop. Reads only a few
        short strings per car straight from the live view — no copy of the 317 KiB struct.
        A torn read can at worst garble one string for one call; the next call repeats it,
        and the server only learns pairs it sees consistently (server/catalog/car_identity.py).
        Returns [] when nothing can be read (no view, no session, a platform without the
        mapping)."""
        view = self._view
        if view is None or not getattr(view, "_address", None):
            return []
        try:
            live = SharedMemoryObjectOut.from_address(view._address)
            vehicles = live.scoring.veh_scoring_info
            count = min(max(int(live.scoring.scoring_info.num_vehicles), 0), vehicles._length_)
            telemetry = live.telemetry.telem_info
            active = min(max(int(live.telemetry.active_vehicles), 0), telemetry._length_)
            models = {}
            for j in range(active):
                models[int(telemetry[j].id)] = model_text(bytes(telemetry[j].vehicle_model))
            out = []
            for i in range(count):
                v = vehicles[i]
                veh_file = _text(bytes(v.veh_filename))
                if not veh_file:
                    continue
                out.append({
                    "veh_file": veh_file,
                    "model": models.get(int(v.id), ""),
                    "class": _text(bytes(v.vehicle_class)),
                    "name": _text(bytes(v.vehicle_name)),
                })
            return out
        except Exception:  # noqa: BLE001 — purely informational, must never break recording
            return []

    def read(self) -> Optional[Frame]:
        """Read one snapshot and return the player's Frame, or None if no
        player vehicle is currently active (e.g. at a menu between
        sessions)."""
        if self._view is None:
            raise RuntimeError("open() must be called before read().")

        self.reads += 1
        if getattr(self._view, "_address", None):
            try:
                return self._read_regions()
            except _TornRead:
                self.torn_reads += 1
                return None

        try:
            obj = self._read_object()
        except _TornRead:
            self.torn_reads += 1
            return None

        scoring_info = obj.scoring.scoring_info
        if not validate_scoring_info(scoring_info):
            # The one region of this struct without an independently
            # confirmed byte layout (see structs.py) — if it looks wrong,
            # don't hand out a Frame built on top of a probably-misaligned
            # read. Logging is the caller's job; this just declines to
            # yield a frame for this tick.
            return None

        telemetry_data = obj.telemetry
        if not telemetry_data.player_has_vehicle:
            return None
        player_idx = telemetry_data.player_vehicle_idx
        if not (0 <= player_idx < telemetry_data.telem_info._length_):
            return None

        player_telemetry = telemetry_data.telem_info[player_idx]

        player_scoring = None
        num_vehicles = min(scoring_info.num_vehicles, obj.scoring.veh_scoring_info._length_)
        for i in range(max(num_vehicles, 0)):
            candidate = obj.scoring.veh_scoring_info[i]
            if candidate.id == player_telemetry.id:
                player_scoring = candidate
                break
        if player_scoring is None:
            return None

        return Frame(telemetry=player_telemetry, scoring=player_scoring, session=scoring_info)

    def stream(self, poll_hz: float = 20.0, idle_seconds: Optional[float] = None,
               still_after: Optional[float] = None) -> Iterator[Optional[Frame]]:
        """Poll at `poll_hz` and yield a Frame each time one is available.
        Does not call open() itself — the caller controls the open/retry
        lifecycle (see client/main.py's telemetry_loop) so a
        SharedMemoryNotFound from open() and one from a mid-stream game
        restart are handled by the same retry path instead of two
        different ones.

        With `idle_seconds`, None is yielded whenever no frame arrived for that
        long (menu, garage) — the caller can then release a lap held for its late window
        (LapParser.idle). Without it, nothing changes for existing callers.

        With `still_after` (V1.0.7) a frame is only handed out while the game really writes: the first one
        after the content has changed once, none any more when it stood still for that many seconds
        (`self.still` is True then). Every REOPEN_EVERY_S of standstill the mapping is opened anew, which raises
        SharedMemoryNotFound when the game was closed.
        """
        if self._view is None:
            raise RuntimeError("open() must be called before stream().")
        period = 1.0 / poll_hz
        quiet_since = changed_at = reopened_at = time.monotonic()
        self.still = self.alive = False
        mark = None
        while True:
            frame = self.read()
            if still_after is not None:
                now = time.monotonic()
                seen = self._activity_mark(frame)
                if mark is None:
                    mark = seen
                elif seen is not None and seen != mark:
                    mark, changed_at, self.alive, self.still = seen, now, True, False
                self.has_car = frame is not None
                if now - changed_at >= still_after:
                    self.still, self.alive = True, False
                    if now - reopened_at >= REOPEN_EVERY_S:
                        reopened_at = now
                        self.reopen()
                if not self.alive:
                    frame = None
            if frame is not None:
                quiet_since = time.monotonic()
                yield frame
            elif idle_seconds is not None and time.monotonic() - quiet_since >= idle_seconds:
                quiet_since = time.monotonic()
                yield None
            time.sleep(period)


# LMU's mVehicleModel is char[30] — a longer model name arrives cut after 29
# characters (server/catalog/car_identity.py). The cut is only visible BEFORE whitespace is stripped
# (a name cut right after a space would look complete), so it is marked here, at the source.
MODEL_NAME_MAX_CHARS = 29
CUT_MARK = "…"


def model_text(raw) -> str:
    """LMU's model name as clean text, with CUT_MARK appended when LMU cut it."""
    if not isinstance(raw, (bytes, bytearray)):
        return str(raw or "").strip()
    head = bytes(raw).split(b"\x00", 1)[0]
    text = _text(head)
    if text and len(head) >= MODEL_NAME_MAX_CHARS and not text.endswith(CUT_MARK):
        text += CUT_MARK
    return text


def _text(raw: bytes) -> str:
    """A NUL-terminated C string from shared memory as clean text ('' if unusable)."""
    head = raw.split(b"\x00", 1)[0]
    try:
        text = head.decode("utf-8").strip()
    except UnicodeDecodeError:
        text = head.decode("latin-1").strip()  # rFactor-style Windows-1252 strings
    return text if text and text.isprintable() else ""


class _TornRead(Exception):
    """Internal signal for "buffer changed between our two reads" — never
    escapes this module."""
