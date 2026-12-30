"""settings_dialog.py — the settings window ("Einstellungen"), opened by the gear in the header.

Everything takes effect at once and is saved (client_config.json); there is no "Save". Three tabs, so that the
window fits a small screen (and anything more scrolls, client/gui/widgets.py Dialog):
  General            Look (theme, language), Start (autostart with Windows — the installer's own Startup shortcut,
                     client/autostart.py), Window and records (V1.0.9: minimise to the notification area, the record window),
                     Analysis (browser or the app's own window, only in the "Client + analysis app" edition)
  Laps and account   how long the telemetry file of an UPLOADED lap stays on this PC (the lap list and the best times
                     stay); reconnect, open the log folder
  Overlays (Beta)    the windows over the game (client/gui/overlays_tab.py, V1.1) — only where the client has them
  Troubleshooting    record the raw timing values of one lap (client/telemetry/debug_recording.py) — only where it exists
"""

from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Tuple

from client import autostart, i18n
from client.config import RECORDS_ALL, RECORDS_OFF, RECORDS_OWN
from client.gui import theme as theme_module
from client.gui.widgets import Dialog, button, icon_button, wrap_to_width
from client.i18n import N_, t

if TYPE_CHECKING:  # pragma: no cover
    from client.gui.app import GarageApp

logger = logging.getLogger("garage16.window")

THEME_CHOICES = (("auto", N_("Like Windows")), ("light", N_("Light")), ("dark", N_("Dark")))
LANGUAGE_CHOICES = (("auto", N_("Like Windows")), ("de", "Deutsch"), ("en", "English"))
# (days, label): 14 is what the client did before the setting existed; 0 = never delete
RETENTION_CHOICES = ((7, N_("7 days")), (14, N_("14 days (standard)")), (30, N_("30 days")), (90, N_("90 days")), (365, N_("1 year")),
                     (0, N_("Never delete")))
RECORD_CHOICES = ((RECORDS_OFF, N_("Off")), (RECORDS_OWN, N_("Only my own bests")), (RECORDS_ALL, N_("Also new Garage16 Bests by others")))
DEBUG_TEXTS = {
    "off": N_("Off"),
    "armed": N_("Switched on — waiting for the start of your next lap."),
    "recording": N_("Recording this lap …"),
    "done": N_("Done. The file is in the folder."),
}


def retention_label(days: float) -> str:
    for value, label in RETENTION_CHOICES:
        if value == days:
            return t(label)
    return t("{0} days", f"{days:g}")


class _Page:
    """One tab: sections with a heading, rows (label left, control right) and notes, all from the top."""

    def __init__(self, parent, px):
        self.frame = ttk.Frame(parent, padding=(0, px(16), 0, 0))
        self.frame.columnconfigure(1, weight=1)
        self.px = px
        self.next_row = 0

    def heading(self, text: str) -> None:
        ttk.Label(self.frame, text=text, style="Heading.TLabel").grid(row=self.next_row, column=0, columnspan=2, sticky="w",
                                                                      pady=(self.px(12) if self.next_row else 0, self.px(2)))
        ttk.Separator(self.frame).grid(row=self.next_row + 1, column=0, columnspan=2, sticky="ew", pady=(0, self.px(4)))
        self.next_row += 2

    def row(self, label: str) -> ttk.Frame:
        holder = _row(self.frame, label, self.next_row, self.px)
        self.next_row += 1
        return holder

    def note(self, text: str, role: str = "Small") -> ttk.Label:
        label = ttk.Label(self.frame, text=text, style=f"{role}.TLabel", justify="left")
        label.grid(row=self.next_row, column=0, columnspan=2, sticky="ew", pady=(0, self.px(4)))
        wrap_to_width(label, minimum=self.px(300))
        self.next_row += 1
        return label


def _row(parent, label: str, row: int, px) -> ttk.Frame:
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="nw", padx=(0, px(16)), pady=(px(6), px(6)))
    holder = ttk.Frame(parent)
    holder.grid(row=row, column=1, sticky="ew", pady=(px(2), px(2)))
    return holder


def _choice(parent, choices: Tuple[Tuple[object, str], ...], current, on_change, width: int = 22) -> ttk.Combobox:
    box = ttk.Combobox(parent, state="readonly", width=width, values=[t(label) for _, label in choices])
    box.set(next((t(label) for value, label in choices if value == current), t(choices[0][1])))
    box.bind("<<ComboboxSelected>>", lambda _e: (on_change(choices[box.current()][0]), box.selection_clear()), add="+")
    return box


