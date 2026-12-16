"""debug_recording.py — the raw timing values of ONE lap, in a file, to find out what LMU really delivers.

Why: on some tracks (Le Mans was reported) lap times seem to arrive in whole seconds. Whether LMU itself writes
whole seconds into its shared memory, or Garage16 rounds somewhere, can only be told by looking at the unchanged
values around the finish line. The settings window has a switch for this (default off); it switches itself off
again after one complete lap.

How it stays out of the way of the normal recording: the telemetry loop only calls feed(frame), which copies about
40 numbers into a small dictionary and puts it into a bounded queue (nothing happens while the switch is off, and
a full queue drops the snapshot instead of waiting). Everything else — deciding what to keep, writing the file — runs
in a thread of its own. The normal lap recording, the parser and the upload never read anything from here.

What happens:
  1. armed          the switch is on; the recording waits for the next start of a lap (telemetry lap number goes up).
                    The last seconds before are kept in memory ("pre-roll"). A change of track or session, or a lap
                    number that goes back (a new session starts again at 0), starts the waiting again: such a
                    start is no lap.
  2. recording      from that line over the whole lap to 6 seconds after the next line. Rows are written whenever
                    one of the timing values changes, every 0.5 s otherwise, and every frame within 3 seconds of
                    the line at either end.
  3. done           a summary is added, the switch is off again (also in client_config.json), the file stays.
If the track or the session changes during the lap, the unfinished file is deleted and the recording waits again.
The same for a lap that is no use for the question — a lap with pit lane in it (in or out lap), or without a lap time
from LMU: its file is deleted, the switch STAYS ON and the next lap is recorded. The switch only goes off after a
lap that has what is needed (V1.0.6 WP-11d: there is only one try on the Le Mans lap).

File: <laps folder>/_debug/lap_timing_<track>_<date>_<time>.jsonl — one JSON object per line ("JSON Lines"), the
folder is not scanned for laps (client/telemetry/recorder.py reads *.json only). Format (also in notes/WP-8.md):
  {"type": "header", "format": "garage16-lap-timing/1", ...}      what, when, client and LMU version, track, car
  {"type": "row", "reason": "pre|start|change|tick|dense|end", "t": <s since the first row>, "tele": {...}, "scoring": {...}, "session": {...}}
  {"type": "summary", ...}                                         the values around the finish line, whole seconds yes/no
All numbers are the raw values, never rounded (Python's shortest text that reads back as the very same number).
Nothing that names a person is written: no driver or player name, profile file name, server name, e-mail, token, or
any other car — and not the livery / team name of the own car either (it can be a personal one): the car model and
class are enough for the question.
"""

from __future__ import annotations

import json
import logging
import math
import queue
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional

logger = logging.getLogger("garage16.lap_timing")  # not "garage16.debug…": tests/deploy/test_domain_config.py looks for the domain "garage16.de" in the code

SETTING_KEY = "debug_recording"
FORMAT = "garage16-lap-timing/1"
FOLDER = "_debug"

OFF, ARMED, RECORDING, DONE = "off", "armed", "recording", "done"

TICK_SECONDS = 0.5            # a row at least this often
DENSE_SECONDS = 3.0           # every frame this long around each finish line
AFTER_END_SECONDS = 6.0       # how long after the second line the recording goes on
PRE_ROLL_SECONDS = 5.0
MAX_BYTES = 8 * 1024 * 1024   # a lap is far less; this is the guard against a runaway file
QUEUE_SIZE = 4000             # ~ 1 minute of frames; beyond it snapshots are dropped, never waited for

# What is copied. (struct, field) lists: only numbers; nothing that holds a name.
TELE_FIELDS = ("elapsed_time", "lap_number", "lap_start_et", "delta_time", "current_sector")
SCORING_FIELDS = ("last_lap_time", "last_sector1", "last_sector2", "cur_sector1", "cur_sector2", "best_lap_time", "best_sector1",
                  "best_sector2", "best_lap_sector1", "best_lap_sector2", "lap_start_et", "lap_dist", "time_into_lap",
                  "estimated_lap_time", "total_laps", "sector", "finish_status", "in_pits", "count_lap_flag", "place")
