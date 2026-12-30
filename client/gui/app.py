"""
app.py — the window of the Garage16 client.

Not a dashboard (that is the website's job): it shows at a glance that the client works — the LEDs "LMU"
and "Server" — what is being driven, how the last lap was and whether it is uploaded, and opens the
analysis. Built from the blocks in widgets.py in the look of theme.py; texts through client/i18n.py.

How it hangs together: the background threads push StatusUpdate objects into a queue (push()). The UI
thread takes them out 5 times per second, keeps what they say in self._state and draws from there. Because
everything on screen comes from _state, the window can be rebuilt at any time (another language, a screen
with another scaling) without losing anything.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import tkinter as tk
import webbrowser
from dataclasses import dataclass, field, replace
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from client import i18n
from client.config import RECORDS_ALL, RECORDS_OFF, record_level
from client.gui import placement, tray, windows
from client.gui.compact import CompactWindow
from client.gui.feed import ActivityFeed, FeedEntry
from client.gui.record_popup import RecordPopup
from client.gui.status import (
    LMU_DRIVING, LMU_HINTS, LMU_NO_DATA, LMU_STARTING, LMU_STATES, LMU_WAITING, MAX_BANNERS,
    REVIEW_APPROVED, REVIEW_NOT_SCORED, REVIEW_OPEN, REVIEW_REFUSED, SERVER_STATES, UPLOAD_DONE, UPLOAD_RUNNING, UPLOAD_STATES, UPLOAD_WAITING,
    LapResult, Notice, ServerStatus, ServerVerdict, StatusUpdate, best_hint, format_time, invalid_reason, ordered_notices, queue_line, session_label,
    should_update_last_lap, should_update_telemetry_fields,
)
from client.gui.theme import install
from client.gui.widgets import (
    Banner, Card, Dialog, ElidedLabel, IconLabel, SectorStrip, StatusLed, Tooltip, button, format_gap, icon_button, make_clickable, wrap_to_width,
)
from client.i18n import N_, t, tp
from client.tracks import short_track_name
from client.update_notice import is_safe_download_url

logger = logging.getLogger("garage16.window")

POLL_MS = 200
FOLLOW_WINDOWS_MS = 3000          # "theme as Windows": how often the setting is looked up
# design pixels (100 %)
DEFAULT_WIDTH, DEFAULT_HEIGHT = 640, 712
MIN_WIDTH = 560
MIN_ROWS = 2                      # the activity list shows at least this many lines, or it gives way; a window of the standard size shows 5
STANDARD_ROWS = 5
ROW_HEIGHT = 28                   # a line of the activity list (design pixels, as in theme.py)
ONE_HINT = 132                    # about what one hint (3 lines of text, a button, the "+n more" link) takes: kept free before a screen counts as low
LMU_HELP_AFTER_S = 60             # waiting for LMU this long: the window offers the setup guide
BEST_HINT_S = 20                  # how long the "new best" hint stays
FEED_HINT_S = 4
SAVE_WINDOW_MS = 700              # size and place are written this long after the last change
WINDOW_SETTING = "window"

NOTICE_BUTTONS = {"download": N_("Open download page"), "setup": N_("Open the setup guide"), "storage": N_("Manage storage"), "reconnect": N_("Reconnect account…"),
                  "log": N_("Open log file")}
LMU_HELP_WAITING = N_("Garage16 is still waiting for Le Mans Ultimate. Start the game — nothing else is needed. "
                      "If it is already running, the setup guide shows what to check.")
LMU_HELP_NO_DATA = N_("LMU is running, but Garage16 does not find its shared memory (the interface LMU uses to hand out live data). It appears once a session is loaded; "
                      "if it never does, shared memory may be switched off in LMU. The setup guide shows where.")
LAPS_REMEMBERED = 200             # laps whose result is kept to match later upload news (the activity list holds as many)


_SHOW = object()                  # in the window's queue instead of a StatusUpdate: come to the front


@dataclass(frozen=True)
class _TrayEvent:                 # … and this one: something happened at the icon in the notification area
    name: str


@dataclass
class _State:
    """Everything the window shows."""
    live: StatusUpdate = field(default_factory=lambda: StatusUpdate(lmu_state=LMU_STARTING))
    lap: Optional[LapResult] = None
    upload: Optional[str] = None
    server: ServerStatus = field(default_factory=ServerStatus)
    notice: str = ""
    notice_url: str = ""
    notices: Dict[str, Tuple[Notice, ...]] = field(default_factory=dict)      # hints by source (StatusUpdate.notice_group)
    last_lap_id: Optional[int] = None
    lap_ids: Dict[str, int] = field(default_factory=dict)                     # LapResult.key -> the server's id (uploaded laps)
    log: List[FeedEntry] = field(default_factory=list)
    waiting_since: Optional[float] = None                                     # since when LMU is not found (monotonic)
    lmu_help_closed: bool = False
    lmu_help_drawn: bool = False
    best: Optional[Notice] = None
    best_rank: Optional[Tuple[int, float]] = None                             # of the hint shown: a better lap replaces it, a worse one not
    laps: Dict[str, LapResult] = field(default_factory=dict)                  # the finished laps by key (last LAPS_REMEMBERED)
    verdicts: Dict[str, ServerVerdict] = field(default_factory=dict)          # what the server said per uploaded lap
    reviews: Dict[str, str] = field(default_factory=dict)                     # V1.0.8: REVIEW_… of the laps an admin looks at
    judged: set = field(default_factory=set)                                  # keys whose best hint was decided
    in_tray: str = ""                                                         # V1.0.9: "main" or "compact" while only the icon shows that window


class GarageApp:
    """Runs on the main thread; the telemetry/upload loops run in background
    threads and push StatusUpdate objects through a thread-safe queue."""

    def __init__(self, on_reconnect=None, on_open_analysis=None, analysis_choice=None, start_minimized=False, on_try_now: Optional[Callable[[], None]] = None,
                 setup_url: Optional[Callable[[], Optional[str]]] = None, debug_recording=None, make_diagnostics=None, overlays=None, strategy=None,
                 on_send_refused: Optional[Callable[[], None]] = None):
        """on_open_analysis(lap_id or None): opens the analysis (V0.9.2, see
        client/main.py open_analysis). analysis_choice: None in the standard
        edition; in the "Client + analysis app" edition a pair
        (prefers_browser: bool, set_prefers_browser(bool)) for the checkbox.
        start_minimized (V1.0.2, `Garage16.exe --minimized`, the installer's "start minimized"
        autostart): the window starts as a button in the taskbar instead of opening.
        setup_url() -> the website's setup page (the hint while LMU is not found links to it); debug_recording: the
        client/telemetry/debug_recording.py switch that the settings window shows (V1.0.6); make_diagnostics() -> path of a new
        diagnostics file (client/diagnostics.py, V1.0.7); overlays: client/overlays/manager.py, with a tab in the settings (V1.1);
        strategy: client/strategy/service.py, the stint and energy calculator with a window of its own (V1.2); on_send_refused:
        the button in the settings that sends the laps again that the server had refused (V1.2.1)."""
        self.browser_var = None             # the analysis choice (Client + analysis app); its checkbox is in the settings
        self._setup_url = setup_url
        self.debug_recording = debug_recording
        self.make_diagnostics = make_diagnostics
        self.overlays = overlays
        self.strategy, self._strategy_window = strategy, None
        self._on_reconnect = on_reconnect
        self._on_try_now = on_try_now       # V1.1: the button beside the waiting laps (client/main.py wakes the uploader)
        self.on_send_refused = on_send_refused
        self._on_open_analysis = on_open_analysis
        self._analysis_choice = analysis_choice
        self._state = _State()
        from client.icon import apply_to_tk, set_windows_app_id

        set_windows_app_id()          # The taskbar shows the Garage16 icon, not Python's
        self.root = tk.Tk()
        apply_to_tk(self.root)
        self.root.title("Garage16 — Client")
        if analysis_choice is not None and on_open_analysis is not None:
            self.browser_var = tk.BooleanVar(self.root, value=bool(analysis_choice[0]))
        self.theme = install(self.root)
        self.theme.dress_window(self.root)

        self._queue: "queue.Queue[StatusUpdate]" = queue.Queue()
        self._dpi_timer = self._room_timer = self._fit_timer = self._save_timer = None
        self._feed_hint_timer = self._best_timer = None
        self.compact = CompactWindow(self)
        self.record_popup = RecordPopup(self.root, on_open_analysis)
        self.tray: Optional[tray.TrayIcon] = None                 # start_tray()
        self._maximized = False
        self._tight = False
        self._own_height = 0              # the height the window gave itself; any other one is the driver's choice
        self._with_activity = True        # the driver's window is tall enough for the activity list

        self.content: Optional[ttk.Frame] = None
        if start_minimized:
            # Before the first mainloop turn (and before anything asks Tk for its idle tasks), so the
            # window never flashes up: Tk maps it iconic.
            self.root.iconify()
        self._build_widgets()
        self._remembered_place()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Configure>", self._on_configure, add="+")
        self.root.bind("<Unmap>", lambda e: self._minimized_soon() if e.widget is self.root else None, add="+")
        self.root.after(POLL_MS, self._poll_queue)
        self.root.after(FOLLOW_WINDOWS_MS, self._follow_windows)

    # ------------------------------------------------------------------ building

    def _build_widgets(self) -> None:
        """Builds the content. When a screen is too low for it (with a hint or two on top), once more in the tight
        layout: less air between and in the cards, a smaller lap time, the footer's links in the header — nothing is
        cut off and nothing needs a scroll bar, whatever the screen height and Windows scaling."""
        self._set_tight(False)
        self._construct()
        self.root.update_idletasks()
        if self._heights()[0] + self.theme.px(ONE_HINT) > self._room():
            self._state.log = list(self.log_box.entries)
            self.content.destroy()
            self._set_tight(True)
            self._construct()

    def _go_tight(self) -> None:
        """Builds the window again, tight, from what it knows (a hint came that no longer fits in the normal layout)."""
        self._state.log = list(self.log_box.entries)
        for timer in ("_room_timer", "_feed_hint_timer"):
            if getattr(self, timer) is not None:
                self.root.after_cancel(getattr(self, timer))
                setattr(self, timer, None)
        self.content.destroy()
        self._set_tight(True)
        self._construct()
        self.compact.rebuild()

    def _set_tight(self, tight: bool) -> None:
        self._tight = tight
        self.theme.set_tight(tight)

    def _room(self) -> int:
        """The height of the screen that a window may use (taskbar, title bar and frame are left out)."""
        return self.root.winfo_screenheight() - self.theme.px(80)

    def _construct(self) -> None:
        px = self.theme.px
        tight = self._tight
        self.content = ttk.Frame(self.root)
        self.content.pack(fill="both", expand=True)
        self._build_header(self.content).pack(fill="x")

        page = self.page = ttk.Frame(self.content, padding=(px(8), px(8), px(8), px(4)) if tight else (px(16), px(16), px(16), px(8)))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(4, weight=1)
        gap = (0, px(8 if tight else 12))

        # Hints a friend must notice (update required, server moved, offline, LMU not found …): up to three banners, the
        # most important first; where the screen is too low for all of them the first ones and "+2 more". They hide
        # themselves while there is nothing to say; each one has its own height.
        self.hints = ttk.Frame(page)
        self.hints.grid(row=0, column=0, sticky="ew")
        self.banners: List[Banner] = [
            Banner(self.hints, place=lambda banner: banner.pack(fill="x", pady=gap)) for _ in range(MAX_BANNERS)]
        self.more_hints = button(self.hints, "", self._show_all_hints, kind="link")
        self._hint_limit, self._hints_seen, self._hints_height = MAX_BANNERS, None, None
        self.notice = self.banners[0]
        self.notice_label, self.notice_button = self.notice.label, self.notice.action
        for banner in self.banners:
            banner.bind("<Configure>", lambda _e: self._make_room_soon(), add="+")

        self._build_now(page).grid(row=1, column=0, sticky="ew", pady=gap)
        self.last_lap_card = self._build_last_lap(page)
        self.last_lap_card.grid(row=2, column=0, sticky="ew", pady=gap)
        lower = ttk.Frame(page)
        lower.grid(row=3, column=0, sticky="ew")
        self._build_queue(lower).pack(fill="x")
        if self._on_open_analysis is not None:
            self._build_actions(lower).pack(fill="x", pady=(px(4 if tight else 6), 0))
        activity = self.activity = Card(page, t("Activity"))
        self._activity_gap = px(8 if tight else 16)              # goes away together with it
        activity.grid(row=4, column=0, sticky="nsew", pady=(self._activity_gap, 0))
        button(activity.corner, t("Open log file"), self._open_log_file, kind="link").pack(side="right")
        self.log_box = ActivityFeed(activity.body, height=MIN_ROWS, on_open=self._open_feed_key)
        self.log_box.pack(fill="both", expand=True)
        self.feed_hint = ttk.Label(activity.body, style="Muted.Card.TLabel")
        if not tight:
            self._build_footer(page).grid(row=5, column=0, sticky="ew", pady=(px(8), 0))
        page.rowconfigure(6, weight=0)

        self._draw_everything()

    def _build_header(self, parent) -> ttk.Frame:
        px = self.theme.px
        header = ttk.Frame(parent, style="Card.TFrame")
        bar = ttk.Frame(header, style="Card.TFrame", padding=(px(16), px(8 if self._tight else 12)))
        bar.pack(fill="x")
        bar.columnconfigure(1, weight=1)
        logo = self.theme.logo(32 if self._tight else 40)
        if logo is not None:
            ttk.Label(bar, image=logo, style="Card.TLabel").grid(row=0, column=0, rowspan=2, padx=(0, px(12)))
        name = ttk.Frame(bar, style="Card.TFrame")
        name.grid(row=0, column=1, sticky="w")
        ttk.Label(name, text="Garage16", style="Title.Card.TLabel").pack(side="left")
        from client.uploader.uploader import CLIENT_VERSION

        ttk.Label(name, text=t("Client {0}", CLIENT_VERSION), style="Small.Card.TLabel").pack(side="left", anchor="s", padx=(px(8), 0), pady=(0, px(6)))
        self.lmu_led = StatusLed(bar, "LMU", min_text_width=64)
        self.lmu_led.grid(row=0, column=2, padx=(px(16), 0))
        self.server_led = StatusLed(bar, "Server", min_text_width=64)
        self.server_led.grid(row=0, column=3, padx=(px(16), 0))
        self.settings_button = icon_button(bar, "", self.open_settings, "gear", kind="link", size=20)
        self.settings_button.grid(row=0, column=4, padx=(px(12), 0))
        Tooltip(self.settings_button, lambda: t("Settings"))
        if self._tight:                       # the footer is not there: its way into the compact view moves up here
            compact = icon_button(bar, "", self.enter_compact, "compact", kind="link", size=20)
            compact.grid(row=0, column=5, padx=(px(4), 0))
            Tooltip(compact, lambda: t("Compact view"))
            if self.strategy is not None:
                strategy = icon_button(bar, "", self.open_strategy, "bars", kind="link", size=20)
                strategy.grid(row=0, column=6, padx=(px(4), 0))
                Tooltip(strategy, lambda: t("Strategy"))
        ttk.Frame(header, style="Outline.TFrame", height=1).pack(fill="x")
        return header

    @staticmethod
    def _stacked(parent) -> Tuple[ttk.Frame, ttk.Frame]:
        """Two frames in the same place: the content and what is shown while there is none (lift() one of
        them). The card is as tall as the larger one, so the window does not jump."""
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        empty, full = ttk.Frame(parent, style="Card.TFrame"), ttk.Frame(parent, style="Card.TFrame")
        for frame in (empty, full):
            frame.grid(row=0, column=0, sticky="nsew")
        return empty, full

    def _build_now(self, page) -> Card:
        px = self.theme.px
        card = Card(page, "" if self._tight else t("Now"))         # a low screen: no title (the content says what it is)
        self._now_empty, self._now_full = self._stacked(card.body)
        self._now_hint = wrap_to_width(ttk.Label(self._now_empty, style="Muted.Card.TLabel", justify="left"))
        self._now_hint.pack(fill="x", pady=(px(4), 0))

        full = self._now_full
        full.columnconfigure(0, weight=1)
        self.track_label = ElidedLabel(full, "Value")
        self.track_label.grid(row=0, column=0, sticky="ew")
        self.car_label = ElidedLabel(full, "Muted")
        self.car_label.grid(row=1, column=0, sticky="ew")
        self.session_label = ttk.Label(full, style="Value.Card.TLabel")
        self.session_label.grid(row=0, column=1, sticky="w", padx=(px(24), 0))
        ttk.Label(full, text=t("Session"), style="Small.Card.TLabel").grid(row=1, column=1, sticky="w", padx=(px(24), 0))
        self.lap_label = ttk.Label(full, style="Value.Card.TLabel")
        self.lap_label.grid(row=0, column=2, sticky="w", padx=(px(24), 0))
        ttk.Label(full, text=t("Lap"), style="Small.Card.TLabel").grid(row=1, column=2, sticky="w", padx=(px(24), 0))
        full.columnconfigure(2, minsize=px(72))
        return card

    def _build_last_lap(self, page) -> Card:
        px = self.theme.px
        card = Card(page, t("Last lap"))
        self.verdict = IconLabel(card.corner, "Valid")
        self.verdict.pack(side="right")
        full = card.body
        full.columnconfigure(1, weight=1)
        self.time_label = ttk.Label(full, style="Time.Card.TLabel")
        self.time_label.grid(row=0, column=0, sticky="w")
        beside = ttk.Frame(full, style="Card.TFrame")
        beside.grid(row=0, column=1, sticky="w", padx=(px(24), 0))
        self.gap_label = ttk.Label(beside, style="Number.Card.TLabel")
        self.gap_label.pack(anchor="w")
        self.gap_text = ttk.Label(beside, style="Small.Card.TLabel")
        self.gap_text.pack(anchor="w")
        for label in (self.gap_label, self.gap_text):
            Tooltip(label, self._gap_hint)
        self.sectors = SectorStrip(full)
        self.sectors.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(8), px(12)))
        self.upload_label = IconLabel(full, "Muted")
        self.upload_label.grid(row=2, column=0, columnspan=2, sticky="w")
        # A click on the card opens the analysis of this lap, as soon as the server has it
        make_clickable([card], self._open_shown_lap, self._shown_lap_is_open)
        Tooltip(self.time_label, lambda: t("Click to open this lap's analysis.") if self._shown_lap_is_open() else "")
        return card

    def _build_queue(self, page) -> ttk.Frame:
        """V1.1: how many laps wait for their upload and why. Always there, so that nothing jumps when a lap is finished."""
        px = self.theme.px
        row = ttk.Frame(page)
        self.queue_label = IconLabel(row)
        self.queue_label.pack(side="left")
        self.queue_reason = ttk.Label(row, style="Muted.TLabel")
        self.queue_reason.pack(side="left", padx=(px(8), 0))
        self.try_now_button = button(row, t("Try now"), self._try_now, kind="link")
        if self._on_try_now is not None:
            self.try_now_button.pack(side="right")
        for label in (self.queue_label, self.queue_reason):
            Tooltip(label, self._queue_hint)
        return row

    def _build_actions(self, page) -> ttk.Frame:
        px = self.theme.px
        row = ttk.Frame(page)
        # Two dashboards — one lap in detail, or the whole session
        self.laptime_button = icon_button(row, t("LapTime Analyzer"), lambda: self._on_open_analysis(None), "stopwatch", kind="primary")
        self.stint_button = icon_button(row, t("Stint Analyzer"), lambda: self._on_open_analysis(None, view="stints"), "bars")
        self.last_lap_button = icon_button(row, t("Analyse last lap"), self._open_last_lap, "flag", state="disabled")
        Tooltip(self.last_lap_button, lambda: t("Available as soon as the lap is uploaded.") if self._last_lap_target() is None else "")
        buttons = [self.laptime_button, self.stint_button, self.last_lap_button]
        if self.strategy is not None and not self._tight:         # V1.2: two rows of two (a low screen has it in the header)
            buttons.insert(2, icon_button(row, t("Strategy"), self.open_strategy, "page"))
        columns = 2 if len(buttons) == 4 else 3
        for index, widget in enumerate(buttons):
            row.columnconfigure(index % columns, weight=1, uniform="actions")
            widget.grid(row=index // columns, column=index % columns, sticky="ew", padx=(px(8) if index % columns else 0, 0),
                        pady=(px(8) if index >= columns else 0, 0))
        return row

    def _build_footer(self, page) -> ttk.Frame:
        footer = ttk.Frame(page)
        icon_button(footer, t("Compact view"), self.enter_compact, "compact", kind="link").pack(side="left")
        if self.overlays is not None:
            button(footer, t("Overlays (Beta)"), lambda: self.open_settings("overlays"), kind="link").pack(side="left", padx=(self.theme.px(16), 0))
        if self._on_reconnect is not None:
            button(footer, t("Reconnect account…"), self._on_reconnect, kind="link").pack(side="right")
        return footer

    # ------------------------------------------------------------------ size, language, theme, scaling

    def _set_window_size(self, width: int = 0, height: int = 0) -> None:
        """The smallest size at which nothing is cut off, and the starting size (or the one given)."""
        px = self.theme.px
        least_width, least_height, room = self._set_minimum()
        self._resize(max(width or px(DEFAULT_WIDTH), least_width), max(height or self._default_height(room), least_height))

    def _default_height(self, room: int) -> int:
        """The standard height: tall enough for STANDARD_ROWS lines of activity, as far as the screen has room."""
        without, with_activity = self._heights()
        if with_activity > room:                     # not even two lines fit: the window is only as tall as the rest, no empty space
            return without
        return min(max(self.theme.px(DEFAULT_HEIGHT), with_activity + (STANDARD_ROWS - MIN_ROWS) * self.theme.px(ROW_HEIGHT)), room)

    def _resize(self, width: int, height: int) -> None:
        self._own_height = height
        self.root.geometry(f"{width}x{height}")

    def _set_minimum(self) -> Tuple[int, int, int]:
        """Returns the least width and height and the height the screen has room for."""
        self.root.update_idletasks()
        room = self._room()
        least = max(self.theme.px(MIN_WIDTH), self.content.winfo_reqwidth()), min(self._heights()[0], room)
        self.root.minsize(*least)
        return (*least, room)

    def _heights(self) -> Tuple[int, int]:
        """The height everything needs without and with the activity list."""
        needed, activity = self.content.winfo_reqheight(), self.activity.winfo_reqheight() + self._activity_gap
        without = needed - activity if self.activity.winfo_manager() else needed
        return without, without + activity

    def _fit_activity_soon(self) -> None:
        if self._fit_timer is None:           # later: Tk must have worked out the new sizes first
            self._fit_timer = self.root.after(10, self._fit_activity)

    def _fit_activity(self) -> None:
        """On a small screen (or in a window pulled small) the activity list gives way first, so that the
        lap and the buttons are never cut off. What is left over then stays empty below the links, not in the middle."""
        self._fit_timer = None
        fits = self.root.winfo_height() >= self._heights()[1]
        if fits != bool(self.activity.winfo_manager()):
            (self.activity.grid if fits else self.activity.grid_remove)()
        self.page.rowconfigure(4, weight=1 if fits else 0)
        self.page.rowconfigure(6, weight=0 if fits else 1)

    def _make_room_soon(self) -> None:
        if self._room_timer is None:
            self._room_timer = self.root.after(20, self._make_room)

    def _make_room(self) -> None:
        """A banner appeared, changed or went: the window grows only if something would not fit."""
        self._room_timer = None
        self.root.update_idletasks()                        # a size just asked for (remembered window) is in force before we compare
        width, height = self.root.winfo_width(), self.root.winfo_height()
        least_width, least_height, room = self._set_minimum()
        shown = sum(1 for banner in self.banners if banner.winfo_manager())
        if self._heights()[0] > room and shown:              # the hints take more than the screen has
            if shown > 1:                                    # fewer of them, "+n more" …
                self._hint_limit = shown - 1
            elif not self._tight:                            # … the tight layout …
                self._go_tight()
                return
            elif self._hint_limit > 0:                       # … one slim line that opens them all
                self._hint_limit = 0
            else:
                shown = 0
            if shown:
                self._draw_hints()
                return
        wanted = max(least_height, min(self._heights()[1], room)) if self._with_activity else least_height
        hints, before = self.hints.winfo_reqheight(), self._hints_height
        self._hints_height = hints
        target = height if before is None else height + hints - before       # the window grows and shrinks with the hints: the rows stay
        target = max(wanted, min(target, room)) if self._with_activity else max(height, least_height)
        without, with_activity = self._heights()
        if target < with_activity:                          # no place for the activity list: no empty space where it was either
            target = max(least_height, min(without, room))
        if width > 1 and (width < least_width or height != target) and self.root.state() == "normal":
            self._resize(max(width, least_width), target)
        self._fit_activity_soon()

    def rebuild(self) -> None:
        """Builds the window's content again from what is known (new language or scaling)."""
        self._state.log = list(self.log_box.entries)
        for timer in ("_room_timer", "_feed_hint_timer"):
            if getattr(self, timer) is not None:
                self.root.after_cancel(getattr(self, timer))
                setattr(self, timer, None)
        self.content.destroy()
        self._build_widgets()
        self.compact.rebuild()
        if self._strategy_window is not None and self._strategy_window.alive():
            self._strategy_window.dialog.close()
            self.open_strategy()

    # ------------------------------------------------------------------ remembered size and place

    def _remembered_place(self) -> None:
        """Puts the window where it was — if that place is on a screen that exists now (else the window manager decides)."""
        from client.config import read_setting

        least_width, least_height, room = self._set_minimum()
        width, height, spot = placement.place(read_setting(WINDOW_SETTING), self.theme.scale, placement.screens_of(self.root),
                                              (self.theme.px(DEFAULT_WIDTH), self._default_height(room)),
                                              (least_width, least_height))
        self._resize(width, height)
        if spot is not None:
            self.root.geometry(f"{width}x{height}+{spot[0]}+{spot[1]}")

    def _save_window_soon(self) -> None:
        if self._save_timer is None:
            self._save_timer = self.root.after(SAVE_WINDOW_MS, self._save_window)

    def _save_window(self) -> None:
        self._save_timer = None
        root = self.root
        if not root.winfo_exists() or root.state() != "normal" or root.winfo_width() < 2:
            return                                          # minimised, hidden (compact view) or not drawn yet
        from client.config import write_setting

        write_setting(WINDOW_SETTING, placement.to_saved(root.winfo_width(), root.winfo_height(), root.winfo_x(), root.winfo_y(), self.theme.scale))

    def close(self) -> None:
        """The window's close button: remember size and place, then end."""
        try:
            self._save_window()
            self.record_popup.destroy()
            self.compact.destroy()
            self.stop_tray()
        finally:
            self.root.destroy()

    # ------------------------------------------------------------------ the icon in the notification area (V1.0.9)

    def start_tray(self, make=tray.TrayIcon) -> bool:
        """Puts the icon next to the clock (client/main.py calls this once). False where there is none: nothing changes then."""
        from client.icon import asset

        icon = make(asset("garage16.ico"), lambda event: self._queue.put(_TrayEvent(event)))      # called on the icon's thread
        if not icon.start():
            return False
        self.tray = icon
        self._draw_tray()
        return True

    def stop_tray(self) -> None:
        """Takes it away; also called when the program ends through an error. Any number of times."""
        if self.tray is not None:
            icon, self.tray = self.tray, None
            icon.stop()

    def _draw_tray(self) -> None:
        """Tooltip and menu in the window's language, from what the window shows."""
        if self.tray is None:
            return
        state = self._state
        self.tray.show(f"Garage16\nLMU: {t(LMU_STATES[state.live.lmu][1])}\nServer: {t(SERVER_STATES[state.server.state][1])}",
                       ((tray.OPEN, t("Open")), (tray.COMPACT, t("Compact view")), (tray.SETTINGS, t("Settings")), ("", ""), (tray.QUIT, t("Quit"))))

    def _tray_event(self, event: str) -> None:
        if event == tray.READY:
            self.to_tray_if_minimized()                       # "start minimized": the window may go now that there is a way back
        elif event == tray.LOST:
            self._back_to_taskbar()
        elif event == tray.OPEN:
            self.show_in_front()
        elif event == tray.QUIT:
            self.root.after(0, self.close)
        elif self._dialog_is_open():                          # the question on screen comes first
            self.show_in_front()
        elif event == tray.COMPACT:
            if self._state.in_tray != "compact" and not self.compact.visible:
                self.enter_compact()
            self.show_in_front()
        elif event == tray.SETTINGS:
            if self._state.in_tray == "compact" or self.compact.visible:
                self.leave_compact()                          # a dialog belongs to the main window and is as invisible as that
            self.show_in_front()
            # not from here: the dialog waits for its own end, and the queue must go on meanwhile
            self.root.after(50, lambda: None if self._dialog_is_open() else self.open_settings())

    def _dialog_is_open(self) -> bool:
        return bool(self.root.tk.eval("grab current"))

    def _minimized_soon(self) -> None:
        self.root.after_idle(self.to_tray_if_minimized)                  # once Tk has finished with it

    def to_tray_if_minimized(self) -> None:
        """The main window or the compact view is a button in the taskbar now: with the setting on it moves to the icon — only
        while that icon is really there."""
        from client.config import minimize_to_tray

        if self.tray is None or not self.tray.present or not minimize_to_tray():
            return
        if self.compact.minimized:
            self.compact.hide()
            self._state.in_tray = "compact"
        elif self.root.state() == "iconic":
            self.root.withdraw()
            self._state.in_tray = "main"

    def _back_to_taskbar(self) -> None:
        """The icon is gone and could not be made again: a window that only it could open comes back, without taking the focus."""
        hidden, self._state.in_tray = self._state.in_tray, ""
        if hidden == "compact":
            self.compact.show()
        elif hidden:
            self.root.iconify()

    def _show_main(self) -> None:
        self._state.in_tray = ""
        if self.root.state() != "normal":
            self.root.deiconify()
        if self._maximized and self.root.state() != "zoomed":
            self.root.state("zoomed")

    # ------------------------------------------------------------------ settings and the compact view

    def set_prefers_browser(self, prefers_browser: bool) -> None:
        """The choice "open the analysis in my browser" (only with the analysis app edition)."""
        if self._analysis_choice is not None:
            self.browser_var.set(bool(prefers_browser))
            self._analysis_choice[1](bool(prefers_browser))

    def open_settings(self, tab: str = "") -> None:
        from client.gui.settings_dialog import open_settings

        open_settings(self, tab)

    def open_strategy(self) -> None:
        """One window, not modal: it may stay open beside the game."""
        from client.gui.strategy_window import open_strategy

        if self._strategy_window is not None and self._strategy_window.alive():
            self._strategy_window.window.lift()
        else:
            self._strategy_window = open_strategy(self, self.strategy)

    def enter_compact(self) -> None:
        self._save_window()
        self._state.in_tray = ""
        self.root.withdraw()
        self.compact.show()

    def leave_compact(self) -> None:
        self.compact.hide()
        self._show_main()
        self.root.lift()

    def set_theme(self, mode: str) -> None:
        """"auto", "dark" or "light" — at once and for the next start."""
        self.theme.use(mode, save=True)

    def set_language(self, setting: str) -> None:
        """"auto", "en" or "de" — at once and for the next start."""
        i18n.save_language(setting)
        i18n.use_language(setting)
        self.rebuild()
        self._set_window_size(self.root.winfo_width(), self.root.winfo_height())

    def _follow_windows(self) -> None:
        try:
            self.theme.refresh()
        finally:
            self.root.after(FOLLOW_WINDOWS_MS, self._follow_windows)

    def _on_configure(self, event) -> None:
        if event.widget is not self.root:
            return
        self._remember_maximized()
        if event.height != self._own_height:
            self._own_height = event.height
            self._with_activity = event.height >= self._heights()[1]
        self._fit_activity_soon()
        self._save_window_soon()
        if self._dpi_timer is None and windows.is_windows():        # it may be on a screen with another scaling now
            self._dpi_timer = self.root.after(250, self._check_scaling)

    def _remember_maximized(self) -> None:
        state = self.root.state()
        if state in ("normal", "zoomed"):
            self._maximized = state == "zoomed"               # Tk forgets it once the window was hidden

    def _check_scaling(self) -> None:
        self._dpi_timer = None
        if windows.mouse_button_is_down():          # not while it is dragged across the edge of two screens
            self._dpi_timer = self.root.after(250, self._check_scaling)
            return
        dpi = windows.dpi_of(self.root)
        if dpi is None or self.root.state() != "normal":
            return
        before = self.theme.scale
        width, height = self.root.winfo_width(), self.root.winfo_height()
        if self.theme.rescale(dpi / windows.BASE_DPI):
            factor = self.theme.scale / before
            self.rebuild()
            x, y = self.root.winfo_x() + round(width * (1 - factor) / 2), self.root.winfo_y()
            self._set_window_size(round(width * factor), round(height * factor))
            self.root.geometry(f"+{x}+{y}")         # around its middle, so that it stays on this screen

    def rescale_for_compact(self, scale: float) -> bool:
        """V1.0.7: the compact view is on a screen with another scaling. Everything is drawn anew for that one; the hidden main
        window's size goes along, so that it is as large as before when it comes back. True when something changed."""
        before = self.theme.scale
        width, height = self.root.winfo_width(), self.root.winfo_height()
        if not self.theme.rescale(scale):
            return False
        factor = self.theme.scale / before
        self.rebuild()
        self._set_window_size(round(width * factor), round(height * factor))
        return True

    # ------------------------------------------------------------------ news from the threads

    def push(self, update: StatusUpdate) -> None:
        """Thread-safe: call this from the telemetry/uploader threads."""
        self._queue.put(update)

    def request_show(self) -> None:
        """Thread-safe: somebody started Garage16 a second time — this window comes to the front (V1.0.7)."""
        self._queue.put(_SHOW)

    def show_in_front(self) -> None:
        """Out of the taskbar and in front of the other windows. Windows may refuse the focus while another program
        has it (the game): the button in the taskbar then flashes."""
        if self._state.in_tray == "compact" or self.compact.visible:
            self._state.in_tray = ""
            if not self.compact.visible or self.compact.minimized:
                self.compact.show()
            window = self.compact.window
        else:
            self._show_main()
            window = self.root
        window.lift()
        window.focus_force()
        if not windows.bring_to_front(window):
            windows.flash_taskbar(window)

    def _poll_queue(self) -> None:
        try:
            while True:
                update = self._queue.get_nowait()
                if update is _SHOW:
                    self.show_in_front()
                    continue
                if isinstance(update, _TrayEvent):
                    self._tray_event(update.name)
                    continue
                try:
                    self._apply(update)
                except Exception:  # noqa: BLE001 — one odd update must not stop the window for good
                    logger.exception("Update not shown")
        except queue.Empty:
            pass
        self._check_lmu_help()
        self.root.after(POLL_MS, self._poll_queue)

    def _apply(self, update: StatusUpdate) -> None:
        state = self._state
        if update.last_lap_id is not None and self._on_open_analysis is not None:
            state.last_lap_id = update.last_lap_id
            self._draw_actions()
        hints_changed = False
        if update.notice is not None or update.notice_url is not None:
            if update.notice is not None:
                state.notice = update.notice
            if update.notice_url is not None:
                state.notice_url = update.notice_url if is_safe_download_url(update.notice_url) else ""
            hints_changed = True
        if update.notices is not None:
            state.notices[update.notice_group] = tuple(update.notices)
            hints_changed = True
        if should_update_telemetry_fields(update):
            state.live = update
            self._lmu_waiting(update.lmu)
            self._draw_now()
            hints_changed = True
        key = update.upload_key
        step = update.upload_state
        if key is not None and key in state.verdicts and step in (UPLOAD_WAITING, UPLOAD_RUNNING):
            step = UPLOAD_DONE         # the news "uploaded" came before the lap's own message: it stays uploaded
        if should_update_last_lap(update):
            state.lap = update.lap or LapResult(lap_time=update.last_lap_time, is_valid=update.last_lap_valid is not False)
            if state.lap.key:
                state.laps[state.lap.key] = state.lap
                while len(state.laps) > LAPS_REMEMBERED:
                    state.laps.pop(next(iter(state.laps)))
            state.upload = self._step(state.lap.key, UPLOAD_DONE) if state.lap.key in state.verdicts else None
            self._draw_last_lap()
            if update.lap is not None and update.log_kind == "lap":
                self._add_lap_line(update.lap, self._step(update.lap.key, UPLOAD_DONE) if update.lap.key in state.verdicts else UPLOAD_WAITING)
        if key is not None:
            if update.server_lap_id is not None:
                state.lap_ids[key] = update.server_lap_id
            if (update.in_review or update.not_scored) and step == UPLOAD_DONE:
                state.reviews.setdefault(key, REVIEW_OPEN if update.in_review else REVIEW_NOT_SCORED)
                while len(state.reviews) > LAPS_REMEMBERED:
                    state.reviews.pop(next(iter(state.reviews)))
            if step is not None:
                self.log_box.set_state(key, self._step(key, step))
            if step == UPLOAD_DONE and update.upload_state == UPLOAD_DONE and key not in state.verdicts:
                state.verdicts[key] = ServerVerdict(update.server_valid, update.personal_best, update.garage16_best)
                while len(state.verdicts) > LAPS_REMEMBERED:
                    state.verdicts.pop(next(iter(state.verdicts)))
            if state.lap is not None and key == state.lap.key and step is not None:
                state.upload = self._step(key, step)
                self._draw_upload()
                self.compact.refresh()
            if step == UPLOAD_DONE and self._announce_best(key):
                hints_changed = True
        if should_update_last_lap(update) and state.lap.key in state.verdicts and self._announce_best(state.lap.key):
            hints_changed = True       # the lap came after the news of its upload
        if update.reviewed:
            self._show_decisions(update.reviewed)
        if update.best is not None and self._show_best(*update.best):
            hints_changed = True
        if update.records and record_level() == RECORDS_ALL:
            self.record_popup.show_others(update.records, update.records_total)
        if key is not None or should_update_last_lap(update):
            self._draw_actions()
        if update.server is not None:
            state.server = update.server
            self._draw_server()
        if update.log_line and not (update.lap is not None and update.log_kind == "lap"):
            self.log_box.add(t(update.log_line, *update.log_args), update.log_kind, update.log_key)
        if hints_changed:
            self._draw_hints()

    # ------------------------------------------------------------------ hints (banners)

    def _lmu_waiting(self, lmu: str) -> None:
        """Keeps the time since LMU is not found; the hint appears after LMU_HELP_AFTER_S."""
        state = self._state
        if lmu in (LMU_WAITING, LMU_NO_DATA):
            if state.waiting_since is None:
                state.waiting_since = time.monotonic()
        else:
            state.waiting_since = None
            state.lmu_help_closed = state.lmu_help_drawn = False

    def _check_lmu_help(self) -> None:
        state = self._state
        if state.waiting_since is not None and not state.lmu_help_closed and not state.lmu_help_drawn \
                and time.monotonic() - state.waiting_since >= LMU_HELP_AFTER_S:
            state.lmu_help_drawn = True
            self._draw_hints()

    def _lmu_help_notice(self) -> Optional[Notice]:
        state = self._state
        if state.waiting_since is None or state.lmu_help_closed or time.monotonic() - state.waiting_since < LMU_HELP_AFTER_S:
            return None
        url = self._setup_url() if self._setup_url is not None else None
        return Notice("lmu_help", LMU_HELP_NO_DATA if state.live.lmu == LMU_NO_DATA else LMU_HELP_WAITING,
                      action="setup" if url else "", url=url or "", closable=True)

    def _step(self, key: str, step: str) -> str:
        """What the window says about the upload of a lap: "uploaded" gives way to where its review stands (V1.0.8)."""
        return self._state.reviews.get(key, step) if step == UPLOAD_DONE else step

    def _show_decisions(self, reviewed) -> None:
        """V1.0.8: an admin decided about laps this window still shows — their lines and the card "Last lap" follow."""
        state, keys = self._state, {}
        for key, lap_id in state.lap_ids.items():
            if not key.startswith(("review-", "record-")):   # those are lines about a decision or a record, not laps
                keys[lap_id] = key
        for lap_id, approved in reviewed:
            key = keys.get(lap_id)
            if key is None:
                continue
            state.reviews[key] = REVIEW_APPROVED if approved else REVIEW_REFUSED
            self.log_box.set_state(key, state.reviews[key])
            if state.lap is not None and key == state.lap.key:
                state.upload = state.reviews[key]
                self._draw_upload()
                self.compact.refresh()

    def _announce_best(self, key: str) -> bool:
        """The hint for an uploaded lap that is a best — once the window knows both the lap and what the server said
        about it, in whatever order that news came (best_hint() decides). At most ONE hint is shown: of several laps
        that got their answer together the better one (it names its lap number); every one gets its line in the list.
        Returns True when the hints on screen changed."""
        state = self._state
        lap, verdict = state.laps.get(key), state.verdicts.get(key)
        if key in state.judged or lap is None or verdict is None:
            return False
        state.judged.add(key)
        if len(state.judged) > 4 * LAPS_REMEMBERED:
            state.judged &= set(state.laps) | set(state.verdicts)
        earned = best_hint(lap, verdict)
        if earned is None:
            return False
        notice, rank = earned
        self.log_box.add(t(notice.text, *notice.args), "best", lap.key)
        return self._show_best(notice, rank, state.lap_ids.get(key))

    def _show_best(self, notice: Notice, rank, lap_id: Optional[int] = None) -> bool:
        state = self._state
        if state.best is not None and state.best_rank is not None and rank <= state.best_rank:
            return False                       # the hint on screen is for a better lap
        state.best, state.best_rank = notice, rank
        if notice.record is not None and record_level() != RECORDS_OFF:
            self.record_popup.show_own(notice.record if lap_id is None else replace(notice.record, lap_id=lap_id))
        if self._best_timer is not None:
            self.root.after_cancel(self._best_timer)
        self._best_timer = self.root.after(BEST_HINT_S * 1000, self._clear_best)
        return True

    def _clear_best(self) -> None:
        self._best_timer = None
        self._state.best = None
        self._draw_hints()

    def _all_notices(self) -> List[Notice]:
        state = self._state
        groups = list(state.notices.values())
        if state.notice:
            groups.append((Notice("notice", state.notice, action="download" if state.notice_url else "", url=state.notice_url),))
        app_hints = [n for n in (self._lmu_help_notice(), state.best) if n is not None]
        groups.append(tuple(app_hints))
        return ordered_notices(groups)

    def _draw_hints(self) -> None:
        everything = self._all_notices()
        if everything != self._hints_seen:                  # other hints than before: all of them are tried again
            self._hints_seen, self._hint_limit = everything, MAX_BANNERS
        if everything and self._hint_limit == 0:            # not even one fits: one slim line, the hints themselves in a window
            for index, banner in enumerate(self.banners):
                banner.notice_id = ""
                if index:
                    banner.hide()
            self.banners[0].show(tp("{0} notice needs your attention", "{0} notices need your attention", len(everything)), everything[0].level,
                                 t("Show notices"), self._show_all_hints)
            self.more_hints.pack_forget()
            self._make_room_soon()
            return
        shown = everything[:self._hint_limit]
        for index, banner in enumerate(self.banners):
            if index >= len(shown):
                banner.notice_id = ""
                banner.hide()
                continue
            notice = shown[index]
            banner.notice_id = notice.id
            label = t(NOTICE_BUTTONS[notice.action]) if notice.action in NOTICE_BUTTONS else ""
            banner.show(t(notice.text, *notice.args), notice.level, label, self._notice_action(notice), closable=notice.closable,
                        on_close=self._notice_closed(notice), **self._notice_news(notice))
        self.more_hints.pack_forget()
        if len(everything) > len(shown):                    # the rest is one click away
            self.more_hints.configure(text=tp("+{0} more notice", "+{0} more notices", len(everything) - len(shown)))
            self.more_hints.pack(anchor="e", pady=(0, self.theme.px(8)))
        self._make_room_soon()

    def _show_all_hints(self) -> None:
        """All hints in a window of their own (it scrolls where the screen is low)."""
        dialog = Dialog(self.root, t("Notices"))
        px = dialog.theme.px
        ttk.Frame(dialog.body, width=px(480), height=1).pack()
        for notice in self._all_notices():
            banner = Banner(dialog.body, place=lambda b: b.pack(fill="x", pady=(0, px(12))))
            action = self._notice_action(notice)
            label = t(NOTICE_BUTTONS[notice.action]) if notice.action in NOTICE_BUTTONS else ""
            banner.show(t(notice.text, *notice.args), notice.level, label, (lambda a=action: (dialog.close(), a())) if action else None,
                        closable=notice.closable, on_close=self._notice_closed(notice), **self._notice_news(notice))
        dialog.add_button(t("Close"), dialog.close, primary=True)
        dialog.run()

    def _notice_action(self, notice: Notice) -> Optional[Callable[[], None]]:
        if notice.action == "reconnect":
            return self._on_reconnect
        if notice.action == "log":
            return self._open_log_file
        if notice.action in ("download", "setup", "storage"):
            # Re-validated at click time, not just when it was received: plain http(s) only
            return lambda: self._open_url(notice.url)
        return None

    def _notice_news(self, notice: Notice) -> dict:
        """V1.1: the link "What's new" of an update hint, as Banner.show takes it."""
        if not notice.news_url:
            return {}
        return {"more": t("What's new"), "on_more": lambda: self._open_url(notice.news_url)}

    def _notice_closed(self, notice: Notice) -> Callable[[], None]:
        def closed() -> None:
            if notice.id == "lmu_help":
                self._state.lmu_help_closed = True
            elif notice.id == "best":
                self._state.best = None
            elif notice.id == "save_failed":
                self._state.notices.pop("save", None)
            self._draw_hints()
        return closed

    # ------------------------------------------------------------------ the activity list

    def _add_lap_line(self, lap: LapResult, upload_state: str = UPLOAD_WAITING) -> None:
        text = t("Lap {0}", lap.lap_number) if lap.lap_number is not None else t("Lap")
        text += " · " + format_time(lap.lap_time)
        if lap.measured:
            text += " (" + t("measured, not from LMU") + ")"
        if not lap.is_valid:
            reason = invalid_reason(lap.reasons)
            text += " · " + t("Invalid") + (f" – {reason}" if reason else "")
        kind = "lap_best" if lap.is_new_best else "lap" if lap.is_valid else "lap_invalid"
        self.log_box.add(text, kind, lap.key or None, state=upload_state)

    def _open_feed_key(self, key: str) -> None:
        """A lap line was chosen: its analysis, once the server has the lap."""
        lap_id = self._state.lap_ids.get(key)
        if lap_id is None or self._on_open_analysis is None:
            self._say_in_feed(t("This lap is not uploaded yet — its analysis opens once it is.") if lap_id is None else "")
            return
        self._on_open_analysis(lap_id)

    def _say_in_feed(self, text: str) -> None:
        if self._feed_hint_timer is not None:
            self.root.after_cancel(self._feed_hint_timer)
        self.feed_hint.configure(text=text)
        self.feed_hint.pack(fill="x", pady=(self.theme.px(4), 0))
        self._feed_hint_timer = self.root.after(FEED_HINT_S * 1000, self._clear_feed_hint)

    def _clear_feed_hint(self) -> None:
        self._feed_hint_timer = None
        if self.feed_hint.winfo_exists():
            self.feed_hint.pack_forget()

    def _open_log_file(self) -> None:
        from client.config import log_file_path
        from client.opener import open_path

        path = log_file_path()
        if not open_path(path if path.exists() else path.parent):
            self._say_in_feed(t("The log file could not be opened: {0}", str(path)))

    # ------------------------------------------------------------------ drawing from the state

    def _draw_everything(self) -> None:
        self._draw_hints()
        self._draw_now()
        self._draw_last_lap()
        self._draw_server()
        self._draw_actions()
        self.log_box.restore(self._state.log)
        self.compact.refresh()

    def _draw_now(self) -> None:
        live = self._state.live
        lamp, text, tooltip = LMU_STATES[live.lmu]
        self.lmu_led.set(lamp, t(text), t(tooltip))
        self.compact.refresh()
        self._draw_tray()
        if live.lmu != LMU_DRIVING:
            self._now_hint.configure(text=t(LMU_HINTS[live.lmu]))
            self._now_empty.lift()
            return
        self.track_label.set(short_track_name(live.track_name) or "—", hint=live.track_name)
        model = live.car_model or live.car_name
        self.car_label.set(model or "—", hint=live.car_name if live.car_name != model else "")
        self.session_label.configure(text=session_label(live.session_type) or "—")
        self.lap_label.configure(text=str(live.lap_number))
        self._now_full.lift()

    def _draw_last_lap(self) -> None:
        lap = self._state.lap
        if lap is None:
            # The empty card already shows what will be where, so nothing jumps when the first lap arrives
            self.verdict.set("")
            self.time_label.configure(text="–:––.–––")
            self.time_label.state(["!selected", "invalid"])
            self.gap_label.configure(text="")
            self.gap_text.configure(text="")
            self.sectors.set((None, None, None), counts=False)
            self.upload_label.set(t("Your first finished lap appears here with its sectors."))
            self.compact.refresh()
            return
        if lap.is_valid:
            self.verdict.set(t("Valid"), "check", "valid", role="Valid")
        else:
            reason = invalid_reason(lap.reasons)
            self.verdict.set(t("Invalid") + (f" – {reason}" if reason else ""), "cross", "signal_text", role="Invalid")
        self.time_label.configure(text=format_time(lap.lap_time))
        self.time_label.state(["selected" if lap.is_new_best else "!selected", "!invalid" if lap.is_valid else "invalid"])
        self.gap_label.configure(text="" if lap.measured else format_gap(lap.delta))
        self.gap_label.state(["selected" if lap.is_new_best else "!selected", "!invalid" if lap.is_valid else "invalid"])
        self.gap_text.configure(text=t("measured, not from LMU") if lap.measured else "" if lap.delta is None else t("faster than your best lap so far") if lap.is_new_best else t("to your best lap"))
        self.sectors.set(lap.sectors, lap.sector_deltas, counts=lap.is_valid)
        self._draw_upload()
        self.compact.refresh()

    def _gap_hint(self) -> str:
        lap = self._state.lap
        if lap is not None and lap.measured:
            return t("LMU gave no time for this lap. Garage16 measured it from the recording, finish line to finish line. It never counts.")
        if lap is None or lap.best_time is None:
            return ""
        best = format_time(lap.best_time)
        if lap.is_new_best:
            return t("Your fastest valid lap before this one, recorded on this PC on this track with this car: {0}", best)
        return t("Your fastest valid lap recorded on this PC on this track with this car: {0}", best)

    def _draw_upload(self) -> None:
        lap, known = self._state.lap, UPLOAD_STATES.get(self._state.upload or "")
        parts = [t("Lap {0}", lap.lap_number)] if lap is not None and lap.lap_number is not None else []
        if known is None:
            self.upload_label.set(" · ".join(parts))
            return
        icon, color, text = known
        self.upload_label.set(" · ".join(parts + [t(text)]), icon, color)

    def _draw_server(self) -> None:
        lamp, text, _ = SERVER_STATES[self._state.server.state]
        self.server_led.set(lamp, t(text), self._state.server.tooltip())
        self._draw_queue()
        self.compact.refresh()
        self._draw_tray()

    def _draw_queue(self) -> None:
        server = self._state.server
        text, reason, can_try = queue_line(server)
        self.queue_label.set(text, "clock" if server.waiting else "check" if server.waiting == 0 else None, "muted" if server.waiting else "valid")
        self.queue_reason.configure(text=reason)
        self.try_now_button.configure(state="normal" if can_try else "disabled")

    def _queue_hint(self) -> str:
        held = self._state.server.held_back
        if not held:
            return ""
        return tp("{0} lap without a lap time from LMU waits until the server runs version 1.1. Other laps are not held up.",
                  "{0} laps without a lap time from LMU wait until the server runs version 1.1. Other laps are not held up.", held)

    def _try_now(self) -> None:
        if self._on_try_now is not None:
            self.try_now_button.configure(state="disabled")          # until the uploader says what came of it
            self._on_try_now()

    def _draw_actions(self) -> None:
        if self._on_open_analysis is not None:
            self.last_lap_button.configure(state="normal" if self._last_lap_target() is not None else "disabled")

    # ------------------------------------------------------------------ clicks

    def _open_url(self, url: str) -> None:
        if is_safe_download_url(url):
            webbrowser.open(url)

    def _shown_lap_is_open(self) -> bool:
        lap = self._state.lap
        return lap is not None and bool(lap.key) and lap.key in self._state.lap_ids and self._on_open_analysis is not None

    def _open_shown_lap(self) -> None:
        if self._shown_lap_is_open():
            self._on_open_analysis(self._state.lap_ids[self._state.lap.key])

    def _last_lap_target(self) -> Optional[int]:
        """The server's id of the lap the button "Analyse last lap" opens: exactly the lap the card shows — None while the
        server does not have it yet. Only where no lap is shown at all (just started) the newest uploaded one stands in."""
        state = self._state
        if state.lap is not None and state.lap.key:
            return state.lap_ids.get(state.lap.key)
        return state.last_lap_id

    def _open_last_lap(self) -> None:
        target = self._last_lap_target()
        if self._on_open_analysis is not None and target is not None:
            self._on_open_analysis(target)

    def run(self) -> None:
        self.root.mainloop()


def run_in_background(target, *args, **kwargs) -> threading.Thread:
    thread = threading.Thread(target=target, args=args, kwargs=kwargs, daemon=True)
    thread.start()
    return thread