def _diagnostics(app: "GarageApp", dialog, page: _Page, px) -> None:
    """The button that writes the diagnostics file. The work is done by a thread (many laps take a moment)."""
    from client.opener import open_path

    page.heading(t("Diagnostics"))
    holder = page.row(t("For support"))
    result: dict = {}
    status = ttk.Label(holder, style="Small.TLabel", justify="left")

    def work() -> None:
        try:
            result["path"] = app.make_diagnostics()
        except Exception as exc:  # noqa: BLE001 — said in the window, details in the log
            logger.exception("The diagnostics file could not be written")
            result["error"] = exc

    def start() -> None:
        result.clear()
        make.state(["disabled"])
        status.configure(text=t("Working …"))
        threading.Thread(target=work, name="diagnostics", daemon=True).start()
        app.root.after(150, wait)

    def wait() -> None:
        if not result:
            app.root.after(150, wait)
            return
        path = result.get("path")
        if path is not None:
            open_path(path.parent)
        if dialog.window.winfo_exists():
            make.state(["!disabled"])
            status.configure(text=t("Done: {0}", path.name) if path is not None else t("The file could not be written. The log file says why."))

    make = icon_button(holder, t("Create diagnostics file"), start, "folder")
    make.pack(anchor="w")
    status.pack(anchor="w", pady=(px(4), 0))
    page.note(t("A ZIP file with the log, your settings and the state of the uploads. Your login, e-mail address, IP addresses and your "
                "Windows user name are removed. The file stays on this PC until you send it yourself."))


