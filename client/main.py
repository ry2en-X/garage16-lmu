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
import logging
import os
import queue
import sys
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
    resolve_data_dir,
    save_config,
)
from client.analysis_launcher import AnalysisLauncher
from client.edition import ANALYSIS, VIEW_APP, VIEW_BROWSER, edition, edition_label, preferred_view, set_preferred_view
from client.migration import apply_migration_if_safe, check_for_migration
from client.server_check import run_server_check
from client.update_notice import update_required_notice
from client.gui.app import GarageApp, StatusUpdate, run_in_background
from client.gui.status import (
    SERVER_CONNECTING, SERVER_OFFLINE, SERVER_ONLINE, SERVER_UPDATE, SERVER_UPLOADING, UPLOAD_DONE, UPLOAD_REJECTED,
    UPLOAD_RUNNING, UPLOAD_WAITING, LapResult, Notice, ServerStatus, server_state_after_upload,
)
from client.i18n import N_
from client.lmu.process import lmu_is_running
from client.logging_config import resolve_log_level
from client.telemetry.async_saver import AsyncLapSaver
from client.telemetry.live_status import LiveStatus
from client.telemetry.own_best import Comparison, OwnBests, clean_sectors
from client.telemetry.parser import LapParser
from client.telemetry.reader import LMUSharedMemoryReader, SharedMemoryNotFound
from client.telemetry.recorder import LapRecorder
from client.uploader.uploader import CLIENT_VERSION, Uploader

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


GRID_SCAN_EVERY_FRAMES = 600  # ~10 s at 60 Hz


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


def telemetry_loop(app: GarageApp, recorder: LapRecorder, debug=None, own_bests: Optional[OwnBests] = None) -> None:
    reader = LMUSharedMemoryReader()
    parser = LapParser()
    live = LiveStatus()
    own_bests = own_bests or OwnBests(recorder.data_dir)       # shared with the uploader loop (it tells which laps the server refuses)

    def tell(update) -> None:
        if update is not None:
            app.push(update)

    def lap_saved(lap, meta_path) -> None:
        # Runs on the saver thread (see telemetry/async_saver.py) — the frame
        # loop below must never block on disk I/O.
        if meta_path is None:
            return
        try:
            against = own_bests.compare(lap, meta_path)
        except Exception:  # noqa: BLE001 — the gap is a convenience, the lap is saved
            logger.exception("Could not compare the lap with earlier ones")
            against = Comparison()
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
                ),
                upload_key=meta_path.name,
                upload_state=UPLOAD_WAITING,
                log_line=N_("Lap {0} saved: {1} s (valid)") if lap.is_valid else N_("Lap {0} saved: {1} s (invalid)"),
                log_args=(lap.lap_number, f"{lap.lap_time:.3f}"),
            )
        )

    saver = AsyncLapSaver(recorder, on_saved=lap_saved)
    atexit.register(saver.flush, 15.0)
    # Runs BEFORE the flush above (atexit is last-in, first-out): a finished lap
    # still held for its late window is queued, then the queue is written
    atexit.register(_submit_held, parser, saver)

    while True:
        try:
            reader.open()
            app.push(StatusUpdate(log_only=True, log_line=N_("Connected to LMU shared memory."), log_kind="good"))
            if debug is not None:
                debug._game_version = reader.game_version
            frames_until_grid = 0
            for frame in reader.stream(poll_hz=60.0, idle_seconds=1.0):
                if frame is None:
                    # No player car (menu, garage) — a lap held for its late
                    # window after the finish line is sent once its time limit is over
                    held = parser.idle()
                    if held is not None:
                        saver.submit(held)
                    tell(live.in_menu())
                    continue
                # The cars of the session (veh_filename -> model), every ~10 s —
                # a few short strings per car, never on every frame
                frames_until_grid -= 1
                if frames_until_grid <= 0:
                    frames_until_grid = GRID_SCAN_EVERY_FRAMES
                    parser.observe_vehicles(reader.read_vehicle_catalog())
                if debug is not None and debug.armed:
                    debug.feed(frame)         # a copy of ~40 numbers into a queue; the file is written by its own thread
                tell(live.driving(frame))     # only when track, car, session or lap changed
                completed_lap = parser.feed(frame)
                if completed_lap is not None:
                    saver.submit(completed_lap)
        except SharedMemoryNotFound:
            reader.close()
            _submit_held(parser, saver)
            parser.reset()  # P0-7(b): discard stale lap buffer from previous session
            if lmu_is_running() is True:         # only said when the game really is running (None = not known)
                tell(live.no_data(N_("LMU is running, but its shared memory is not there yet.")))
            else:
                tell(live.waiting(N_("Waiting for LMU to start...")))
            time.sleep(5)
        except Exception:
            reader.close()
            _submit_held(parser, saver)
            parser.reset()  # P0-7(b): discard stale lap buffer
            logger.exception("Telemetry loop crashed, restarting in 5s")
            tell(live.error(N_("Telemetry error — retrying...")))
            time.sleep(5)