SESSION_FIELDS = ("current_et", "end_et", "session", "game_phase", "lap_dist")
# A change in one of these (and nothing else) makes a row of its own
WATCHED = {"tele": ("lap_number", "lap_start_et", "current_sector"),
           "scoring": ("last_lap_time", "last_sector1", "last_sector2", "best_lap_time", "best_sector1", "best_sector2",
                       "best_lap_sector1", "best_lap_sector2", "lap_start_et", "total_laps", "sector", "finish_status",
                       "in_pits", "count_lap_flag")}

_STOP = object()


def _value(raw):
    if isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, (int, float)):
        return raw
    return None


def snapshot(frame) -> dict:
    """The numbers of one frame (client/telemetry/reader.py Frame). Cheap: about 40 attribute reads."""
    def take(source, names) -> dict:
        return {name: _value(getattr(source, name, None)) for name in names}

    return {"mono": time.monotonic(), "tele": take(frame.telemetry, TELE_FIELDS), "scoring": take(frame.scoring, SCORING_FIELDS),
            "session": take(frame.session, SESSION_FIELDS),
            "_track": _text(frame.session.track_name),
            "_model": _text(getattr(frame.telemetry, "vehicle_model", b"")), "_class": _text(getattr(frame.scoring, "vehicle_class", b""))}


def _text(raw) -> str:
    try:
        return bytes(raw).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
    except (TypeError, ValueError):
        return ""


def decimals(value) -> int:
    """How many decimal places the number's shortest text has (0 for 208.0, 3 for 208.412)."""
    if not isinstance(value, float) or not math.isfinite(value):
        return 0
    text = repr(value)
    if "." not in text or "e" in text:
        return 6
    fraction = text.split(".")[1]
    return 0 if fraction == "0" else len(fraction)


