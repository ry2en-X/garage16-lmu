"""
main.py — Client entry point.

Wires together:
    reader (shared memory) -> parser (lap/sector detection)
                            -> recorder (local disk, full-fidelity)
                            -> uploader (compressed, signed, background)
                            -> gui (status window)

Run with: python -m client.main
"""

from __future__ import annotations

import argparse
import atexit
import errno
import logging
import os
import queue
import sys
import threading
import time
from dataclasses import replace
from typing import Optional

from client.config import (
    ClientConfig,
    _from_file,
    default_api_url,
    load_config,
    local_retention_days,
    log_file_path,
    read_setting,
    record_level,
    resolve_data_dir,
    save_config,
    write_setting,
    RECORDS_ALL,
)
from client import record_news, review_news
from client.analysis_launcher import AnalysisLauncher
from client.edition import ANALYSIS, VIEW_APP, VIEW_BROWSER, edition, edition_label, preferred_view, set_preferred_view
from client.migration import apply_migration_if_safe, check_for_migration
from client.server_check import run_server_check
from client.update_notice import update_required_notice
from client.gui.app import GarageApp, StatusUpdate, run_in_background
from client.gui.status import (
    BLOCKED_REASONS, SERVER_CONNECTING, SERVER_OFFLINE, SERVER_ONLINE, SERVER_UPDATE, SERVER_UPLOADING, UPLOAD_DONE, UPLOAD_REJECTED,
    UPLOAD_RUNNING, UPLOAD_WAITING, LapResult, Notice, ServerStatus, format_time, server_state_after_upload,
)
from client.i18n import N_
from client.tracks import short_track_name
from client.lmu.process import ProcessWatch, lmu_is_running
from client.logging_config import resolve_log_level
from client.telemetry.compact_file import FORMAT as COMPACT_FORMAT
from client.telemetry.async_saver import AsyncLapSaver
from client.telemetry.lap_clock import GAP_CLIENT_CLOSED, GAP_ERROR, GAP_LMU_CLOSED, GAP_NO_DATA, MEASURED, LapGap
from client.telemetry.live_status import LiveStatus
from client.telemetry.own_best import Comparison, OwnBests, clean_sectors
from client.telemetry.parser import LapParser
from client.telemetry.reader import STILL_AFTER_S, LMUSharedMemoryReader, SharedMemoryNotFound
from client.telemetry.recorder import LOW_DISK_BYTES, LapRecorder
from client.uploader.uploader import BLOCKED_QUOTA, CLIENT_VERSION, LAP_REFUSED, Uploader

SERVER_CHECK_INTERVAL_SECONDS = 600  # re-check for migration / min-version changes every 10 min
SERVER_UNREACHABLE_RETRY_SECONDS = 60
UPLOAD_POLL_SECONDS = 15
LOCAL_CLEANUP_INTERVAL_SECONDS = 3600  # Drop old, already-uploaded local telemetry files hourly
# V1.0.4: shown once per run when the server already had a lap from another recording
TWICE_MESSAGE = N_("This lap was already on the server from another recording — is Garage16 running twice "
                   "(a second window, or a second installation on this PC)? Close the other one.")
LOGIN_REJECTED_MESSAGE = N_("Garage16 rejected your login (it may have been reset or revoked). "
                            "Click \"Reconnect account…\" and enter your current Auth token and Client secret.")

