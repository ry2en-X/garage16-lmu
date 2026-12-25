"""scripts/dev/client_screenshots.py — pictures of the client's window in its typical states.

    xvfb-run -a -s "-screen 0 1600x1400x24" python -m scripts.dev.client_screenshots --out /tmp/shots

Needs a display (Xvfb is enough), ImageMagick's `import`, and for the real look the client's fonts once in
~/.fonts (cp client/assets/fonts/*.ttf ~/.fonts/ && fc-cache -f): the private loading is Windows only.
No network, no LMU, no configuration of this computer: the states are the StatusUpdate objects the threads
would send. Another window joins in with one more function in SCENES (it gets the open GarageApp).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from itertools import product
from pathlib import Path

from client.gui.status import LapResult, Notice, ServerStatus, StatusUpdate

VALID = LapResult(lap_time=125.386, is_valid=True, key="a.json", lap_number=11, sectors=(38.104, 45.871, 41.411),
                  best_time=125.102, delta=0.284, sector_deltas=(0.412, -0.153, 0.025))
BEST = LapResult(lap_time=208.412, is_valid=True, key="a.json", lap_number=4, sectors=(33.120, 74.220, 101.072),
                 best_time=208.900, delta=-0.488, sector_deltas=(-0.201, 0.110, -0.397))
INVALID = LapResult(lap_time=126.940, is_valid=False, key="a.json", lap_number=12, sectors=(38.300, 47.029, 41.611),
                    reasons=("game_invalidated",), best_time=125.102, delta=1.838, sector_deltas=(0.608, 1.005, 0.225))


MEASURED = LapResult(lap_time=131.482, is_valid=False, key="a.json", lap_number=13, reasons=("no_lap_time",), best_time=125.102, delta=6.38,
                     measured=True)


def _drive(app, track="Circuit de Spa-Francorchamps", model="Ferrari 499P", session=10, lap=12) -> None:
    app.push(StatusUpdate(connected=True, lmu_state="driving", track_name=track, car_name="Ferrari AF Corse 2025 #50:LM",
                          car_model=model, session_type=session, lap_number=lap))


def _server(app, state="online", latency=42, waiting=0) -> None:
    app.push(StatusUpdate(log_only=True, server=ServerStatus(state, latency, waiting, "19:42")))


def _lap(app, lap, upload) -> None:
    app.push(StatusUpdate(log_only=True, last_lap_time=lap.lap_time, last_lap_valid=lap.is_valid, lap=lap,
                          log_kind="lap"))
    # an uploaded lap has its id on the server — "Analyse last lap" opens exactly the lap shown (V1.0.6 WP-11d)
    app.push(StatusUpdate(log_only=True, upload_key=lap.key, upload_state=upload, server_lap_id=4711 if upload == "uploaded" else None))


def waiting(app) -> None:
    app.push(StatusUpdate(connected=False, lmu_state="waiting", log_line="Waiting for LMU to start..."))
    _server(app)


def driving(app) -> None:
    app.push(StatusUpdate(log_only=True, log_line="Connected to LMU shared memory."))
    _drive(app, session=2, lap=1)
    _server(app)


def lap_valid(app) -> None:
    _drive(app)
    _lap(app, VALID, "uploaded")
    _server(app)
    app.push(StatusUpdate(log_only=True, last_lap_id=4711, log_line="Uploaded 1 lap(s)."))


def laps_waiting(app) -> None:
    """V1.1: three laps wait, one of them without a lap time from LMU; one lap number has no lap."""
    _drive(app, lap=15)
    _lap(app, MEASURED, "held")
    app.push(StatusUpdate(log_only=True, log_kind="warn", log_args=(14, "1.9", "7.0"),
                          log_line="Lap {0} not saved: no lap time from LMU, and only {1} of {2} km were driven."))
    app.push(StatusUpdate(log_only=True, server=ServerStatus("offline", None, 3, "19:42", held_back=1)))


def lap_best(app) -> None:
    _drive(app, track="Circuit de la Sarthe", session=6, lap=5)
    _lap(app, BEST, "uploading")
    _server(app, "uploading", waiting=1)


def lap_invalid(app) -> None:
    _drive(app, lap=13)
    _lap(app, INVALID, "uploaded")
    _server(app)
    app.push(StatusUpdate(log_only=True, last_lap_id=4711))


def offline(app) -> None:
    _drive(app)
    _lap(app, VALID, "waiting")
    _server(app, "offline", None, 3)
    app.push(StatusUpdate(log_only=True, notice="Can't reach the Garage16 server right now — your laps are saved and will "
                          "upload automatically once it's back.", notice_url=""))


def update_needed(app) -> None:
    from client.update_notice import format_update_required_message

    _drive(app)
    _lap(app, VALID, "waiting")
    _server(app, "update", 38, 3)
    url = "https://example.com/download"
    app.push(StatusUpdate(log_only=True, notice=format_update_required_message("1.0.6", url), notice_url=url))


# --- V1.0.6 WP-8. A scene may return the window to photograph (a dialog, the compact view); None = the main window.

def feed_filled(app) -> None:

    _drive(app, track="Circuit de la Sarthe", session=10, lap=9)
    app.push(StatusUpdate(log_only=True, log_line="Connected to LMU shared memory.", log_kind="good"))
    laps = [("a1.json", 7, 211.0, True, "uploaded", 4701), ("a2.json", 8, 209.874, True, "uploaded", 4702),
            ("a3.json", 9, 208.412, True, "uploaded", 4703), ("a4.json", 10, 215.301, False, "uploaded", 4704)]
    for key, number, seconds, valid, state, server_id in laps:
        lap = LapResult(lap_time=seconds, is_valid=valid, key=key, lap_number=number, sectors=(60.0, 80.0, seconds - 140.0),
                        reasons=() if valid else ("pit_lane",), best_time=210.0 if number < 9 else 209.874,
                        delta=seconds - (210.0 if number < 9 else 209.874))
        app.push(StatusUpdate(log_only=True, last_lap_time=seconds, last_lap_valid=valid, lap=lap, log_kind="lap", upload_key=key,
                              upload_state="waiting"))
        app.push(StatusUpdate(log_only=True, upload_key=key, upload_state=state, server_lap_id=server_id))
    app.push(StatusUpdate(log_only=True, log_line="The server is not reachable. Your laps are kept and uploaded later.", log_kind="warn"))
    app.push(StatusUpdate(log_only=True, log_line="A lap was not accepted by the server. Details are in the log file.", log_kind="error"))
    lap = LapResult(lap_time=207.9, is_valid=True, key="a5.json", lap_number=11, sectors=(59.8, 79.9, 68.2), best_time=208.412,
                    delta=-0.512, sector_deltas=(-0.2, -0.1, -0.2))
    app.push(StatusUpdate(log_only=True, last_lap_time=207.9, last_lap_valid=True, lap=lap, log_kind="lap", upload_key="a5.json",
                          upload_state="waiting"))
    _server(app, "uploading", waiting=1)
    app.push(StatusUpdate(log_only=True, last_lap_id=4704))


def banners(app) -> None:
    from client.update_notice import update_required_notice

    _drive(app)
    _lap(app, VALID, "uploaded")
    app.push(StatusUpdate(log_only=True, notices=(update_required_notice("1.0.6", "https://example.com/download"),), notice_group="check"))
    app.push(StatusUpdate(log_only=True, notices=(Notice("offline", "Can't reach the Garage16 server right now — your laps are saved "
                                                         "and will upload automatically once it's back."),), notice_group="upload"))
    app.push(StatusUpdate(log_only=True, notices=(Notice("login", "Garage16 rejected your login (it may have been reset or revoked). "
                                                         "Click \"Reconnect account…\" and enter your current Auth token and Client secret.",
                                                         action="reconnect"),), notice_group="app"))
    _server(app, "login", 38, 3)


def best_hint(app) -> None:
    _drive(app, track="Circuit de la Sarthe", session=6, lap=5)
    _lap(app, BEST, "uploaded")
    _server(app)
    app.push(StatusUpdate(log_only=True, upload_key=BEST.key, upload_state="uploaded", server_lap_id=4711))
    app.push(StatusUpdate(log_only=True, last_lap_id=4711))


def lmu_help(app) -> None:
    import time

    app._setup_url = lambda: "https://garage16.example/#/setup"
    waiting(app)
    app._state.waiting_since = time.monotonic() - 90


def lmu_help_no_data(app) -> None:
    import time

    app._setup_url = lambda: "https://garage16.example/#/setup"
    app.push(StatusUpdate(connected=False, lmu_state="no_data", log_line="LMU is running, but its shared memory is not there yet."))
    _server(app)
    app._state.waiting_since = time.monotonic() - 90


def compact(app):
    lap_valid(app)
    app.root.update()
    app.enter_compact()
    return app.compact.window


class _FakeDebug:
    armed, folder = True, Path("/nonexistent")

    def arm(self): ...
    def disarm(self): ...
    def status(self): return "armed", None


def _settings(app, tab: int):
    from tkinter import ttk

    from client.gui.widgets import Dialog

    app.debug_recording = _FakeDebug()
    app.open_settings()
    dialog = Dialog.last

    def notebook(widget):
        for child in widget.winfo_children():
            if isinstance(child, ttk.Notebook):
                return child
            found = notebook(child)
            if found is not None:
                return found

    notebook(dialog.window).select(tab)
    return dialog.window


def settings(app):
    return _settings(app, 0)


def settings_laps(app):
    return _settings(app, 1)


def settings_debug(app):
    return _settings(app, 2)


# --- V1.0.9: the record window (client/gui/record_popup.py)

def _record_window(app, own=None, others=()):
    app.root.geometry("+0+0")
    if own is not None:
        app.record_popup.show_own(own)
    else:
        app.record_popup.show_others(others, len(others))
    return app.record_popup.window


def _others(count: int):
    from client.gui.status import Record

    return tuple(Record("garage16", *values) for values in (
        (95.956, "Autodromo Nazionale Monza", "Ferrari 499P", 11, "Max Muster", 0.412),
        (208.412, "Circuit de la Sarthe", "Porsche 963", 12, "A Driver With A Really Long Display Name", 1.004),
        (125.386, "Circuit de Spa-Francorchamps", "Mercedes-AMG LMGT3 Evo Prototype", 13, "Kim", 0.021),
        (88.001, "Fuji Speedway", "Toyota GR010", 14, "Jo", 0.5), (99.001, "Sebring International Raceway", "Cadillac V-Series.R", 15, "Jo", 0.5))[:count])


def record_personal(app):
    from client.gui.status import Record

    return _record_window(app, Record("personal", 208.412, "Circuit de la Sarthe", "Ferrari 499P", 4711, gain=0.488))


def record_garage16(app):
    from client.gui.status import Record

    return _record_window(app, Record("garage16", 125.386, "Circuit de Spa-Francorchamps", "Ferrari 499P", 4711))


def record_this_pc(app):
    from client.gui.status import Record

    return _record_window(app, Record("this_pc", 208.412, "Circuit de la Sarthe", "Ferrari 499P", 4711, gain=0.488))


def record_other(app):
    return _record_window(app, others=_others(1))


def record_others(app):
    return _record_window(app, others=_others(5))


def compact_invalid(app):
    lap_invalid(app)
    app.root.update()
    app.enter_compact()
    return app.compact.window


def hints_dialog(app):
    from client.gui.widgets import Dialog

    banners(app)
    for _ in range(6):                       # the updates are taken from the queue by the window's own timer
        app.root.after(60, app.root.quit)
        app.root.mainloop()
    app._show_all_hints()
    return Dialog.last.window


def _login(app, fill=False, error=False, advanced=False):
    from tkinter import ttk

    from client.gui.setup_dialog import run_setup_dialog
    from client.gui.widgets import Dialog

    run_setup_dialog("https://garage16.example", parent=app.root)
    window = Dialog.last.window

    def walk(w):
        for c in w.winfo_children():
            yield c
            yield from walk(c)

    entries = [w for w in walk(window) if isinstance(w, ttk.Entry)]
    buttons = [w for w in walk(window) if isinstance(w, ttk.Button)]
    if fill:
        entries[0].insert(0, "driver@example.com")
        entries[1].insert(0, "my secret password")
    if error:
        entries[2].delete(0, "end")
        entries[2].insert(0, "http://127.0.0.1:9")
        [b for b in buttons if str(b["style"]) == "Primary.TButton"][0].invoke()
    if advanced:
        [b for b in buttons if "Advanced" in str(b.cget("text")) or "Erweitert" in str(b.cget("text"))][0].invoke()
    return window


def login(app):
    return _login(app)


def login_error(app):
    return _login(app, fill=True, error=True)


def login_advanced(app):
    return _login(app, advanced=True)


SCENES = {f.__name__: f for f in (waiting, driving, lap_valid, laps_waiting, lap_best, lap_invalid, offline, update_needed, feed_filled, banners,
                                  best_hint, lmu_help, lmu_help_no_data, compact, compact_invalid, settings, settings_laps, settings_debug,
                                  hints_dialog, login, login_error, login_advanced, record_personal, record_garage16, record_this_pc,
                                  record_other, record_others)}


def _shoot(name: str, theme: str, language: str, scale: float, width: int, target: Path) -> None:
    """One picture, in this process (one Tk root per process keeps the states apart)."""
    from client import i18n
    from client.gui.app import GarageApp

    i18n.use_language(language)
    app = GarageApp(on_reconnect=lambda: None, on_open_analysis=lambda *a, **k: None, on_try_now=lambda: None, analysis_choice=(False, lambda v: None))
    app.theme.use(theme)
    if width:
        app.root.geometry(f"{app.theme.px(width)}x{app.root.winfo_height()}")
    from client.gui.widgets import Dialog

    Dialog.run = lambda self: (self.present(), setattr(Dialog, "last", self))      # the dialogs are modal: here they are only built and placed
    window = SCENES[name](app)
    for _ in range(12):                      # a few turns of the event loop: queue, fonts, pulse
        app.root.after(40, app.root.quit)
        app.root.mainloop()
    app.root.update()
    shown = window or app.root
    if window is not None:
        shown.update()
    subprocess.run(["import", "-window", str(shown.winfo_id()), str(target)], check=True)
    short = [w for w in (app.content,) if w.winfo_reqheight() > w.winfo_height() or w.winfo_reqwidth() > w.winfo_width()]
    print(f"{target.name}: {shown.winfo_width()}x{shown.winfo_height()} (minimum {app.root.minsize()}){' CUT OFF' if short and window is None else ''}")
    app.root.destroy()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--scene", choices=SCENES, action="append")
    parser.add_argument("--theme", choices=("dark", "light"), action="append")
    parser.add_argument("--language", choices=("en", "de"), action="append")
    parser.add_argument("--scale", type=float, action="append")
    parser.add_argument("--width", type=int, default=0, help="design pixels (default: the window's own)")
    parser.add_argument("--one", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not shutil.which("import"):
        sys.exit("ImageMagick (import) is needed for the pictures.")
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = list(product(args.scene or SCENES, args.theme or ("dark", "light"), args.language or ("de", "en"), args.scale or (1.0, 1.5)))
    if args.one:
        (scene, theme, language, scale), = jobs
        suffix = f"_w{args.width}" if args.width else ""
        _shoot(scene, theme, language, scale, args.width, args.out / f"{scene}_{theme}_{language}_{round(scale * 100)}{suffix}.png")
        return 0
    with tempfile.TemporaryDirectory() as config_dir:      # never this computer's own settings
        for scene, theme, language, scale in jobs:
            env = dict(os.environ, GARAGE16_UI_SCALE=str(scale), GARAGE16_CONFIG_DIR=config_dir)
            done = subprocess.run([sys.executable, "-m", "scripts.dev.client_screenshots", "--one", "--out", str(args.out), "--scene", scene,
                                   "--theme", theme, "--language", language, "--scale", str(scale), "--width", str(args.width)], env=env)
            if done.returncode:
                return done.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