def is_whole_seconds(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 and abs(value - round(value)) < 1e-9


def summarise(rows: List[dict], boundary_index: int, boundary_mono: float) -> dict:
    """The values around the finish line that ends the lap: `rows` are the written rows (dicts as in the file),
    `boundary_index` the row at which the telemetry lap number changed for the second time."""
    before = rows[boundary_index - 1] if boundary_index > 0 else None
    after_rows = rows[boundary_index:]
    last = after_rows[-1] if after_rows else None
    seen: List[dict] = []
    for row in after_rows:
        value = row["scoring"].get("last_lap_time")
        if not seen or seen[-1]["last_lap_time"] != value:
            seen.append({"after_s": round(row["mono"] - boundary_mono, 6), "last_lap_time": value,
                         "last_sector1": row["scoring"].get("last_sector1"), "last_sector2": row["scoring"].get("last_sector2")})
    # a sector LMU did not give (0 or -1) says nothing about whole seconds
    times = [v for v in (last["scoring"].get("last_lap_time") if last else None, last["scoring"].get("last_sector1") if last else None,
                         last["scoring"].get("last_sector2") if last else None) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0]
    final = last["scoring"].get("last_lap_time") if last else None
    own_clock = None
    if before is not None:
        own_clock = {"time_into_lap_before_line": before["scoring"].get("time_into_lap"),
                     "elapsed_minus_lap_start_before_line": _diff(before["tele"].get("elapsed_time"), before["tele"].get("lap_start_et")),
                     "scoring_lap_start_et_before_line": before["scoring"].get("lap_start_et")}
    start_index = next((i for i, row in enumerate(rows) if row["reason"] == "start"), None)
    start_et = _settled_et(rows, start_index, "tele") if start_index is not None else None
    end_et = _settled_et(rows, boundary_index, "tele")
    from_clock = _diff(end_et, start_et)
    flag = before["scoring"].get("count_lap_flag") if before else None
    return {
        "lap_time_from_the_two_lap_start_et": from_clock,
        "lap_time_from_the_two_lap_start_et_minus_last_lap_time": _diff(from_clock, final),
        "count_lap_flag_before_line": flag,
        "lap_valid_by_lmu": (flag == 2) if isinstance(flag, (int, float)) and not isinstance(flag, bool) else None,
        "last_lap_time_before_line": before["scoring"].get("last_lap_time") if before else None,
        "last_lap_time_after_line": final,
        "last_sector1_after_line": last["scoring"].get("last_sector1") if last else None,
        "last_sector2_after_line": last["scoring"].get("last_sector2") if last else None,
        "best_lap_time_after_line": last["scoring"].get("best_lap_time") if last else None,
        "values_of_last_lap_time_after_line": seen,
        "last_lap_time_is_whole_seconds": is_whole_seconds(final),
        "all_timing_values_whole_seconds": bool(times) and all(is_whole_seconds(v) for v in times),
        "decimals_of_last_lap_time": decimals(final),
        "own_clock": own_clock,
        "reading_hint": "last_lap_time_is_whole_seconds true = LMU itself delivers whole seconds here; false with "
                        "decimals_of_last_lap_time 3 or more = LMU delivers milliseconds and any rounding happens later.",
    }


def _settled_et(rows: List[dict], index: Optional[int], group: str):
    """The lap_start_et of the lap that began at row `index` (a line): the value of the last row within half a second
    after it — LMU writes it a frame or two after the lap number changes."""
    if index is None or not 0 <= index < len(rows):
        return None
    line = rows[index]["mono"]
    value = None
    for row in rows[index:]:
        if row["mono"] - line > 0.5:
            break
        value = row[group].get("lap_start_et")
    return value


def _diff(a, b):
    return a - b if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None


class DebugRecording:
    """The switch and the recorder. Create once; call feed(frame) for every frame from the telemetry thread."""

    def __init__(self, folder: Path, client_version: str = "", game_version: Callable[[], Optional[int]] = lambda: None,
                 read_setting: Optional[Callable[[str, object], object]] = None, write_setting: Optional[Callable[[str, object], None]] = None):
        from client import config

        self.folder = Path(folder)
        self.client_version = client_version
        self._game_version = game_version
        self._read = read_setting or config.read_setting
        self._write = write_setting or config.write_setting
        self._queue: "queue.Queue[object]" = queue.Queue(maxsize=QUEUE_SIZE)
        self._armed = self._read(SETTING_KEY, False) is True
        self._reset_requested = False
        self.state = ARMED if self._armed else OFF
        self.last_file: Optional[Path] = None
        self.dropped = 0
        self._thread: Optional[threading.Thread] = None
        self._reset_run()
        if self._armed:
            self._start_thread()

    # ------------------------------------------------------------------ the switch

    @property
    def armed(self) -> bool:
        return self._armed

    def arm(self) -> None:
        self._reset_requested = True          # the writer thread starts over (it owns the run, not this thread)
        self._armed = True
        self.state = ARMED
        self._write(SETTING_KEY, True)
        self._start_thread()

    def disarm(self) -> None:
        self._armed = False
        self._reset_requested = True
        if self.state != DONE:
            self.state = OFF
        self._write(SETTING_KEY, False)

    def status(self) -> tuple:
        """(state, path of the last finished file or None) for the settings window."""
        return self.state, self.last_file

    def close(self) -> None:
        if self._thread is not None:
            self._queue.put(_STOP)
            self._thread.join(timeout=5)
            self._thread = None

    # ------------------------------------------------------------------ from the telemetry thread

    def feed(self, frame) -> None:
        """Called for every frame while armed. Never blocks, never raises."""
        if not self._armed:
            return
        try:
            self._queue.put_nowait(snapshot(frame))
        except queue.Full:
            self.dropped += 1
        except Exception:  # noqa: BLE001 — a debug aid must never disturb the recording
            logger.debug("snapshot failed", exc_info=True)

    # ------------------------------------------------------------------ the writer thread

    def _start_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="debug-recording", daemon=True)
            self._thread.start()

    def _reset_run(self) -> None:
        self._pre: Deque[dict] = deque()
        self._rows: List[dict] = []
        self._file = None
        self._path: Optional[Path] = None
        self._bytes = 0
        self._first_lap: Optional[int] = None
        self._end_index: Optional[int] = None
        self._end_mono = 0.0
        self._start_mono = 0.0
        self._start_mono_line = 0.0
        self._last_written: Optional[dict] = None
        self._last_write_mono = 0.0
        self._identity: Dict[str, object] = {}
        self._truncated = False
        self._lap_number = None
        self._armed_identity = None         # (track, session) while waiting
        self._tail: Deque[dict] = deque()   # snapshots since the last written row, for the dense end of the lap

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                item = None
            if self._reset_requested:
                self._reset_requested = False
                self._discard_unfinished()
                self._reset_run()
            if item is None:
                continue
            if item is _STOP:
                self._discard_unfinished()
                return
            try:
                if self._armed:
                    self._handle(item)
            except Exception:  # noqa: BLE001
                logger.exception("Debug recording failed — switching it off")
                self._abort_off()

    def _handle(self, snap: dict) -> None:
        if not self._armed or self.state not in (ARMED, RECORDING):
            return
        lap = snap["tele"].get("lap_number")
        if self.state == ARMED:
            identity = (snap["_track"], snap["session"].get("session"))
            if identity != self._armed_identity or not isinstance(lap, int) or (self._first_lap is not None and lap < self._first_lap):
                # Another track or session, or the lap number went back (a session starts again at 0): what was seen
                # so far is from another place, and the number that follows is no new lap of this one
                self._armed_identity = identity
                self._pre.clear()
                self._first_lap = lap if isinstance(lap, int) else None
            self._pre.append(snap)
            while self._pre and snap["mono"] - self._pre[0]["mono"] > PRE_ROLL_SECONDS:
                self._pre.popleft()
            if self._first_lap is None:
                self._first_lap = lap if isinstance(lap, int) else None
            elif isinstance(lap, int) and lap > self._first_lap and lap >= 1:
                self._begin(snap)
            return
        # recording
        if (snap["_track"], snap["session"].get("session")) != (self._identity["track_name"], self._identity["session_type"]) \
                or (self._end_index is None and isinstance(lap, int) and isinstance(self._lap_number, int) and lap < self._lap_number):
            self._start_over("track, session or lap number changed during the lap")
            return
        if self._end_index is None and lap != self._lap_number:
            # The last DENSE_SECONDS before the line were only kept in memory: write them now, frame by frame, so
            # that the value "before the line" in the summary is the one of the last frame and not up to half a
            # second old
            for old in self._tail:
                self._write_row(old, "dense", force=True)
            self._tail.clear()
            self._end_mono = snap["mono"]
            self._write_row(snap, "end", force=True)
            self._end_index = len(self._rows) - 1
            return
        if self._end_index is None:
            # Frames wait DENSE_SECONDS in memory; the one that gets too old is written (or not) by the ordinary rule
            self._tail.append(snap)
            while self._tail and snap["mono"] - self._tail[0]["mono"] > DENSE_SECONDS:
                old = self._tail.popleft()
                reason = self._reason(old)
                if reason:
                    self._write_row(old, reason, force=True)
        else:
            reason = self._reason(snap)
            if reason:
                self._write_row(snap, reason, force=True)
        if self._end_index is not None and snap["mono"] - self._end_mono >= AFTER_END_SECONDS:
            self._finish()

    def _start_over(self, why: str) -> None:
        """Throws the unfinished file away and waits for the next lap; the switch stays on."""
        logger.info("Debug recording: %s — the unfinished file is deleted, waiting for the next lap", why)
        self._discard_unfinished()
        self._reset_run()
        self.state = ARMED

    def _begin(self, snap: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        slug = "".join(ch if ch.isalnum() else "_" for ch in snap["_track"].lower()).strip("_")[:40] or "track"
        self._path = self.folder / f"lap_timing_{slug}_{datetime.now():%Y%m%d_%H%M%S}.jsonl.part"
        self._file = self._path.open("w", encoding="utf-8")
        self._lap_number = snap["tele"].get("lap_number")
        self._start_mono = self._pre[0]["mono"] if self._pre else snap["mono"]
        self._start_mono_line = snap["mono"]
        # No vehicle_name: that is the livery / team name, which can be a personal one — model and class are enough
        self._identity = {"track_name": snap["_track"], "vehicle_model": snap["_model"],
                          "vehicle_class": snap["_class"], "session_type": snap["session"].get("session")}
        header = {"type": "header", "format": FORMAT, "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                  "client_version": self.client_version, "lmu_game_version": self._safe_game_version(), **self._identity,
                  "lap_number_recorded": self._lap_number,
                  "rows": f"a row when a timing value changes, every {TICK_SECONDS} s otherwise, every frame within "
                          f"{DENSE_SECONDS} s of the line at the start and at the end of the lap ('reason'); 't' is seconds "
                          "since the first row; every number is the raw value",
                  "privacy": "no driver, player, profile or server name, no e-mail address, no token, no other car"}
        self._put(header)
        for old in self._pre:
            if old is not snap:
                self._write_row(old, "pre", force=True)
        self._write_row(snap, "start", force=True)
        self.state = RECORDING

    def _safe_game_version(self):
        try:
            return self._game_version()
        except Exception:  # noqa: BLE001
            return None

    def _reason(self, snap: dict) -> str:
        if self._last_written is None:
            return "change"
        if snap["mono"] - self._start_mono_line <= DENSE_SECONDS or (
                self._end_index is not None and snap["mono"] - self._end_mono <= DENSE_SECONDS):
            return "dense"
        for group, names in WATCHED.items():
            if any(snap[group].get(name) != self._last_written[group].get(name) for name in names):
                return "change"
        return "tick" if snap["mono"] - self._last_write_mono >= TICK_SECONDS else ""

    def _put(self, obj: dict) -> None:
        line = json.dumps(obj, separators=(",", ":"), allow_nan=True) + "\n"
        self._bytes += len(line.encode("utf-8"))
        if self._file is not None:
            self._file.write(line)

    def _write_row(self, snap: dict, reason: str, force: bool = False) -> None:
        if self._bytes >= MAX_BYTES:
            self._truncated = True
            return
        row = {"type": "row", "reason": reason, "t": round(snap["mono"] - self._start_mono, 6), "mono": snap["mono"],
               "tele": snap["tele"], "scoring": snap["scoring"], "session": snap["session"]}
        self._rows.append(row)
        self._last_written, self._last_write_mono = snap, snap["mono"]
        public = {key: value for key, value in row.items() if key != "mono"}
        self._put(public)

    def _unusable(self) -> str:
        """Why the lap just recorded is no use for the question (\"\" when it is): a lap with pit lane in it, or without a lap
        time from LMU (the whole point is the time around the line)."""
        if self._truncated:
            return ""             # the size limit cut it short: the file says so itself ("truncated"), nothing to judge
        index = self._end_index if self._end_index is not None else len(self._rows) - 1
        lap_rows = [row for row in self._rows[:index + 1] if row["reason"] != "pre"]
        if any(row["scoring"].get("in_pits") for row in lap_rows):
            return "the lap has pit lane in it (in or out lap)"
        last = self._rows[-1] if self._rows else None
        time_value = last["scoring"].get("last_lap_time") if last else None
        if self._end_index is None or not isinstance(time_value, (int, float)) or isinstance(time_value, bool) or time_value <= 0:
            return "LMU gave no lap time for it"
        return ""

    def _finish(self) -> None:
        if self._file is None or self._path is None:
            return
        problem = self._unusable()
        if problem:
            self._start_over(f"{problem}")      # the one try is not used up: the switch stays on
            return
        index = self._end_index if self._end_index is not None else len(self._rows) - 1
        summary = summarise(self._rows, index, self._end_mono)
        summary.update({"type": "summary", "rows_written": len(self._rows), "truncated": self._truncated,
                        "snapshots_dropped": self.dropped, "lap_number_recorded": self._lap_number,
                        "complete": self._end_index is not None})
        self._put(summary)
        self._file.close()
        self._file = None
        final = self._path.with_suffix("")          # .jsonl.part -> .jsonl
        self._path.replace(final)
        self.last_file = final
        self.state = DONE
        self._armed = False
        self._reset_run()
        self._write(SETTING_KEY, False)
        logger.info("Debug recording of one lap written to %s", final)

    def _discard_unfinished(self) -> None:
        file, path = self._file, self._path
        self._file = None
        if file is not None:
            try:
                file.close()
            except OSError:
                pass
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self._path = None

    def _abort_off(self) -> None:
        self._discard_unfinished()
        self._armed = False
        self.state = OFF
        self._reset_run()
        self._write(SETTING_KEY, False)