logging.basicConfig(level=resolve_log_level(), format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("garage16.main")


# V1.0.7: a lap that could not be written must not only be in the log file
SAVE_FAILED = N_("Lap {0} could not be saved on this PC. The log file says why.")
SAVE_FAILED_FULL = N_("Lap {0} could not be saved: the drive is full. Please free some space.")
DISK_LOW = N_("Only {0} MB free on the drive for your laps. Please free some space, or new laps cannot be saved.")
SAVE_NEEDS_BYTES = 20 * 1024 * 1024
DISK_CHECK_SECONDS = 60

COMPACT_SETTING = "small_lap_files"   # the server said it reads them (client/telemetry/compact_file.py)
GRID_SCAN_EVERY_FRAMES = 600  # ~10 s at 60 Hz


class _GameClosed(Exception):
    """The game's process is gone, but another program still holds its shared memory."""


def _submit_held(parser: LapParser, saver) -> None:
    """A FINISHED lap still held for its late window is saved before the parser is
    reset (game closed, telemetry error) — it is a complete lap, only its late window is
    marked incomplete."""
    try:
        held = parser.flush_pending()
        if held is not None:
            saver.submit(held)
    except Exception:  # noqa: BLE001 — never let this stop the loop's recovery
        logger.exception("Could not save the lap held for its late window")


def _submit_at_exit(parser: LapParser, saver) -> None:
    """Garage16 is being closed: the finished lap still held is saved, the running one named in the log file."""
    _submit_held(parser, saver)
    try:
        running = parser.running_gap(GAP_CLIENT_CLOSED)
        for gap in (*parser.take_gaps(), *((running,) if running is not None else ())):
            logger.info("%s", gap)
    except Exception:  # noqa: BLE001
        logger.exception("Could not name the running lap")


def telemetry_loop(app: GarageApp, recorder: LapRecorder, debug=None, own_bests: Optional[OwnBests] = None,
                   overlays=None, reader: Optional[LMUSharedMemoryReader] = None, strategy=None) -> None:
    reader = reader or LMUSharedMemoryReader()                  # given by main(): the diagnostics file reads its counters
    parser = LapParser()
    live = LiveStatus()
    process = ProcessWatch(lambda: lmu_is_running())
    own_bests = own_bests or OwnBests(recorder.data_dir)       # shared with the uploader loop (it tells which laps the server refuses)

    def tell(update) -> None:
        if update is not None:
            app.push(update)

    def note_torn_reads() -> None:
        """The counters end with this run; the log file (it is in the diagnostics file, too) keeps what was counted."""
        nonlocal noted
        if reader.reads > noted:
            noted = reader.reads
            stats = reader.read_stats()
            logger.info("Shared memory so far: %d reads, %d torn (%s %%)", stats["reads"], stats["torn"], stats["torn_percent"])

    def tell_gaps() -> None:
        """V1.1: a driven lap that is not saved gets a line with its number and the reason."""
        for gap in parser.take_gaps():
            logger.info("%s", gap)
            app.push(StatusUpdate(log_only=True, log_line=gap.text, log_args=gap.args, log_kind="warn"))

    noted = 0
    save_problem: dict = {}      # used by the saver thread only

    def lap_saved(lap, meta_path) -> None:
        # Runs on the saver thread (see telemetry/async_saver.py) — the frame
        # loop below must never block on disk I/O.
        if meta_path is None:
            if not save_problem.get("told"):         # not a failed write (lap_failed told that): there was nothing to write
                gap = LapGap(lap.lap_number, GAP_NO_DATA)
                app.push(StatusUpdate(log_only=True, log_line=gap.text, log_args=gap.args, log_kind="warn"))
            return
        if save_problem.pop("told", False):
            app.push(StatusUpdate(log_only=True, notices=(), notice_group="save"))         # saving works again
        try:
            against = own_bests.compare(lap, meta_path)
        except Exception:  # noqa: BLE001 — the gap is a convenience, the lap is saved
            logger.exception("Could not compare the lap with earlier ones")
            against = Comparison()
        measured = getattr(lap, "lap_time_source", None) == MEASURED
        app.push(
            StatusUpdate(
                # log_only: the car is already on its next lap, so nothing of "now" may change here
                log_only=True,
                last_lap_time=lap.lap_time,
                last_lap_valid=lap.is_valid,
                log_kind="lap",
                lap=LapResult(
                    lap_time=lap.lap_time, is_valid=lap.is_valid, key=meta_path.name, lap_number=lap.lap_number,
                    sectors=clean_sectors(lap.sector_times), reasons=tuple((lap.lap_report or {}).get("reasons") or ()),
                    best_time=against.best_time, delta=against.delta, sector_deltas=against.sector_deltas,
                    track=getattr(lap, "track_name", ""), car=getattr(lap, "vehicle_model", "") or getattr(lap, "car_name", ""),
                    measured=measured,
                ),
                upload_key=meta_path.name,
                upload_state=UPLOAD_WAITING,
                log_line=N_("Lap {0} saved: {1} s (valid)") if lap.is_valid else
                N_("Lap {0} saved: {1} s (measured, not from LMU, invalid)") if measured else N_("Lap {0} saved: {1} s (invalid)"),
                log_args=(lap.lap_number, f"{lap.lap_time:.3f}"),
            )
        )

    def lap_failed(lap, exc) -> None:
        save_problem["told"] = True
        free = recorder.free_bytes()
        full = getattr(exc, "errno", None) == errno.ENOSPC or getattr(exc, "winerror", None) in (39, 112) or (
            free is not None and free < SAVE_NEEDS_BYTES)
        text = SAVE_FAILED_FULL if full else SAVE_FAILED
        number = lap.lap_number if lap.lap_number is not None else "?"
        app.push(StatusUpdate(log_only=True, log_line=text, log_args=(number,), log_kind="error",
                              notices=(Notice("save_failed", text, (number,), action="log", closable=True),), notice_group="save"))

    saver = AsyncLapSaver(recorder, on_saved=lap_saved, on_failed=lap_failed)
    atexit.register(saver.flush, 15.0)
    # Runs BEFORE the flush above (atexit is last-in, first-out): a finished lap
    # still held for its late window is queued, then the queue is written
    atexit.register(_submit_at_exit, parser, saver)

    while True:
        try:
            reader.open()
            process.look()
            connected_told = False
            if debug is not None:
                debug._game_version = reader.game_version
            frames_until_grid = 0
            for frame in reader.stream(poll_hz=60.0, idle_seconds=1.0, still_after=STILL_AFTER_S):
                # V1.0.7: "connected" is said when the game proves it — data that changes, or its process. An open
                # shared memory alone proves nothing: another tool may have kept it from a game closed long ago.
                running = process.look() if frame is None else True
                if frame is None and reader.still and running is False:
                    raise _GameClosed()
                if not connected_told and (running or reader.alive):
                    connected_told = True
                    app.push(StatusUpdate(log_only=True, log_line=N_("Connected to LMU shared memory."), log_kind="good"))
                if frame is None:
                    # No player car (menu, garage) — a lap held for its late
                    # window after the finish line is sent once its time limit is over
                    held = parser.idle()
                    if held is not None:
                        saver.submit(held)
                    tell_gaps()
                    if reader.alive or (running and not reader.has_car):
                        tell(live.in_menu())
                    elif reader.still:
                        tell(live.still())
                    continue
                # The cars of the session (veh_filename -> model), every ~10 s —
                # a few short strings per car, never on every frame
                frames_until_grid -= 1
                if frames_until_grid <= 0:
                    frames_until_grid = GRID_SCAN_EVERY_FRAMES
                    parser.observe_vehicles(reader.read_vehicle_catalog())
                    parser.game_version = reader.game_version() or parser.game_version      # 0 = not written yet
                if debug is not None and debug.armed:
                    debug.feed(frame)         # a copy of ~40 numbers into a queue; the file is written by its own thread
                tell(live.driving(frame))     # only when track, car, session or lap changed
                completed_lap = parser.feed(frame)
                if completed_lap is not None:
                    saver.submit(completed_lap)
                tell_gaps()
                if overlays is not None:
                    overlays.frame(frame)     # last, and it never raises: some numbers into memory (client/overlays/)
                if strategy is not None:
                    strategy.frame(frame)     # the same: it only counts (client/strategy/service.py)
        except (SharedMemoryNotFound, _GameClosed):
            reader.close()
            _submit_held(parser, saver)
            parser.reset(GAP_LMU_CLOSED)  # P0-7(b): discard stale lap buffer from previous session
            parser.game_version = None    # the game may come back updated
            tell_gaps()
            note_torn_reads()
            if lmu_is_running() is True:         # only said when the game really is running (None = not known)
                tell(live.no_data(N_("LMU is running, but its shared memory is not there yet.")))
            else:
                tell(live.waiting(N_("Waiting for LMU to start...")))
            time.sleep(5)
        except Exception:
            reader.close()
            _submit_held(parser, saver)
            parser.reset(GAP_ERROR)  # P0-7(b): discard stale lap buffer
            logger.exception("Telemetry loop crashed, restarting in 5s")
            tell_gaps()
            tell(live.error(N_("Telemetry error — retrying...")))
            time.sleep(5)


def rejected_line(unusable: bool, status: Optional[int], facts: Optional[tuple]) -> tuple:
    """V1.0.8: (text, args) for the activity list when a lap is not uploaded for good: which lap, and why in plain
    words. `status`: the server's HTTP status; `facts`: (lap number, track, time), None when the file does not say."""
    if facts is None:
        return (N_("A lap cannot be uploaded: its telemetry file is missing. It is not tried again."), ()) if unusable else \
            (N_("A lap was not accepted by the server. Details are in the log file."), ())
    number, track, lap_time = facts
    args = (number, short_track_name(track) or track, format_time(lap_time))
    if unusable:
        return N_("Lap {0} ({1}, {2}) not uploaded: telemetry file missing."), args
    if status == 413:
        return N_("Lap {0} ({1}, {2}) not accepted: file too large."), args
    return N_("Lap {0} ({1}, {2}) not accepted: data unusable, see log file."), args


def uploader_loop(app: GarageApp, recorder: LapRecorder, config: ClientConfig, reconfig_queue: "queue.Queue[ClientConfig]",
                  own_bests: Optional[OwnBests] = None, wake: Optional[threading.Event] = None,
                  send_refused: Optional[threading.Event] = None) -> None:
    """Runs in a background thread. `wake` (V1.1) is set by the window's button "Try now". `config` was already resolved on the
    MAIN thread (client/main.py's main()) — first-run setup is a GUI
    dialog now, and Tkinter dialogs must run on the main thread,
    so config loading can no longer happen in here.

    Every SERVER_CHECK_INTERVAL_SECONDS (and immediately at startup) one
    health request answers three questions at once — see
    client/server_check.py: is the server reachable, is this client too
    old for it (UPDATE_REQUIRED), and has it moved (automatic, secure
    migration — client/migration.py). A successful migration updates the
    saved config AND this running loop's uploader in place, so nothing
    needs a restart; the new URL also survives one, since it was saved.
    """
    uploader = Uploader(
        recorder=recorder,
        backend_url=config.api_url,
        auth_token=config.auth_token,
        client_secret=config.client_secret,
    )
    next_check = 0.0
    next_cleanup = 0.0
    announced_lap_id = None
    twice_announced = False
    last_upload_notices: list = []
    announced: set = set()       # the ids of the hints the list has already told

    def log(line: str, *args, kind: str = "info") -> None:
        """`line`: an English source text (N_) with {0} … for `args`; the window words it in its language."""
        logger.info(line.format(*args) if args else line)
        app.push(StatusUpdate(log_only=True, log_line=line, log_args=args, log_kind=kind))

    def rest() -> None:
        """Until the next round — or until the driver presses "Try now": then the server is asked at once, without any pause."""
        nonlocal next_check, checked
        if wake is None:
            time.sleep(UPLOAD_POLL_SECONDS)
        elif wake.wait(UPLOAD_POLL_SECONDS):
            wake.clear()
            uploader.try_now()
            next_check = 0.0
            checked = SERVER_CONNECTING
            report(state=checked)

    checked = SERVER_CONNECTING  # what the last health request said
    server = ServerStatus()      # the window's "Server" LED; pushed only when something changed

    def report(**changes) -> None:
        nonlocal server
        updated = replace(server, **changes)
        if updated != server:
            server = updated
            app.push(StatusUpdate(log_only=True, server=server))

    def lap_step(file_name: str, step: str) -> None:
        # While the server does not answer, an attempt is no "uploading": the LED stays red
        if step == UPLOAD_RUNNING and server.state == SERVER_OFFLINE:
            step = UPLOAD_WAITING
        if step == UPLOAD_DONE:
            answer = uploader.server_laps.pop(file_name, None)
            if answer is not None and answer.counts is False and own_bests is not None:
                own_bests.forget(file_name)      # the server does not count it: it is no "best lap on this PC" either
            app.push(StatusUpdate(
                log_only=True, upload_key=file_name, upload_state=step,
                server_lap_id=answer.lap_id if answer else None, garage16_best=answer.garage16_best if answer else None,
                server_valid=answer.is_valid if answer else None, personal_best=answer.personal_best if answer else None,
                in_review=answer.in_review if answer else None,
                not_scored=answer.not_scored if answer else None))
        else:
            app.push(StatusUpdate(log_only=True, upload_key=file_name, upload_state=step))
        if step == UPLOAD_REJECTED:
            text, args = rejected_line(file_name in uploader.unusable, *uploader.refused.pop(file_name, (None, None)))
            log(text, *args, kind="error")
        if step == UPLOAD_RUNNING:
            report(state=SERVER_UPLOADING, waiting=uploader.waiting, held_back=uploader.held_back)
        elif step == UPLOAD_DONE:
            report(waiting=uploader.waiting)

    uploader.on_lap = lap_step
    try:
        # Until V1.2.0 a locked account or a protection page in front of the server (403, 404 …) discarded the whole queue
        back = recorder.release_rejected(only=lambda status: status not in LAP_REFUSED)
        if back:
            log(N_("{0} lap(s) that the server had refused for a passing reason are sent again."), back)
    except Exception:  # noqa: BLE001
        logger.exception("Refused laps could not be looked through")
    next_disk_check = 0.0
    disk_low = False

    def look_for_reviews() -> None:
        """V1.0.7: an admin's later decision about a lap also reaches this window (client/review_news.py)."""
        since = read_setting(review_news.SETTING_KEY)
        news = review_news.fetch(uploader.backend_url, uploader.auth_token, since if isinstance(since, str) else None)
        if news is None:
            return
        report(in_review=news.waiting)
        for decision in news.decisions:
            file_name = recorder.note_decision(decision.track_name, decision.lap_id, decision.approved)
            if file_name is not None and own_bests is not None:
                own_bests.forget(file_name)      # approved: it may be the "best lap on this PC" now; refused: no longer
        for text, args, kind, lap_id in review_news.lines(news.decisions):
            logger.info(text.format(*args))
            key = None if lap_id is None else f"review-{lap_id}"       # a click on the line opens the lap
            app.push(StatusUpdate(log_only=True, log_line=text, log_args=args, log_kind=kind, log_key=key,
                                  upload_key=key, server_lap_id=lap_id))
        if news.decisions:
            app.push(StatusUpdate(log_only=True, reviewed=tuple((d.lap_id, d.approved) for d in news.decisions),
                                  best=review_news.best_hint(news.decisions)))
        write_setting(review_news.SETTING_KEY, news.until)

    def look_for_records() -> None:
        """V1.0.9: new Garage16 Bests of other drivers, only when the driver wants to be told (client/record_news.py)."""
        since = read_setting(record_news.SETTING_KEY)
        if record_level() != RECORDS_ALL:
            if since is not None:
                write_setting(record_news.SETTING_KEY, None)         # switched on again later, it starts then: no old records
            return
        news = record_news.fetch(uploader.backend_url, uploader.auth_token, since if isinstance(since, str) else None)
        if news is None:
            return
        if news.total:
            logger.info("New Garage16 Bests by other drivers: %d", news.total)      # no names: the log is part of the diagnostics file
        for text, args, lap_id in record_news.lines(news):
            key = None if lap_id is None else f"record-{lap_id}"     # a click on the line opens the lap
            app.push(StatusUpdate(log_only=True, log_line=text, log_args=args, log_key=key, upload_key=key, server_lap_id=lap_id))
        if news.records:
            app.push(StatusUpdate(log_only=True, records=news.records, records_total=news.total))
        write_setting(record_news.SETTING_KEY, news.until)

    def check_disk() -> None:
        nonlocal disk_low
        free = recorder.free_bytes()
        low = free is not None and free < LOW_DISK_BYTES
        if low or disk_low:                      # while it is low the number follows; the end of it clears the hint
            notice = Notice("disk_low", DISK_LOW, (round(free / 1024 / 1024),)) if low else None
            app.push(StatusUpdate(log_only=True, notices=(notice,) if notice else (), notice_group="disk"))
        if low and not disk_low:
            log(DISK_LOW, round(free / 1024 / 1024), kind="warn")
        disk_low = low

    while True:
        try:
            # Credentials changed via the GUI's "Reconnect account" button.
            try:
                while True:
                    config = reconfig_queue.get_nowait()
                    uploader.backend_url = config.api_url.rstrip("/")
                    uploader.auth_token = config.auth_token
                    uploader.client_secret = config.client_secret.encode()
                    uploader.auth_rejected = False
                    uploader.set_server_version(None)        # maybe another server: asked right below
                    uploader.try_now()
                    next_check = 0.0
                    checked = SERVER_CONNECTING
                    report(state=checked, latency_ms=None)
                    log(N_("Account reconnected."), kind="good")
            except queue.Empty:
                pass

            if send_refused is not None and send_refused.is_set():       # the button in the settings
                send_refused.clear()
                back = recorder.release_rejected()
                uploader.try_now()
                log(N_("{0} refused lap(s) are sent again."), back) if back else log(N_("There are no refused laps to send again."))

            now = time.monotonic()
            if now >= next_disk_check:
                next_disk_check = now + DISK_CHECK_SECONDS
                check_disk()
            if now >= next_check:
                result = run_server_check(config, CLIENT_VERSION)
                for line in result.log_lines:
                    logger.info(line)                       # the log file has the full texts …
                ids = {n.id for n in result.notices}
                for notice_id, text, kind in ((("offline"), N_("The server is not reachable. Your laps are kept and uploaded later."), "warn"),
                                              ("update_required", N_("This Garage16 is too old for the server. Please update."), "error"),
                                              ("update_available", N_("A newer Garage16 is available."), "info"),
                                              ("moved", N_("The server may have moved. See the hint at the top."), "warn")):
                    if notice_id in ids and notice_id not in announced:        # … the list tells each news once
                        log(text, kind=kind)
                if result.migrated:
                    log(N_("Your Garage16 server has moved — switched automatically."), kind="good")
                announced = ids
                app.push(StatusUpdate(log_only=True, notices=tuple(result.notices), notice_group="check"))
                if result.reachable:
                    if checked == SERVER_OFFLINE:            # it is back: the waiting laps need not wait for the end of a pause
                        uploader.try_now()
                    uploader.unreachable = False
                    uploader.set_server_version(getattr(result, "server_version", None))
                    compact = getattr(result, "telemetry_format", 1) >= COMPACT_FORMAT
                    if not result.migrated and getattr(recorder, "compact", False) != compact:
                        recorder.compact = compact
                        write_setting(COMPACT_SETTING, recorder.compact)      # known before the first lap of the next start
                checked = SERVER_OFFLINE if not result.reachable else SERVER_UPDATE if result.update_required else SERVER_ONLINE
                report(state=checked, latency_ms=result.latency_ms, checked_at=time.strftime("%H:%M"))
                if checked == SERVER_ONLINE and not result.migrated:
                    look_for_reviews()
                    look_for_records()
                if result.migrated:
                    config = result.config
                    uploader.backend_url = config.api_url.rstrip("/")
                    uploader.set_server_version(None)
                    next_check = now  # verify the NEW server right away
                elif not result.reachable:
                    next_check = now + SERVER_UNREACHABLE_RETRY_SECONDS
                else:
                    next_check = now + SERVER_CHECK_INTERVAL_SECONDS

            count = uploader.run_once()
            if uploader.unreachable and server.state != SERVER_OFFLINE:
                next_check = 0.0         # ask the server itself in the next round, do not guess
            after = server_state_after_upload(
                checked, uploaded=count, unreachable=uploader.unreachable, auth_rejected=uploader.auth_rejected,
                update_required=uploader.update_required is not None)
            report(state=after, waiting=uploader.waiting, held_back=uploader.held_back, busy=uploader.server_busy, blocked=uploader.blocked or "")
            if uploader.same_lap_twice and not twice_announced:
                twice_announced = True
            upload_notices = []
            if twice_announced:
                upload_notices.append(Notice("twice", TWICE_MESSAGE))
            if uploader.update_required is not None:
                upload_notices.append(update_required_notice(uploader.update_required.min_version, uploader.update_required.download_url))
            elif uploader.auth_rejected:
                upload_notices.append(Notice("login", LOGIN_REJECTED_MESSAGE, action="reconnect"))
            elif uploader.blocked is not None:
                from client.gui.setup_dialog import website_link

                url = website_link(uploader.backend_url, "account") if uploader.blocked == BLOCKED_QUOTA else None
                upload_notices.append(Notice("blocked", BLOCKED_REASONS[uploader.blocked][1], action="storage" if url else "", url=url or ""))
            if upload_notices != last_upload_notices:
                last_upload_notices = upload_notices
                app.push(StatusUpdate(log_only=True, notices=tuple(upload_notices), notice_group="upload"))
                for notice in upload_notices:
                    if notice.id in ("login", "twice", "blocked"):
                        log(notice.text, kind="warn")
            if count:
                logger.info("Uploaded %d lap(s).", count)
            if uploader.last_uploaded_lap_id is not None and uploader.last_uploaded_lap_id != announced_lap_id:
                announced_lap_id = uploader.last_uploaded_lap_id
                app.push(StatusUpdate(log_only=True, last_lap_id=announced_lap_id))

            # Local retention. Only laps the server already accepted, only after
            # the configured number of days (default 14, 0 = keep everything) — see
            # LapRecorder.cleanup_uploaded. A failure here must never stop uploads.
            if now >= next_cleanup:
                next_cleanup = now + LOCAL_CLEANUP_INTERVAL_SECONDS
                try:
                    removed = recorder.cleanup_uploaded(local_retention_days())
                    if removed:
                        log(N_("Removed {0} old local telemetry file(s) that were uploaded more than {1} days ago."),
                            len(removed), f"{local_retention_days():g}")
                except Exception:
                    logger.exception("Local cleanup failed")
        except Exception:
            logger.exception("Uploader loop crashed, retrying in %ds", UPLOAD_POLL_SECONDS)
        rest()


def follow_migration() -> int:
    """`python -m client.main --follow-migration` — the manual,
    terminal-only fallback for developers/admins. Friends never need it:
    the running app follows a migration automatically (see
    client/migration.py, client/server_check.py). Kept because it's the
    one way to move a client whose OLD server is plain HTTP (auto-follow
    refuses that — see migration.py's security model): a person typing
    this command deliberately IS the consent the automatic path derives
    from HTTPS, hence allow_insecure=True. Everything else (well-formed
    URL, new server actually answering) is still enforced.
    """
    config = load_config()
    body = check_for_migration(config.api_url, timeout=10)
    if body is None:
        print(f"Could not reach {config.api_url} (or it returned an error) — cannot check for a migration.")
        return 1
    result = apply_migration_if_safe(config, body, allow_insecure=True)
    if result.message:
        print(result.message)
    else:
        print(f"No migration in progress — {config.api_url} is still the active server.")
    return 0


def _attach_parent_console() -> bool:
    """Windows-only, frozen builds only. The packaged app is built
    `console=False` (windowed: no terminal window may ever pop up for a
    friend), and a windowed executable has NO stdout — so `Garage16.exe
    --version` typed into cmd/PowerShell would print nothing at all.
    Attaching to the console of the process that launched us (if there
    is one) makes the developer/admin flags usable from a terminal
    without giving the app its own console window when double-clicked.
    Returns True if it attached. A no-op everywhere else (source runs,
    Linux/macOS, double-click launches).

    Untestable outside Windows — see docs/CLIENT_BUILD.md's checklist.
    """
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    try:
        import ctypes

        ATTACH_PARENT_PROCESS = -1
        if not ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            return False  # launched by double-click / Start menu: no console to attach to
        sys.stdout = open("CONOUT$", "w", encoding="utf-8")
        sys.stderr = open("CONOUT$", "w", encoding="utf-8")
        return True
    except (OSError, AttributeError):
        return False


def _attach_file_logging() -> None:
    from logging.handlers import RotatingFileHandler

    try:
        path = log_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
        logging.getLogger().addHandler(handler)
    except OSError:
        pass  # logging must never stop the app from starting


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--reconfigure",
        action="store_true",
        help="Re-run the credential setup dialog, overwriting the saved config "
        "(use after rotating a token/secret on the server). Friends can do the "
        "same with the 'Reconnect account' button in the app window.",
    )
    parser.add_argument(
        "--follow-migration",
        action="store_true",
        help="Developer/admin fallback: check the configured server for a "
        "migration signal and switch if present, then exit. The running app "
        "does this automatically for HTTPS servers.",
    )
    parser.add_argument("--version", action="store_true", help="Print the client version and exit.")
    parser.add_argument(
        "--minimized", action="store_true",
        help="Start with the window minimized to the taskbar, or to the notification area if that is switched on in the settings.",
    )
    # Started by the window's "Open analysis" button (Client + analysis app)
    parser.add_argument("--analysis-window", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--lap", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--overlays", metavar="AREA", default=None, help=argparse.SUPPRESS)    # started by client/overlays/manager.py
    parser.add_argument("--view", choices=("laptime", "stints"), default="laptime", help=argparse.SUPPRESS)
    parser.add_argument(
        "--analysis-selftest", action="store_true",
        help="Check that this installation can show the analysis app window (build smoke test, support).",
    )
    args = parser.parse_args()

    if args.analysis_selftest:
        _attach_parent_console()
        raise SystemExit(analysis_selftest())

    if args.analysis_window:
        from client.i18n import load_language   # the analysis window words its own errors and title

        load_language()
        raise SystemExit(run_analysis_window(args.lap, args.view))

    if args.overlays:
        raise SystemExit(run_overlays(args.overlays))

    if args.version or args.follow_migration:
        _attach_parent_console()

    if args.version:
        # Doubles as the "what is this install pointed at" support command
        # a friend can run (or the admin can ask them to) — everything
        # here is non-secret; never prints the token or client secret.
        saved = _from_file()
        print(f"Garage16 client {CLIENT_VERSION} ({edition_label()})")
        print(f"Server:    {saved.api_url if saved else default_api_url() + ' (default, not yet set up)'}")
        print(f"Data:      {resolve_data_dir()}")
        print(f"Log file:  {log_file_path()}")
        return

    if args.follow_migration:
        raise SystemExit(follow_migration())

    _attach_file_logging()

    # The window's language, and (before any window exists) sharp drawing plus the client's fonts.
    # Not for --analysis-window above: that process draws with WebView2, not with Tk.
    from client.gui.theme import prepare_process
    from client.i18n import load_language

    load_language()
    prepare_process()

    # V1.0.4: one recording Garage16 per Windows user. A second start (autostart plus a manual
    # start, a second shortcut) used to record and upload every lap twice.
    from client.single_instance import acquire, ask_to_show, listen, show_already_running

    if not acquire():
        logger.warning("Garage16 is already running — this second start exits.")
        if not ask_to_show():
            show_already_running()
        return

    # Setup happens HERE, on the main thread, as a window —
    # never as console prompts, and never on a background thread (Tk
    # dialogs must run on the main thread). Headless/dev callers of
    # load_config() without a setup_ui still get the console wizard.
    from client.gui.setup_dialog import run_setup_dialog

    config = load_config(force_setup=args.reconfigure, setup_ui=run_setup_dialog)

    reconfig_queue: "queue.Queue[ClientConfig]" = queue.Queue()
    holder = {}

    def on_reconnect() -> None:
        current = _from_file() or config
        new_config = run_setup_dialog(current.api_url, parent=holder["app"].root)
        if new_config is not None:
            try:
                save_config(new_config)
            except OSError:
                # The new login still works until Garage16 is closed — but it must be said that it was not kept
                logger.exception("The new login could not be saved")
                holder["app"].push(StatusUpdate(log_only=True, log_line=N_("The new login could not be saved. It works until you close "
                                                                         "Garage16 — connect again then."), log_kind="error"))
            reconfig_queue.put(new_config)

    def log_to_window(line: str) -> None:
        logger.info(line)
        holder["app"].push(StatusUpdate(log_only=True, log_line=line))

    launcher = AnalysisLauncher(api_url=lambda: (_from_file() or config).api_url, log=log_to_window)
    analysis_choice = None
    if edition() == ANALYSIS:
        analysis_choice = (
            preferred_view() == VIEW_BROWSER,
            lambda prefers_browser: set_preferred_view(VIEW_BROWSER if prefers_browser else VIEW_APP),
        )

    from client.gui.setup_dialog import website_link
    from client.diagnostics import make_export
    from client.telemetry.debug_recording import FOLDER as DEBUG_FOLDER, DebugRecording

    recorder = LapRecorder(data_dir=str(resolve_data_dir()))
    recorder.compact = read_setting(COMPACT_SETTING) is True
    debug = DebugRecording(recorder.data_dir / DEBUG_FOLDER, client_version=CLIENT_VERSION)
    reader = LMUSharedMemoryReader()
    wake_uploader, send_refused = threading.Event(), threading.Event()
    from client.overlays.manager import OverlayManager
    from client.strategy.service import StrategyService

    strategy = StrategyService(read_config=lambda: _from_file() or config)
    overlays = OverlayManager(on_problem=lambda text: holder["app"].push(StatusUpdate(log_only=True, log_line=text, log_kind="warn")))
    app = holder["app"] = GarageApp(on_reconnect=on_reconnect, on_open_analysis=launcher.open, on_try_now=wake_uploader.set,
                                    analysis_choice=analysis_choice, start_minimized=args.minimized,
                                    setup_url=lambda: website_link((_from_file() or config).api_url, "setup"), debug_recording=debug,
                                    make_diagnostics=lambda: make_export(recorder.data_dir, CLIENT_VERSION, _from_file() or config, recorder.free_bytes(),
                                                                         {"shared_memory": reader.read_stats()}),
                                    overlays=overlays, strategy=strategy, on_send_refused=lambda: (send_refused.set(), wake_uploader.set()))

    listen(app.request_show)
    app.start_tray()

    own_bests = OwnBests(recorder.data_dir)
    run_in_background(telemetry_loop, app, recorder, debug, own_bests, overlays, reader, strategy)
    run_in_background(uploader_loop, app, recorder, config, reconfig_queue, own_bests, wake_uploader, send_refused)

    try:
        overlays.start()
        strategy.start()
        app.run()
    finally:
        overlays.close()
        strategy.close()
        app.stop_tray()                  # after an error in the window, too: no icon without a program behind it
        launcher.close()
        debug.close()