def uploader_loop(app: GarageApp, recorder: LapRecorder, config: ClientConfig, reconfig_queue: "queue.Queue[ClientConfig]",
                  own_bests: Optional[OwnBests] = None) -> None:
    """Runs in a background thread. `config` was already resolved on the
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
            if answer is not None and answer.is_valid is False and own_bests is not None:
                own_bests.forget(file_name)      # the server does not count it: it is no "best lap on this PC" either
            app.push(StatusUpdate(
                log_only=True, upload_key=file_name, upload_state=step,
                server_lap_id=answer.lap_id if answer else None, garage16_best=answer.garage16_best if answer else None,
                server_valid=answer.is_valid if answer else None, personal_best=answer.personal_best if answer else None))
        else:
            app.push(StatusUpdate(log_only=True, upload_key=file_name, upload_state=step))
        if step == UPLOAD_REJECTED:
            if file_name in uploader.unusable:
                log(N_("A lap cannot be uploaded: its telemetry file is missing. It is not tried again."), kind="error")
            else:
                log(N_("A lap was not accepted by the server. Details are in the log file."), kind="error")
        if step == UPLOAD_RUNNING:
            report(state=SERVER_UPLOADING, waiting=uploader.waiting)
        elif step == UPLOAD_DONE:
            report(waiting=uploader.waiting)

    uploader.on_lap = lap_step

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
                    next_check = 0.0
                    checked = SERVER_CONNECTING
                    report(state=checked, latency_ms=None)
                    log(N_("Account reconnected."), kind="good")
            except queue.Empty:
                pass

            now = time.monotonic()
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
                checked = SERVER_OFFLINE if not result.reachable else SERVER_UPDATE if result.update_required else SERVER_ONLINE
                report(state=checked, latency_ms=result.latency_ms, checked_at=time.strftime("%H:%M"))
                if result.migrated:
                    config = result.config
                    uploader.backend_url = config.api_url.rstrip("/")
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
            report(state=after, waiting=uploader.waiting)
            if uploader.same_lap_twice and not twice_announced:
                twice_announced = True
            upload_notices = []
            if twice_announced:
                upload_notices.append(Notice("twice", TWICE_MESSAGE))
            if uploader.update_required is not None:
                upload_notices.append(update_required_notice(uploader.update_required.min_version, uploader.update_required.download_url))
            elif uploader.auth_rejected:
                upload_notices.append(Notice("login", LOGIN_REJECTED_MESSAGE, action="reconnect"))
            if upload_notices != last_upload_notices:
                last_upload_notices = upload_notices
                app.push(StatusUpdate(log_only=True, notices=tuple(upload_notices), notice_group="upload"))
                for notice in upload_notices:
                    if notice.id in ("login", "twice"):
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
        time.sleep(UPLOAD_POLL_SECONDS)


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
        help="Start with the window minimized to the taskbar (the installer's autostart option).",
    )
    # Started by the window's "Open analysis" button (Client + analysis app)
    parser.add_argument("--analysis-window", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--lap", type=int, default=None, help=argparse.SUPPRESS)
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
    from client.single_instance import acquire, show_already_running

    if not acquire():
        logger.warning("Garage16 is already running — this second start exits.")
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
    from client.telemetry.debug_recording import FOLDER as DEBUG_FOLDER, DebugRecording

    recorder = LapRecorder(data_dir=str(resolve_data_dir()))
    debug = DebugRecording(recorder.data_dir / DEBUG_FOLDER, client_version=CLIENT_VERSION)
    app = holder["app"] = GarageApp(on_reconnect=on_reconnect, on_open_analysis=launcher.open,
                                    analysis_choice=analysis_choice, start_minimized=args.minimized,
                                    setup_url=lambda: website_link((_from_file() or config).api_url, "setup"), debug_recording=debug)

    own_bests = OwnBests(recorder.data_dir)
    run_in_background(telemetry_loop, app, recorder, debug, own_bests)
    run_in_background(uploader_loop, app, recorder, config, reconfig_queue, own_bests)

    try:
        app.run()
    finally:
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