def open_settings(app: "GarageApp", tab: str = "") -> None:
    from client import config
    from client.opener import open_path

    dialog = Dialog(app.root, t("Settings"))
    px = dialog.theme.px
    tabs = ttk.Notebook(dialog.body)
    tabs.pack(fill="both", expand=True)
    general, laps = _Page(tabs, px), _Page(tabs, px)
    tabs.add(general.frame, text=t("General"))
    tabs.add(laps.frame, text=t("Laps and account"))

    # ---- look
    general.heading(t("Look"))
    _choice(general.row(t("Theme")), THEME_CHOICES, theme_module.mode_setting(), app.set_theme).pack(anchor="w")

    def change_language(setting: str) -> None:
        if setting == i18n.language_setting():
            return
        app.set_language(setting)
        dialog.close()
        app.root.after(0, lambda: open_settings(app))             # this window is made again, in the new language

    _choice(general.row(t("Language")), LANGUAGE_CHOICES, i18n.language_setting(), change_language).pack(anchor="w")

    # ---- start
    general.heading(t("Start"))
    mode = autostart.get_mode() if autostart.available() else autostart.OFF
    holder = general.row(t("With Windows"))
    start_var = tk.BooleanVar(dialog.window, value=mode != autostart.OFF)
    minimized_var = tk.BooleanVar(dialog.window, value=mode == autostart.MINIMIZED)
    problem = ttk.Label(general.frame, style="Error.TLabel")
    box = ttk.Checkbutton(holder, text=t("Start Garage16 when I log in to Windows"), variable=start_var)
    box.pack(anchor="w")
    minimized = ttk.Checkbutton(holder, text=t("Start minimized"), variable=minimized_var)
    minimized.pack(anchor="w", padx=(px(24), 0))

    def apply_autostart() -> None:
        wanted = (autostart.MINIMIZED if minimized_var.get() else autostart.WINDOW) if start_var.get() else autostart.OFF
        for part in (box, minimized):                             # until Windows has answered (PowerShell can take seconds)
            part.configure(state="disabled")
        autostart.set_mode_in_background(wanted, autostart_changed, app.root.after)

    def autostart_changed(ok: bool) -> None:
        if not dialog.window.winfo_exists():                      # closed in the meantime: the change stands, nothing to show
            return
        box.configure(state="normal")
        minimized.configure(state="normal" if start_var.get() else "disabled")
        if ok:
            problem.grid_remove()
        else:
            problem.configure(text=t("Autostart could not be changed."))
            problem.grid(row=error_row, column=0, columnspan=2, sticky="w")

    box.configure(command=apply_autostart)
    minimized.configure(command=apply_autostart)
    minimized.configure(state="normal" if start_var.get() else "disabled")
    error_row = general.next_row                                  # the place of the error line
    if not autostart.available():
        box.configure(state="disabled")
        minimized.configure(state="disabled")
        reason = autostart.unavailable_reason()
        general.note(t("Autostart works on Windows with the installed Garage16.") if reason == "not_windows"
                     else t("Autostart is available once Garage16 is installed with its setup program."))
    else:
        general.next_row += 1
        problem.grid_remove()

    # ---- window and records
    general.heading(t("Window and records"))
    tray_var = tk.BooleanVar(dialog.window, value=config.minimize_to_tray())
    ttk.Checkbutton(general.row(t("When minimized")), text=t("Only show the icon in the notification area"), variable=tray_var,
                    command=lambda: config.write_setting(config.TRAY_SETTING, bool(tray_var.get()))).pack(anchor="w")
    if app.tray is not None and not app.tray.present:
        general.note(t("The icon is not available at the moment. Garage16 stays in the taskbar."))
    _choice(general.row(t("Record window")), RECORD_CHOICES, config.record_level(),
            lambda level: config.write_setting(config.RECORD_SETTING, level), width=34).pack(anchor="w")
    general.note(t("A small window in the corner of the screen. It never takes the focus from LMU."))

    # ---- analysis
    general.heading(t("Analysis"))
    if app.browser_var is not None:
        app.browser_box = ttk.Checkbutton(general.row(""), text=t("Open the analysis in my browser instead"), variable=app.browser_var,
                                          command=lambda: app.set_prefers_browser(app.browser_var.get()))
        app.browser_box.pack(anchor="w")
    else:
        general.note(t("This version opens the analysis in your browser."), "Muted")

    # ---- laps on this PC
    laps.heading(t("Recorded laps"))
    days = config.local_retention_days()
    overridden = bool(config.env("LOCAL_RETENTION_DAYS"))
    keep = _choice(laps.row(t("Keep telemetry files")), RETENTION_CHOICES, days, lambda value: config.write_setting("local_retention_days", value))
    keep.pack(anchor="w")
    if days not in [value for value, _ in RETENTION_CHOICES]:
        keep.set(retention_label(days))
    if overridden:
        keep.configure(state="disabled")
    laps.note(t("Only after the server has accepted a lap, and only its large telemetry file, is deleted after this time. "
                "Waiting, rejected and unclear laps are never deleted. Your lap list and your best times stay.") +
              (" " + t("The environment variable GARAGE16_LOCAL_RETENTION_DAYS is set and decides.") if overridden else ""))
    if app.on_send_refused is not None:
        again = button(laps.row(t("Refused laps")), t("Send them again"), lambda: (again.configure(state="disabled"), app.on_send_refused()), kind="small")
        again.pack(anchor="w")
        laps.note(t("Laps the server did not accept are kept on this PC. After an update of the server or of Garage16 it may take them."))

    # ---- account
    laps.heading(t("Account"))
    holder = laps.row(t("Connection"))
    if app._on_reconnect is not None:
        button(holder, t("Reconnect account…"), lambda: (dialog.close(), app._on_reconnect())).pack(side="left", padx=(0, px(8)))
    log_folder = config.log_file_path().parent
    icon_button(holder, t("Open log folder"), lambda: open_path(log_folder), "folder").pack(side="left")

    # ---- overlays
    if app.overlays is not None:
        from client.gui.overlays_tab import build_tab

        page = _Page(tabs, px)
        tabs.add(page.frame, text=t("Overlays (Beta)"))
        build_tab(app, dialog, page)
        if tab == "overlays":
            tabs.select(page.frame)

    # ---- debug
    debug = app.debug_recording
    if debug is not None or app.make_diagnostics is not None:
        trouble = _Page(tabs, px)
        tabs.add(trouble.frame, text=t("Troubleshooting"))
    if app.make_diagnostics is not None:
        _diagnostics(app, dialog, trouble, px)
    if debug is not None:
        trouble.heading(t("Debug"))
        holder = trouble.row(t("Lap timing"))
        debug_var = tk.BooleanVar(dialog.window, value=debug.armed)
        status = ttk.Label(holder, style="Small.TLabel", justify="left")

        def toggled() -> None:
            (debug.arm if debug_var.get() else debug.disarm)()
            refresh()

        ttk.Checkbutton(holder, text=t("Record the raw timing values of the next lap"), variable=debug_var, command=toggled).pack(anchor="w")
        status.pack(anchor="w", padx=(px(24), 0))
        folder_button = icon_button(holder, t("Open folder"), lambda: open_path(debug.folder), "folder", kind="small")
        folder_button.pack(anchor="w", padx=(px(24), 0), pady=(px(4), 0))

        def refresh() -> None:
            if not dialog.window.winfo_exists():
                return
            state, path = debug.status()
            debug_var.set(debug.armed)
            status.configure(text=t(DEBUG_TEXTS.get(state, DEBUG_TEXTS["off"])))
            folder_button.state(["!disabled"] if debug.folder.exists() else ["disabled"])
            dialog.window.after(1000, refresh)

        refresh()
        trouble.note(t("For finding out whether LMU delivers lap times in whole seconds (for example at Le Mans). One lap is written to a "
                       "file; it switches itself off afterwards. The file holds numbers only: no names, no e-mail address, no login."))

    dialog.add_button(t("Close"), dialog.close, primary=True)
    dialog.run()