def analysis_selftest() -> int:
    """`Garage16.exe --analysis-selftest`: can this installation show the analysis window?
    Imports the window's engine the way the window does (on Windows: pythonnet + the
    WebView2 .NET assemblies) without opening anything. Exit 0 = ready (or: this is the
    plain client, which opens the browser by design), 1 = the engine is broken/missing.
    The build runs it on the packaged exe, so a broken bundle never ships."""
    from client.edition import ANALYSIS as _ANALYSIS, analysis_window_problem, edition as _edition, webview2_runtime_version

    print(f"Garage16 client {CLIENT_VERSION} ({edition_label()})")
    if _edition() != _ANALYSIS:
        print("Analysis: opens in the browser (this edition has no app window).")
        return 0
    try:
        import webview  # noqa: F401
        if os.name == "nt":
            import webview.platforms.winforms  # noqa: F401  (loads pythonnet + WebView2 assemblies)
    except Exception as exc:  # noqa: BLE001
        print(f"Analysis window: BROKEN — {type(exc).__name__}: {exc}")
        return 1
    try:
        from importlib.metadata import version as _dist_version

        engine = f"pywebview {_dist_version('pywebview')}"
    except Exception:  # noqa: BLE001 — a frozen build may not carry the package metadata
        engine = "pywebview"
    print(f"Analysis window engine: {engine}")
    if os.name == "nt":
        runtime = webview2_runtime_version()
        print(f"WebView2 runtime: {runtime or 'not installed (the analysis opens in the browser until it is)'}")
    problem = analysis_window_problem()
    print("Analysis window: ready" if problem is None else f"Analysis window: not available here — {problem}")
    return 0


