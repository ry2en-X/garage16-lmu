"""
async_saver.py — writes completed laps to disk on a background thread.

Why this exists: the telemetry loop reads LMU's shared memory at 60 Hz
and calls `recorder.save()` the instant a lap is completed. With the extended
channels a lap is ~15,000 samples x ~180 columns; building the DataFrame and
compressing the parquet file takes a noticeable fraction of a second. Done
inline, the loop would stall right at the start/finish line and the first
metres of the NEXT lap would never be recorded. So the parser hands the finished
lap to this thread and carries on reading frames immediately.

The Lap object is safe to hand over: LapParser starts a brand-new buffer list
for the next lap and never touches the old one again.

Laps are saved strictly in the order they were completed (one worker thread,
FIFO queue). On a clean shutdown `flush()` waits for queued laps, so closing
the app right after a lap does not lose it.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .parser import Lap
from .recorder import LapRecorder

logger = logging.getLogger("garage16.async_saver")

_STOP = object()
# V1.0.7: a virus scanner or a sync tool may hold a new file for a moment — a lap is not given up at the first error
SAVE_TRIES = 3
RETRY_AFTER_S = 2.0


class AsyncLapSaver:
    def __init__(
        self,
        recorder: LapRecorder,
        on_saved: Optional[Callable[[Lap, Optional[Path]], None]] = None,
        on_failed: Optional[Callable[[Lap, Exception], None]] = None,
    ):
        """on_failed(lap, error): the lap could not be written and is lost — the driver must hear of it."""
        self._recorder = recorder
        self._on_saved = on_saved
        self._on_failed = on_failed
        self._queue: "queue.Queue[object]" = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="lap-saver", daemon=True)
        self._thread.start()

    def submit(self, lap: Lap) -> None:
        self._queue.put(lap)

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is _STOP:
                    return
                lap: Lap = item  # type: ignore[assignment]
                try:
                    meta_path = self._save(lap)
                except Exception as exc:  # noqa: BLE001 — one bad lap must never kill the saver
                    logger.exception("Saving lap %s failed", getattr(lap, "lap_number", "?"))
                    meta_path = None
                    if self._on_failed is not None:
                        try:
                            self._on_failed(lap, exc)
                        except Exception:  # noqa: BLE001
                            logger.exception("on_failed callback failed")
                if self._on_saved is not None:
                    try:
                        self._on_saved(lap, meta_path)
                    except Exception:  # noqa: BLE001
                        logger.exception("on_saved callback failed")
            finally:
                self._queue.task_done()

    def _save(self, lap: Lap) -> Optional[Path]:
        for attempt in range(1, SAVE_TRIES):
            try:
                return self._recorder.save(lap)
            except OSError as exc:
                logger.warning("Saving lap %s failed (%s), trying again (%d/%d)", getattr(lap, "lap_number", "?"), exc, attempt, SAVE_TRIES)
                time.sleep(RETRY_AFTER_S)
        return self._recorder.save(lap)

    def flush(self, timeout: float = 15.0) -> bool:
        """Waits until every queued lap is written. True if the queue drained
        within `timeout` seconds."""
        done = threading.Event()

        def _wait() -> None:
            self._queue.join()
            done.set()

        waiter = threading.Thread(target=_wait, daemon=True)
        waiter.start()
        return done.wait(timeout)

    def close(self, timeout: float = 15.0) -> None:
        self.flush(timeout)
        self._queue.put(_STOP)
