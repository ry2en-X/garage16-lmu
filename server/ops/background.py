"""
background.py — what the server does by itself while it runs (V1.0.6).

Several tasks, started by the server's lifespan (server/main.py) and ended with it:

  auto release     the admin's "release after X days" (server/laps/review.py auto_release): every
                   GARAGE16_AUTO_RELEASE_INTERVAL_S seconds (default 900, first run after
                   GARAGE16_AUTO_RELEASE_FIRST_S = 60). It goes through ALL candidates, block after block,
                   every lap in its own short transaction. While the setting is OFF (the default) the task
                   reads that one setting and does nothing else. Several workers and a manual run do not
                   double anything (review._single_run, and the lap is locked and checked again before it is
                   released).
  outline warm-up  once, GARAGE16_PREWARM_DELAY_S (default 5) seconds after the start: the circuit outlines
                   the cards ask for (server/api/v1/circuits.py prewarm_outlines). The start and /health
                   do not wait for it.
  alarm            V1.0.9, only with GARAGE16_ALERT_WEBHOOK_URL: looks for faults every minute and tells a
                   Discord channel (server/ops/alerts.py). `failing` below is what it reports about the others.
  references       V1.1, unless GARAGE16_REFERENCE_TIMES=0: the reference times of Ohne Speed, fetched once a day
                   (server/references/ohne_speed.py). It looks every hour whether they are due; a sheet that
                   cannot be read is no error here, the last good state stays.

How they run: an asyncio task per job, the work itself in a worker thread (a block of laps reads and writes
the database — never on the event loop). A failing cycle is logged and the next one comes at its time; the
loop never ends because of an error. At shutdown `stop` is set — the work ends between two laps /
two layouts — and shutdown() waits a few seconds for it.

GARAGE16_BACKGROUND_TASKS=0 switches all of them off (the test suite does; so can an operator).
The recomputation of the stored lap figures stays what it was, a process of its own started by
docker/entrypoint.sh (server/ops/figures_refresh.py); it fills in laps.lock_spots after an update.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from typing import Callable, Dict, List, Optional

from server.core.database import SessionLocal
from server.core.env import env

logger = logging.getLogger("garage16.background")

DEFAULT_RELEASE_INTERVAL_S = 900.0
DEFAULT_RELEASE_FIRST_S = 60.0
DEFAULT_PREWARM_DELAY_S = 5.0
REFERENCES_FIRST_S, REFERENCES_EVERY_S = 120.0, 3600.0
# V1.1: sign-ins nobody finished (server/accounts/identities.py sweep)
SIGN_INS_FIRST_S, SIGN_INS_EVERY_S = 60.0, 900.0
EDGE_LAPS_FIRST_S = 30.0
CORNERS_FIRST_S, CORNERS_EVERY_S = 45.0, 3600.0
RELEASE_PAUSE_S = 0.05          # between two blocks of laps: leave room for the uploads and the pages
SHUTDOWN_WAIT_S = 10.0


def enabled() -> bool:
    return env("BACKGROUND_TASKS", "1").strip().lower() not in ("0", "false", "no", "off")


def _seconds(name: str, default: float) -> float:
    try:
        return max(float(env(name, str(default))), 0.0)
    except ValueError:
        return default


# ---------------------------------------------------------------- the work (blocking, runs in a thread)

def release_cycle(stop: Optional[threading.Event] = None) -> dict:
    """One pass of the automatic release over every candidate (own session)."""
    from server.laps import review

    db = SessionLocal()
    try:
        return review.auto_release(db, stop=stop, pause_s=RELEASE_PAUSE_S)
    finally:
        db.close()


def edge_laps_cycle(stop: Optional[threading.Event] = None) -> int:
    """V1.2: laps put aside only because of LMU's approximate track edge count (server/laps/scoring.py)."""
    from server.laps import scoring

    db = SessionLocal()
    try:
        done = scoring.count_edge_laps(db)
        if done:
            logger.info("%d laps that were only beyond the approximate track edge count now", len(done))
        return len(done)
    finally:
        db.close()


def corner_lists_cycle(stop: Optional[threading.Event] = None) -> int:
    """V1.2: layouts with enough laps get their fixed corner numbers (server/analysis/corner_list.py)."""
    from server.analysis import corner_list

    db = SessionLocal()
    try:
        return len(corner_list.learn_missing(db))
    finally:
        db.close()


def prewarm_cycle(stop: Optional[threading.Event] = None) -> dict:
    from server.api.v1.circuits import prewarm_outlines

    return prewarm_outlines(stop=stop, pause_s=0.05)


# ---------------------------------------------------------------- the loop