def run_overlays(area: str) -> int:
    """`Garage16.exe --overlays <area>` — the windows over the game, in their own process (client/overlays/process.py).
    Logs to its own file next to the client's."""
    from logging.handlers import RotatingFileHandler

    try:
        path = log_file_path().with_name("garage16-overlays.log")
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=500_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
        logging.getLogger().addHandler(handler)
    except OSError:
        pass
    from client.overlays import process

    try:
        return process.run(area)
    except Exception:  # noqa: BLE001 — the client sees the exit code and starts it again
        logger.exception("The overlay process stopped")
        return 1


def run_analysis_window(lap_id=None, view="laptime") -> int:
    """`Garage16.exe --analysis-window [--lap N]` — the analysis app window, in its own
    process (see client/analysis_window.py). Logs to its own file next to the client's
    (two processes must not rotate one log file)."""
    from logging.handlers import RotatingFileHandler

    try:
        path = log_file_path().with_name("garage16-analysis-window.log")
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=500_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
        logging.getLogger().addHandler(handler)
    except OSError:
        pass
    config = _from_file()
    if config is None:
        # not set up yet: nothing to sign in with — the website's own login still works
        import webbrowser

        from client.edition import analysis_url

        webbrowser.open(analysis_url(default_api_url(), lap_id, view))
        return 0
    from client import analysis_window

    return analysis_window.run(config, lap_id, view)


if __name__ == "__main__":
    main()
