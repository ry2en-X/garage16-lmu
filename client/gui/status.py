"""
status.py — StatusUpdate and its pure helper logic, with no GUI
dependency: what the background threads tell the window, and how the window words it.

Split out from app.py so this logic is testable without importing
tkinter (unavailable in some environments, e.g. this project's Linux dev
sandbox — see tests/client/test_gui_last_lap.py). Mirrors the same pattern
already used for client/logging_config.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from client.i18n import N_, t, tp

# --- LMU (the first LED): (lamp, text, tooltip)
LMU_STARTING, LMU_WAITING, LMU_MENU, LMU_DRIVING, LMU_ERROR = "starting", "waiting", "menu", "driving", "error"
LMU_NO_DATA = "no_data"        # V1.0.6 WP-8: LMU runs, but its shared memory is not there
LMU_STILL = "still"            # V1.0.7: its shared memory is there, but nothing in it changes (paused, or closed)
LMU_STATES = {
    LMU_STARTING: ("off", N_("Starting"), N_("Garage16 is starting.")),
    LMU_WAITING: ("busy", N_("Waiting for LMU"), N_("LMU has not been found yet. Garage16 connects by itself as soon as it is there.")),
    LMU_MENU: ("on", N_("Connected"), N_("LMU is running. Recording starts as soon as you are in the car.")),
    LMU_DRIVING: ("on", N_("Connected"), N_("LMU is running. Your laps are being recorded.")),
    LMU_ERROR: ("error", N_("Read error"), N_("Garage16 could not read the data from LMU. It tries again every 5 seconds.")),
    LMU_NO_DATA: ("busy", N_("No data from LMU"), N_("LMU is running, but Garage16 does not find its shared memory. It looks again every 5 seconds.")),
    LMU_STILL: ("busy", N_("No new data"), N_("LMU is not sending new data at the moment: the game is paused, or it was closed.")),
}
# What the "Now" card says while there is no car to show
LMU_HINTS = {
    LMU_STARTING: N_("Garage16 is starting."),
    LMU_WAITING: N_("Garage16 has not found Le Mans Ultimate yet. Start the game if it is not running — recording begins by itself as soon as you drive."),
    LMU_MENU: N_("LMU is running. Recording begins as soon as you are in the car."),
    LMU_ERROR: N_("Garage16 could not read the data from LMU. It tries again every 5 seconds."),
    LMU_NO_DATA: N_("LMU is running, but Garage16 does not find its shared memory (the interface LMU uses to hand out live data). It appears once a session is loaded; "
                    "if it never does, shared memory may be switched off in LMU."),
    LMU_STILL: N_("LMU is not sending new data at the moment: the game is paused, or it was closed. Recording goes on by itself as soon as data arrives."),
}

# --- the server (the second LED): (lamp, text, first part of the tooltip)
SERVER_CONNECTING, SERVER_ONLINE, SERVER_UPLOADING = "connecting", "online", "uploading"
SERVER_OFFLINE, SERVER_LOGIN, SERVER_UPDATE = "offline", "login", "update"
SERVER_STATES = {
    SERVER_CONNECTING: ("busy", N_("Connecting"), N_("Asking the server")),
    SERVER_ONLINE: ("on", N_("Connected"), N_("Server reachable")),
    SERVER_UPLOADING: ("busy", N_("Uploading"), N_("Uploading a lap")),
    SERVER_OFFLINE: ("error", N_("Not reachable"), N_("Server not reachable")),
    SERVER_LOGIN: ("error", N_("Sign-in rejected"), N_("The server rejected your sign-in")),
    SERVER_UPDATE: ("error", N_("Update needed"), N_("The server needs a newer Garage16")),
}

# --- the upload of the lap in the "Last lap" card: (icon, colour, text)
UPLOAD_WAITING, UPLOAD_RUNNING, UPLOAD_DONE, UPLOAD_REJECTED = "waiting", "uploading", "uploaded", "rejected"
UPLOAD_HELD = "held"           # V1.1: a lap with a measured time, kept until the server runs 1.1 (client/uploader/uploader.py)
# V1.0.8: an uploaded lap that an admin looks at, and what the admin said (the window keeps these per lap, app.py _step)
REVIEW_OPEN, REVIEW_APPROVED, REVIEW_REFUSED = "review", "approved", "refused"
REVIEW_NOT_SCORED = "not_scored"       # V1.1: left the track and no best, so it does not count and nobody has to look
UPLOAD_STATES = {
    UPLOAD_WAITING: ("clock", "muted", N_("Waiting to upload")),
    UPLOAD_HELD: ("clock", "muted", N_("Waits until the server runs version 1.1")),
    UPLOAD_RUNNING: ("up", "gold", N_("Uploading…")),
    UPLOAD_DONE: ("check", "valid", N_("Uploaded")),
    UPLOAD_REJECTED: ("cross", "signal_text", N_("Not accepted by the server")),
    REVIEW_OPEN: ("clock", "gold", N_("Uploaded, under review")),
    REVIEW_NOT_SCORED: ("check", "muted", N_("Uploaded, not scored: left the track")),
    REVIEW_APPROVED: ("check", "valid", N_("Approved")),
    REVIEW_REFUSED: ("cross", "signal_text", N_("Not approved")),
}

# Why LMU or Garage16 does not count a lap — the codes of client/telemetry/lap_verdict.py INVALIDATING,
# the most telling one first. Same words as the website (web/js/core/findings.js).
INVALID_REASONS = (
    ("game_invalidated", N_("LMU invalidated the lap")),
    ("pit_lane", N_("Pit lane during the lap")),
    ("game_time_not_counted", N_("LMU does not count the lap time")),
    ("game_lap_not_counted", N_("LMU does not count the lap")),
    ("no_lap_time", N_("LMU gave no lap time")),
)


# --- hints across the top of the window (banners), most important first. Id = Notice.id.
NOTICE_ORDER = ("update_required", "login", "blocked", "save_failed", "disk_low", "moved", "update_available", "offline", "twice", "lmu_help", "best")
NOTICE_KINDS = {"update_required": "error", "login": "error", "blocked": "warning", "save_failed": "error", "disk_low": "warning", "moved": "warning", "update_available": "info", "offline": "warning",
                "twice": "warning", "lmu_help": "info", "best": "best"}
MAX_BANNERS = 3


# --- V1.0.9: a record for the small window in the corner of the screen (client/gui/record_popup.py)
RECORD_GARAGE16, RECORD_PERSONAL, RECORD_THIS_PC = "garage16", "personal", "this_pc"
RECORD_TITLES = {RECORD_GARAGE16: N_("New Garage16 Best"), RECORD_PERSONAL: N_("New personal best"), RECORD_THIS_PC: N_("Fastest lap on this PC")}


@dataclass(frozen=True)
class Record:
    kind: str                            # a RECORD_TITLES entry
    lap_time: float
    track: str = ""                      # as LMU names it
    car: str = ""
    lap_id: Optional[int] = None         # the server's id: a click opens the lap
    driver: str = ""                     # "" = the driver himself
    gain: Optional[float] = None         # seconds faster than the record before


@dataclass(frozen=True)
class Notice:
    """One hint for the window. `text` is an English source text (N_) with {0} … placeholders for `args`:
    the window words it at the moment it draws, so a language switch reaches it. `action`: what its button
    does — "download" (opens `url`), "reconnect", "setup" and "storage" (open `url`), "" (no button)."""
    id: str
    text: str
    args: Tuple = ()
    action: str = ""
    url: str = ""
    kind: str = ""                       # "" = NOTICE_KINDS[id]; else info|warning|error|good|best
    closable: bool = False
    record: Optional[Record] = None      # V1.0.9: the hint "best" as numbers, for the record window
    news_url: str = ""                   # V1.1: a second link, "What's new" (the update hints)

    @property
    def level(self) -> str:
        return self.kind or NOTICE_KINDS.get(self.id, "warning")

    @property
    def rank(self) -> int:
        return NOTICE_ORDER.index(self.id) if self.id in NOTICE_ORDER else len(NOTICE_ORDER) - 3     # unknown ones: before "twice"


# V1.0.6 WP-11d: the hint for a best lap. Always names the lap, so that it is clear which one is meant when several laps
# were waiting for their upload. Pairs: with the lap number / without it (a lap that does not know its number).
BEST_HINT_TEXTS = {
    "garage16": (N_("Lap {0}: new Garage16 best {1}!"), N_("New Garage16 best: {0}!")),
    "personal": (N_("Lap {0}: new personal best {1}!"), N_("New personal best: {0}!")),
    "personal_gap": (N_("Lap {0}: new personal best {1} — {2} faster than your best before."),
                     N_("New personal best: {0} — {1} faster than your best before.")),
    # an older server does not say whether a lap is a best — the window can only compare with this PC's own laps
    "this_pc": (N_("Lap {0}: fastest lap on this PC: {1} — {2} faster than before."),
                N_("Fastest lap on this PC: {0} — {1} faster than before.")),
}


@dataclass(frozen=True)
class ServerVerdict:
    """What the server said about one uploaded lap. None = it does not say (a server before 1.0.6)."""
    server_valid: Optional[bool] = None
    personal_best: Optional[bool] = None
    garage16_best: Optional[bool] = None


def best_hint(lap: Optional["LapResult"], verdict: ServerVerdict) -> Optional[Tuple[Notice, Tuple[int, float]]]:
    """The hint a finished, uploaded lap earns — or None — with its rank (a Garage16 best beats a personal best; then the
    faster lap wins), so that of several laps only the best one is told.

    A server that sends is_valid goes by what it says alone: a best is announced only for a lap it counts, and only when
    it says so. An older server says nothing like that; then only the comparison with this PC's laps remains, and the
    hint says exactly that. Never for a lap the client itself found invalid."""
    if lap is None or not lap.is_valid:
        return None
    if verdict.server_valid is False:
        return None
    gap = f"{abs(lap.delta):.3f} s" if lap.is_new_best else ""
    if verdict.garage16_best is True:
        kind, values, rank = "garage16", (), 1
    elif verdict.server_valid is not None or verdict.personal_best is not None:
        if verdict.personal_best is not True:
            return None
        kind, values, rank = ("personal_gap", (gap,), 0) if gap else ("personal", (), 0)
    elif lap.is_new_best:
        kind, values, rank = "this_pc", (gap,), 0
    else:
        return None
    with_number, without_number = BEST_HINT_TEXTS[kind]
    time_text = format_time(lap.lap_time)
    record = Record({"garage16": RECORD_GARAGE16, "this_pc": RECORD_THIS_PC}.get(kind, RECORD_PERSONAL), lap.lap_time, lap.track, lap.car,
                    gain=abs(lap.delta) if gap and kind != "garage16" else None)       # the gap is the one to the driver's own best
    if lap.lap_number is not None:
        notice = Notice("best", with_number, (lap.lap_number, time_text, *values), kind="best", closable=True, record=record)
    else:
        notice = Notice("best", without_number, (time_text, *values), kind="best", closable=True, record=record)
    return notice, (rank, -lap.lap_time)


def ordered_notices(groups) -> list:
    """Every hint of every group, the most important first, at most MAX_BANNERS. A later group does not
    replace an earlier one with the same id: the first one found stays (ids are unique per source)."""
    seen, found = set(), []
    for group in groups:
        for notice in group:
            if notice.id not in seen:
                seen.add(notice.id)
                found.append(notice)
    return sorted(found, key=lambda n: n.rank)[:MAX_BANNERS]


@dataclass(frozen=True)
class ServerStatus:
    """What is known about the server. None = not measured (and then not shown)."""
    state: str = SERVER_CONNECTING
    latency_ms: Optional[int] = None     # how long the last health request took
    waiting: Optional[int] = None        # laps recorded here that the server does not have yet
    checked_at: Optional[str] = None     # "19:42", when that request was made
    held_back: int = 0                   # V1.1: how many of the waiting laps need a server from 1.1.0 on (measured lap time)
    busy: bool = False                   # V1.1: the server answered "try later"
    blocked: str = ""                    # V1.2.1: why the server takes no laps at the moment, a BLOCKED_REASONS key
    in_review: int = 0                   # V1.0.7: uploaded laps that wait for an admin's decision

    def tooltip(self) -> str:
        parts = [t(SERVER_STATES[self.state][2])]
        if self.latency_ms is not None and self.state not in (SERVER_OFFLINE, SERVER_CONNECTING):
            parts.append(f"{self.latency_ms} ms")
        if self.waiting is not None:
            parts.append(tp("{0} lap waiting", "{0} laps waiting", self.waiting))
        if self.in_review:
            parts.append(tp("{0} lap under review", "{0} laps under review", self.in_review))
        text = " · ".join(parts)
        if self.checked_at and self.state != SERVER_CONNECTING:
            text += "\n" + t("Last checked at {0}", self.checked_at)
        return text


# V1.1: why the laps in the queue are not on the server yet, by SERVER_… state
WAITING_REASONS = {
    SERVER_CONNECTING: N_("asking the server"),
    SERVER_UPLOADING: N_("uploading"),
    SERVER_OFFLINE: N_("server not reachable"),
    SERVER_LOGIN: N_("sign-in rejected"),
    SERVER_UPDATE: N_("this Garage16 is too old"),
}


# V1.2.1: the server answers, but takes no laps from this driver (client/uploader/uploader.py BLOCKED_…): (beside the queue, hint)
BLOCKED_REASONS = {
    "quota": (N_("your storage on the server is full"),
              N_("Your storage on the server is full. New laps wait on this PC. Delete laps on the website under Account, Storage, then they are uploaded.")),
    "storage": (N_("the server is short of disk space"), N_("The server is short of disk space. Your laps wait on this PC and are uploaded later.")),
    "locked": (N_("your account is locked"), N_("Your Garage16 account is locked. Your laps stay on this PC. Please ask the admin.")),
    "refused": (N_("the server refuses uploads"), N_("The server refuses uploads at the moment. Your laps stay on this PC and are uploaded later.")),
}


def queue_line(server: ServerStatus) -> Tuple[str, str, bool]:
    """V1.1: the upload queue as (text, reason, may the driver press "Try now"). The text says how many laps wait."""
    if server.waiting is None:
        return t("Looking for laps to upload"), "", False
    if server.waiting <= 0:
        return t("All laps are uploaded"), "", False
    if server.state in WAITING_REASONS:
        reason = t(WAITING_REASONS[server.state])
    elif server.blocked in BLOCKED_REASONS:
        reason = t(BLOCKED_REASONS[server.blocked][0])
    elif server.busy:
        reason = t("server busy, next try soon")
    elif server.held_back >= server.waiting:
        reason = t("server needs version 1.1")
    else:
        reason = t("next upload in a moment")
    return tp("{0} lap waiting", "{0} laps waiting", server.waiting), reason, server.state not in (SERVER_CONNECTING, SERVER_UPLOADING)


def server_state_after_upload(checked: str, *, uploaded: int, unreachable: bool, auth_rejected: bool, update_required: bool) -> str:
    """The server LED after one round of uploads. `checked` is what the last health request said; what the
    uploads just met is newer and wins."""
    if unreachable:
        return SERVER_OFFLINE
    if auth_rejected:
        return SERVER_LOGIN
    if update_required:
        return SERVER_UPDATE
    return SERVER_ONLINE if uploaded else checked


@dataclass(frozen=True)
class LapResult:
    """A finished, saved lap for the "Last lap" card."""
    lap_time: float
    is_valid: bool
    key: str = ""                                                  # name of its JSON file, to match upload news
    lap_number: Optional[int] = None
    sectors: Tuple[Optional[float], ...] = (None, None, None)
    reasons: Tuple[str, ...] = ()
    best_time: Optional[float] = None                              # the driver's best before this lap
    delta: Optional[float] = None
    sector_deltas: Tuple[Optional[float], ...] = (None, None, None)
    track: str = ""                                                # V1.0.9: for the record window
    car: str = ""
    measured: bool = False                                         # V1.1: LMU gave no time, lap_time was measured by Garage16

    @property
    def is_new_best(self) -> bool:
        return self.is_valid and self.delta is not None and self.delta < 0


@dataclass
class StatusUpdate:
    connected: bool = False
    track_name: str = "—"
    car_name: str = "—"
    lap_number: int = 0
    last_lap_time: Optional[float] = None
    last_lap_valid: Optional[bool] = None
    log_line: Optional[str] = None
    # Log_only=True marks an update that carries ONLY a log line
    # and/or notice (everything from the uploader thread: server checks,
    # upload results). Before this, such updates went through _apply like
    # telemetry updates and — since every other field has a default —
    # silently reset the "Connected" indicator to Disconnected and
    # track/car/lap back to "—" each time the uploader logged anything.
    log_only: bool = False
    # A persistent, prominent banner at the top of the window (update
    # required, server unreachable, server moved) — unlike log_line it
    # doesn't scroll away. "" clears it; None leaves it untouched.
    notice: Optional[str] = None
    # Optional link shown as an 'Open download page' button under the
    # banner (only offered when it passes update_notice.is_safe_download_url).
    notice_url: Optional[str] = None
    # The server's id of the lap that was just uploaded — enables the
    # window's "Analyse last lap" button. None leaves it untouched.
    last_lap_id: Optional[int] = None
    # V1.0.6: which LMU_STATES entry applies. None: derived from `connected` (older callers).
    lmu_state: Optional[str] = None
    car_model: str = ""                     # "Ferrari 499P"; car_name is LMU's livery / team name
    session_type: Optional[int] = None
    # The whole finished lap (then last_lap_time / last_lap_valid are set too)
    lap: Optional[LapResult] = None
    # News about the upload of one lap: LapResult.key and a UPLOAD_STATES entry
    upload_key: Optional[str] = None
    upload_state: Optional[str] = None
    server: Optional[ServerStatus] = None
    # V1.0.6 WP-8. The complete set of hints of one source (group): it replaces what that group showed
    # before, () clears it. Groups: "check" (health request), "upload" (upload round), "app" (the window's own).
    notices: Optional[Tuple["Notice", ...]] = None
    notice_group: str = "check"
    # The kind of a line for the activity list (info|good|warn|error|best|lap) and the lap it is about
    log_kind: str = "info"
    log_args: Tuple = ()              # for the {0} … in log_line (an English source text, worded when it is drawn)
    log_key: Optional[str] = None
    # What the server said about the lap `upload_key` (with upload_state "uploaded"): its id there, and
    # whether it made a new Garage16 best (None = the server did not say)
    server_lap_id: Optional[int] = None
    garage16_best: Optional[bool] = None
    # V1.0.6 WP-11d: the server's verdict on that lap (None = an older server that does not say): whether it counts, and
    # whether it is the driver's new personal best
    server_valid: Optional[bool] = None
    personal_best: Optional[bool] = None
    # V1.0.8: that lap waits for an admin (None = an older server) — and later decisions: ((server lap id, approved), …)
    in_review: Optional[bool] = None
    not_scored: Optional[bool] = None    # V1.1: the lap left the track and does not count (None = an older server)
    reviewed: Tuple = ()
    best: Optional[Tuple["Notice", Tuple[int, float]]] = None       # a best that came with an approval: hint and rank
    # V1.0.9: new Garage16 Bests of other drivers (Record), and how many there are in all
    records: Tuple = ()
    records_total: int = 0

    @property
    def lmu(self) -> str:
        return self.lmu_state or (LMU_DRIVING if self.connected else LMU_WAITING)


def format_time(seconds: Optional[float]) -> str:
    if not seconds or seconds <= 0:
        return "—"
    milliseconds = round(seconds * 1000)           # first round, then split: 59.9996 is 1:00.000, not 0:60.000
    return f"{milliseconds // 60000}:{milliseconds % 60000 / 1000:06.3f}"


def session_label(session_type: Optional[int]) -> str:
    """LMU session types, as on the website: 0 test day, 1-4 practice, 5-8 qualifying, 9 warm-up, 10-13 race."""
    if not isinstance(session_type, int) or isinstance(session_type, bool) or not 0 <= session_type <= 13:
        return ""
    if session_type >= 10:
        return t("Race")
    if session_type == 9:
        return t("Warm-up")
    return t("Qualifying") if session_type >= 5 else t("Practice")


def invalid_reason(reasons: Sequence[str]) -> str:
    """The one reason worth a line in the window, "" when none is known."""
    return next((t(text) for code, text in INVALID_REASONS if code in reasons), "")


def should_update_last_lap(update: StatusUpdate) -> bool:
    """BUGFIX (reported 2026-09-26): the telemetry loop pushes a
    StatusUpdate on every frame (~60/s) to keep track/car/lap current, but
    only ONE update per lap — the one right after recorder.save() — ever
    carries last_lap_time. Applying every update unconditionally (the
    previous behavior) meant the very next per-frame update, whose
    last_lap_time defaults to None, immediately overwrote the real value
    back to the "—" placeholder — the driver saw it flash for a fraction
    of a second at 60 updates/sec and never actually caught it. Only
    updating the "Last lap" line when an update genuinely carries a
    completed lap — and leaving it untouched otherwise — fixes that."""
    return update.last_lap_time is not None


def should_update_telemetry_fields(update: StatusUpdate) -> bool:
    """False for log-only updates — see StatusUpdate.log_only."""
    return not update.log_only