class BackgroundTasks:
    """The server's background jobs. start() inside the running event loop, `await shutdown()` at the end."""

    def __init__(self) -> None:
        self.stop = threading.Event()               # seen by the work in its thread
        self._wake: Optional[asyncio.Event] = None  # ends the waits between two cycles
        self._tasks: List[asyncio.Task] = []
        self.cycles = {"auto_release": 0, "prewarm": 0, "alerts": 0, "references": 0, "sign_ins": 0, "client_releases": 0, "edge_laps": 0, "corner_lists": 0, "errors": 0}
        self.failing: Dict[str, float] = {}         # tasks whose last run ended with an error, since when

    def start(self, *, release: Optional[Callable] = None, prewarm: Optional[Callable] = None,
              alerts: Optional[Callable] = None, references: Optional[Callable] = None,
              sign_ins: Optional[Callable] = None, client_releases: Optional[Callable] = None,
              edge_laps: Optional[Callable] = None, corner_lists: Optional[Callable] = None) -> None:
        """`release` / `prewarm`: the work of the two jobs, `fn(stop_event)` (the real ones by default).
        `alerts`: the alarm's round; None = the alarm is off.
        `references`: the round of the reference times; None = off.
        `sign_ins`: removes sign-ins nobody finished (they hold an email); None = off.
        `client_releases` (V1.1.2): the newest desktop client on GitHub; None = off.
        `edge_laps` (V1.2): once after the start; None = off.
        `corner_lists` (V1.2): fixed corner numbers for new layouts, every hour; None = off."""
        release, prewarm = release or release_cycle, prewarm or prewarm_cycle
        self._wake = asyncio.Event()
        self._tasks = [
            asyncio.create_task(self._loop("auto_release", release, _seconds("AUTO_RELEASE_FIRST_S", DEFAULT_RELEASE_FIRST_S),
                                           _seconds("AUTO_RELEASE_INTERVAL_S", DEFAULT_RELEASE_INTERVAL_S) or None),
                                name="garage16-auto-release"),
            asyncio.create_task(self._loop("prewarm", prewarm, _seconds("PREWARM_DELAY_S", DEFAULT_PREWARM_DELAY_S), None),
                                name="garage16-prewarm"),
        ]
        if alerts is not None:
            from server.ops.alerts import FIRST_S, INTERVAL_S

            self._tasks.append(asyncio.create_task(self._loop("alerts", alerts, FIRST_S, INTERVAL_S), name="garage16-alerts"))
        if references is not None:
            self._tasks.append(asyncio.create_task(self._loop("references", references, REFERENCES_FIRST_S, REFERENCES_EVERY_S),
                                                   name="garage16-references"))
        if sign_ins is not None:
            self._tasks.append(asyncio.create_task(self._loop("sign_ins", sign_ins, SIGN_INS_FIRST_S, SIGN_INS_EVERY_S),
                                                   name="garage16-sign-ins"))
        if corner_lists is not None:
            self._tasks.append(asyncio.create_task(self._loop("corner_lists", corner_lists, CORNERS_FIRST_S, CORNERS_EVERY_S), name="garage16-corner-lists"))
        if edge_laps is not None:
            self._tasks.append(asyncio.create_task(self._loop("edge_laps", edge_laps, EDGE_LAPS_FIRST_S, None), name="garage16-edge-laps"))
        if client_releases is not None:
            from server.ops.client_releases import EVERY_S, FIRST_S

            self._tasks.append(asyncio.create_task(self._loop("client_releases", client_releases, FIRST_S, EVERY_S),
                                                   name="garage16-client-releases"))

    async def _sleep(self, seconds: float) -> bool:
        """Waits; True when the server is shutting down."""
        assert self._wake is not None
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._wake.wait(), timeout=seconds)
        return self._wake.is_set()

    async def _loop(self, name: str, work: Callable, first_s: float, every_s: Optional[float]) -> None:
        """first run after `first_s`, then every `every_s` (None: only once). An error ends the cycle, not the loop."""
        if await self._sleep(first_s):
            return
        while True:
            try:
                await asyncio.to_thread(work, self.stop)
                self.cycles[name] += 1
                self.failing.pop(name, None)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — one failed cycle must not end the task
                self.cycles["errors"] += 1
                self.failing.setdefault(name, time.time())
                logger.exception("Background task %s failed; it tries again at its next time", name)
            if every_s is None or await self._sleep(every_s):
                return

    async def shutdown(self, timeout: float = SHUTDOWN_WAIT_S) -> None:
        """Ends the tasks: the work stops between two laps / layouts; whatever is still running after
        `timeout` seconds is cancelled (the thread ends at its next check)."""
        self.stop.set()
        if self._wake is not None:
            self._wake.set()
        if not self._tasks:
            return
        done, pending = await asyncio.wait(self._tasks, timeout=timeout)
        for task in pending:
            task.cancel()
        if pending:
            logger.warning("Background tasks did not end within %.0f s; cancelled", timeout)
            await asyncio.wait(pending, timeout=1.0)
        self._tasks = []
