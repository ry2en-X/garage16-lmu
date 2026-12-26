"""
alerts.py — the server reports its own faults to a Discord channel (V1.0.9).

Switched on by ONE optional setting, GARAGE16_ALERT_WEBHOOK_URL (a Discord webhook address; empty = off).
Whoever knows the address can write into that channel, so it is treated like a password: it is never in a
log line, an exception text, an admin answer or the state file. Only the kind of a sending error is kept
("HTTP 404", "TimeoutError").

What is reported, each fault ONCE, then one all-clear:

  storage   less free space than GARAGE16_DISK_WARN_FREE_MB (the limit /health/ready warns at)
  backup    the last backup failed, or the last good one is older than GARAGE16_ALERT_BACKUP_MAX_AGE_H
  uploads   many failed uploads within an hour
  task:…    a background task ended with an error (server/ops/background.py, figures_refresh.py)
  bot       the Discord bot gives no sign of life (only when a bot is in use)
  crash     the server started again without having been stopped properly

Where the facts come from: a backup is made outside this container (scripts/ops/backup.sh on the NAS, onto a
disk the server does not see, or the `backup` container), so both scripts leave a line in the telemetry
volume: BACKUP_OK / BACKUP_FAILED, "<unix time> <text>". The bot writes the setting row BOT_ALIVE_KEY. The
running server keeps the file RUN_MARKER and removes it when it is told to stop; a marker found at the start
means the last run ended without that (crash, out of memory, power cut).

What was already told is in STATE_NAME in the telemetry volume and survives restarts and updates, so nothing
is repeated. Every file here is called .garage16-…, which backups and the consistency check leave out: the
state describes this running server, not the data. After a restore it simply starts anew.

cycle() runs every INTERVAL_S in a worker thread of server/ops/background.py. Discord being unreachable
changes nothing for the server: the message stays unsent and is tried again (with growing pauses, or after
the time Discord asks for). One server process is assumed (GARAGE16_WORKERS=1).

    python -m server.ops.alerts --test      sends a test message (exit 0 sent, 1 not sent, 2 not set up)
    python -m server.ops.alerts --status    what is open right now (nothing is sent)
"""

from __future__ import annotations

import argparse
import http.client
import json
import logging
import os
import re
import shutil
import signal
import ssl
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import urlsplit

from server.core.env import env

logger = logging.getLogger("garage16.alerts")

FIRST_S = 20.0
INTERVAL_S = 60.0
TIMEOUT_S = 6.0                      # shorter than the wait at shutdown (background.SHUTDOWN_WAIT_S)
RETRY_MAX_S = 900.0
MAX_TEXT = 1900                      # Discord's limit for a message is 2000

STATE_NAME = ".garage16-alerts.json"
RUN_MARKER = ".garage16-running"
BACKUP_OK = ".garage16-backup-ok"            # written by scripts/ops/backup.sh and docker/backup-loop.sh
BACKUP_FAILED = ".garage16-backup-failed"    # the same; removed by the next good backup
TASK_FAILED = ".garage16-task-failed-"       # + name: tasks that run as a process of their own
BOT_ALIVE_KEY = "bot:alive"                  # AppSetting row, written by discord_bot/bot.py

DEFAULT_BACKUP_MAX_AGE_H = 36.0      # a daily backup may be late or skipped once a day, not longer
STORAGE_CLEAR_FACTOR = 1.25          # the all-clear needs a little more space than the alarm
UPLOADS_WINDOW_S = 3600
UPLOADS_FAILED = 10                  # this many failed uploads in the window AND at least half of all
UPLOADS_CLEAR = 5
BOT_SILENT_S = 600                   # the bot writes every 2 minutes
CRASH_CALM_S = 1800                  # the all-clear after a crash: this long without another one

HOSTS = {"discord.com", "ptb.discord.com", "canary.discord.com",
         "discordapp.com", "ptb.discordapp.com", "canary.discordapp.com"}
_PATH = re.compile(r"/api(/v\d{1,2})?/webhooks/\d{5,25}/[A-Za-z0-9_-]{20,200}")

TASK_NAMES = {"auto_release": "Automatische Freigabe", "prewarm": "Vorwärmen der Streckenumrisse",
              "figures_refresh": "Neuberechnung der Rundenwerte", "references": "Abruf der Referenzzeiten",
              "sign_ins": "Aufräumen abgelaufener Anmeldungen", "client_releases": "Suche nach neuen Client-Versionen",
              "edge_laps": "Nachwertung von Runden am Streckenrand", "corner_lists": "Feste Kurvennummern je Strecke"}


class AlertError(Exception):
    """Sending failed. The text is safe to log: it never holds the address."""

    def __init__(self, reason: str, retry_after: Optional[float] = None):
        super().__init__(reason)
        self.retry_after = retry_after


# ---------------------------------------------------------------- the address

def parse_webhook(value: str) -> Optional[Tuple[str, str]]:
    """(host, path) of a Discord webhook address, or None. Strict on purpose: https, Discord's own hosts,
    no port, no user, nothing behind the token — a typo must not send the alarms somewhere else."""
    try:
        url = urlsplit(value.strip())
        port = url.port
    except ValueError:
        return None
    path = url.path.rstrip("/")
    if (url.scheme != "https" or (url.hostname or "") not in HOSTS or port not in (None, 443)
            or url.username is not None or url.query or url.fragment or not _PATH.fullmatch(path)):
        return None
    return url.hostname or "", path


def setup() -> str:
    """"off" (empty), "invalid" (not a Discord webhook address) or "on"."""
    value = (env("ALERT_WEBHOOK_URL") or "").strip()
    if not value:
        return "off"
    return "on" if parse_webhook(value) else "invalid"


def _connect(host: str) -> http.client.HTTPConnection:
    return http.client.HTTPSConnection(host, timeout=TIMEOUT_S, context=ssl.create_default_context())


def send(content: str) -> None:
    """One message to the channel; AlertError when Discord did not take it. http.client on purpose: it follows
    no redirect, logs nothing, and its errors are replaced here by their kind (they can quote the path)."""
    target = parse_webhook(env("ALERT_WEBHOOK_URL") or "")
    if target is None:
        raise AlertError("keine gültige Webhook-Adresse")
    host, path = target
    body = json.dumps({"content": content[:MAX_TEXT], "allowed_mentions": {"parse": []}}).encode("utf-8")
    kind: Optional[str] = None
    status, retry_header, answer = 0, None, b""
    try:
        conn = _connect(host)
        try:
            # wait=true: Discord answers after the message was stored, not before
            conn.request("POST", path + "?wait=true", body=body, headers={
                "Content-Type": "application/json", "User-Agent": "DiscordBot (https://github.com/ry2en-X/garage16-lmu, 1.0)"})
            response = conn.getresponse()
            status, retry_header, answer = response.status, response.getheader("Retry-After"), response.read(4096)
        finally:
            conn.close()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        kind = type(exc).__name__
    if kind is not None:             # raised outside the except block: no chained error with the address in it
        raise AlertError(kind)
    if 200 <= status < 300:
        return
    if status == 429:
        raise AlertError("HTTP 429", retry_after=_retry_after(retry_header, answer))
    raise AlertError(f"HTTP {status}")


def _retry_after(header: Optional[str], answer: bytes) -> float:
    candidates = [header]
    try:
        candidates.insert(0, json.loads(answer).get("retry_after"))
    except (ValueError, AttributeError):
        pass
    for value in candidates:
        try:
            return min(max(float(value), 1.0), 3600.0)      # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    return 60.0


# ---------------------------------------------------------------- texts

def _instance() -> str:
    """The site this server belongs to (garage16.de) — with two instances the owner sees which one it is."""
    host = urlsplit((env("FRONTEND_URL") or "").strip()).hostname or ""
    return f"Garage16 ({host})" if host and host != "localhost" else "Garage16"


def _plain(text: str, limit: int = 160) -> str:
    """Text from a file, on one line and without Discord's markup characters."""
    return re.sub(r"\s+", " ", re.sub(r"[`*_~|<>\\]|[^\w\s.,:;()/=%+-]", " ", text)).strip()[:limit]


def _when(ts: float) -> str:
    return f"<t:{int(ts)}:f>"        # Discord shows it in the reader's own time zone


def _gb(count: float) -> str:
    return f"{count / 1024 ** 3:.1f} GB".replace(".", ",")


CLEAR_TEXTS = {
    "storage": "Es ist wieder genug Speicher frei.",
    "backup": "Das Backup ist wieder in Ordnung.",
    "uploads": "Uploads funktionieren wieder.",
    "bot": "Der Discord-Bot meldet sich wieder.",
    "crash": "Der Server läuft wieder stabil.",
}


def _clear_text(key: str) -> str:
    if key.startswith("task:"):
        return f"Hintergrundaufgabe läuft wieder: {_task_name(key[5:])}."
    return CLEAR_TEXTS.get(key, key)


def _task_name(name: str) -> str:
    return TASK_NAMES.get(name, _plain(name, 40))


# ---------------------------------------------------------------- files in the telemetry volume

def _base(base: Optional[Path] = None) -> Path:
    if base is not None:
        return Path(base)
    from server.core.config import settings

    return settings.telemetry_storage_dir


def _read_stamp(path: Path) -> Optional[Tuple[float, str]]:
    """(unix time, text) of a line "<unix time> <text>"; None when there is no usable one."""
    try:
        first, _, rest = path.read_text(encoding="utf-8", errors="replace")[:1000].strip().partition(" ")
        return float(int(first)), rest.strip()
    except (OSError, ValueError):
        return None


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def note_task(name: str, ok: bool, base: Optional[Path] = None) -> None:
    """For a task that is a process of its own (figures_refresh): remembers that it failed, or that it is
    fine again. Never raises."""
    try:
        path = _base(base) / f"{TASK_FAILED}{name}"
        if ok:
            path.unlink(missing_ok=True)
        else:
            _write(path, f"{int(time.time())} failed\n")
    except OSError as exc:
        logger.warning("Could not note the state of %s: %s", name, type(exc).__name__)


# ---------------------------------------------------------------- the checks
# Each returns the text of the fault, "" (all is well) or None (cannot tell right now: nothing changes).

def check_storage(base: Path, active: bool) -> Optional[str]:
    try:
        limit = int(env("DISK_WARN_FREE_MB", "2048")) * 1024 * 1024
        free = shutil.disk_usage(base).free
    except (OSError, ValueError):
        return None
    if free >= limit * (STORAGE_CLEAR_FACTOR if active else 1.0):
        return ""
    return f"Speicher fast voll: nur noch {_gb(free)} frei."


def backup_max_age_h() -> float:
    """0 = no alarm about the age (failed backups are still reported)."""
    try:
        return max(float(env("ALERT_BACKUP_MAX_AGE_H", "") or DEFAULT_BACKUP_MAX_AGE_H), 0.0)
    except ValueError:
        return DEFAULT_BACKUP_MAX_AGE_H


def check_backup(base: Path, watching_since: float, now: float) -> str:
    ok, failed = _read_stamp(base / BACKUP_OK), _read_stamp(base / BACKUP_FAILED)
    if failed is not None and (ok is None or failed[0] >= ok[0]):
        last = f" Letztes gutes Backup: {_when(ok[0])}." if ok else ""
        reason = _plain(failed[1])
        return f"Backup fehlgeschlagen ({_when(failed[0])}){': ' + reason if reason else ''}.{last}"
    max_age = backup_max_age_h() * 3600
    if not max_age:
        return ""
    if ok is not None:
        return f"Das letzte Backup ist zu alt: {_when(ok[0])}." if now - ok[0] > max_age else ""
    # Never one recorded (the first days with this version, or after a restore): the same time to make one
    if now - watching_since > max_age:
        return ("Seit " + _when(watching_since) + " wurde kein Backup gemeldet. Läuft die Backup-Aufgabe, "
                "und zeigt sie auf den Ordner der aktuellen Version?")
    return ""


def check_uploads(db, active: bool, now: datetime) -> str:
    from server.core.models import UploadEvent

    since = now - timedelta(seconds=UPLOADS_WINDOW_S)
    rows = db.query(UploadEvent.outcome, UploadEvent.status_code, UploadEvent.reason).filter(
        UploadEvent.created_at >= since).limit(20_000).all()
    # not a fault: the client waits and sends the lap again (backup running, too many at once), or a caller
    # without a valid sign-in — anybody on the internet could cause that
    failed = sum(1 for outcome, status, reason in rows if outcome in ("rejected", "error")
                 and status not in (401, 429) and not (reason or "").startswith("MAINTENANCE"))
    if failed >= (UPLOADS_CLEAR if active else UPLOADS_FAILED) and failed * 2 >= len(rows):
        return f"Viele fehlgeschlagene Uploads: {failed} von {len(rows)} in der letzten Stunde. Gründe: Admin, Betrieb."
    return ""


def check_bot(db, uptime_s: float, now: float) -> Optional[str]:
    from server.core.models import AppSetting, DiscordChannel

    row = db.get(AppSetting, BOT_ALIVE_KEY)
    if row is None:
        # Never heard of: a bot is only expected when somebody registered a channel for it
        if db.query(DiscordChannel.id).first() is None:
            return ""
        return "Der Discord-Bot meldet sich nicht." if uptime_s > 2 * BOT_SILENT_S else None
    try:
        last = float(row.value)
    except ValueError:
        return None
    if now - last <= BOT_SILENT_S:
        return ""
    # Server and bot start together after an update or a power cut: give the bot its time
    return f"Der Discord-Bot meldet sich nicht mehr (zuletzt {_when(last)})." if uptime_s > BOT_SILENT_S else None


# ---------------------------------------------------------------- the monitor

class Monitor:
    """The alarm of one server run: start() once, cycle() again and again, stopping() at the end."""

    def __init__(self, base: Optional[Path] = None, *, failing: Optional[Callable[[], Dict[str, float]]] = None,
                 clock: Callable[[], float] = time.time):
        self.base = _base(base)
        self.failing = failing or (lambda: {})       # the failed tasks of server/ops/background.py
        self.clock = clock
        self.started = clock()
        self.crashed_at: Optional[float] = None
        self._not_before = 0.0
        self._failures = 0
        self._lock = threading.Lock()
        self.state = self._load()

    # -- state: {"watching_since": ts, "faults": {key: {"text", "since", "told": bool, "over": ts|None}}, …}
    def _load(self) -> dict:
        state = read_state(self.base)
        state.setdefault("watching_since", self.clock())
        return state

    def _save(self) -> None:
        try:
            _write(self.base / STATE_NAME, json.dumps(self.state, ensure_ascii=False, indent=1))
        except OSError as exc:       # a full disk: go on from memory, that is the moment the alarm is for
            logger.warning("The alarm state could not be stored (%s)", type(exc).__name__)

    def start(self) -> None:
        """Was the last run stopped properly? Then leaves the marker of this one."""
        marker = self.base / RUN_MARKER
        try:
            self.base.mkdir(parents=True, exist_ok=True)
            if marker.exists():
                self.crashed_at = self.started
                logger.warning("The last run of the server ended without a proper stop (crash, out of memory or power cut)")
            _write(marker, f"{int(self.started)} running\n")
            self._save()
        except OSError as exc:
            logger.warning("The run marker could not be written (%s)", type(exc).__name__)

    def stopping(self) -> None:
        """The server was told to stop. Called at the signal already: open requests may take longer than Docker
        waits before it kills the process, and that is no crash."""
        try:
            (self.base / RUN_MARKER).unlink(missing_ok=True)
        except OSError:
            pass

    # -- one round
    def evaluate(self) -> Dict[str, Optional[str]]:
        now = self.clock()
        uptime = now - self.started
        faults = self.state["faults"]
        out: Dict[str, Optional[str]] = {
            "storage": check_storage(self.base, "storage" in faults),
            "backup": check_backup(self.base, float(self.state["watching_since"]), now),
        }
        if self.crashed_at is not None and uptime < CRASH_CALM_S:
            out["crash"] = ("Der Server ist abgestürzt oder der Strom war weg. "
                            f"Er läuft wieder seit {_when(self.crashed_at)}.")
        else:
            out["crash"] = "" if uptime >= CRASH_CALM_S else None
        failing = dict(self.failing())
        for path in self.base.glob(TASK_FAILED + "*"):
            if not path.name.endswith(".tmp"):
                failing.setdefault(path.name[len(TASK_FAILED):], 0.0)
        for name in failing:
            out[f"task:{name}"] = f"Hintergrundaufgabe abgestürzt: {_task_name(name)}. Näheres im Log des Servers."
        for key in faults:
            if key.startswith("task:"):
                out.setdefault(key, "")
        try:
            from server.core.database import SessionLocal

            with SessionLocal() as db:
                out["uploads"] = check_uploads(db, "uploads" in faults, datetime.fromtimestamp(now, timezone.utc).replace(tzinfo=None))
                out["bot"] = check_bot(db, uptime, now)
        except Exception as exc:  # noqa: BLE001 — no database: these two cannot be judged, the others can
            logger.warning("Alarm: the database could not be asked (%s)", type(exc).__name__)
        return out

    def cycle(self, stop: Optional[threading.Event] = None) -> None:
        with self._lock:
            changed = self._update(self.evaluate())
            if changed:
                self._save()
            if (stop is None or not stop.is_set()) and self._deliver():
                self._save()

    def _update(self, results: Dict[str, Optional[str]]) -> bool:
        faults, now, changed = self.state["faults"], self.clock(), False
        for key, text in results.items():
            fault = faults.get(key)
            if text is None:
                continue
            if text and fault is None:
                faults[key] = {"text": text, "since": now, "told": False, "over": None}
                changed = True
            elif text and fault["over"] is not None:
                # back before its all-clear went out: the channel still believes the fault is there
                fault["over"] = None
                changed = True
            elif not text and fault is not None and fault["over"] is None:
                fault["over"] = now
                changed = True
        return changed

    def _deliver(self) -> bool:
        """Sends what the channel does not know yet, as one message. True when the state changed."""
        faults, now = self.state["faults"], self.clock()
        lines, done = [], []
        for key, fault in faults.items():
            if fault["over"] is None and not fault["told"]:
                lines.append(f"**Störung:** {fault['text']}")
            elif fault["over"] is not None and fault["told"]:
                lines.append(f"**Entwarnung:** {_clear_text(key)}")
            elif fault["over"] is not None:            # came and went while Discord could not be reached
                lines.append(f"**Schon vorbei** ({_when(fault['since'])}): {fault['text']}")
            else:
                continue
            done.append(key)
        if not lines or now < self._not_before:
            return False
        try:
            send("\n".join([f"**{_instance()}**", *lines]))
        except AlertError as exc:
            self._failures += 1
            pause = exc.retry_after or min(INTERVAL_S * 2 ** min(self._failures - 1, 8), RETRY_MAX_S)
            self._not_before = now + pause
            if self._failures == 1 or self.state.get("last_error") != str(exc):
                logger.warning("The alarm message could not be sent (%s); it is tried again", exc)
            self.state["last_error"] = str(exc)
            return True
        self._failures, self._not_before = 0, 0.0
        for key in done:
            if faults[key]["over"] is None:
                faults[key]["told"] = True
            else:
                del faults[key]
        self.state.update(last_sent_at=now, last_error=None)
        logger.info("Alarm message sent (%s)", ", ".join(done))
        return True


def read_state(base: Optional[Path] = None) -> dict:
    """The stored state; an empty one when there is none or it cannot be read."""
    try:
        state = json.loads((_base(base) / STATE_NAME).read_text(encoding="utf-8"))
        faults = {str(k): {"text": str(f["text"]), "since": float(f["since"]), "told": bool(f["told"]),
                           "over": None if f.get("over") is None else float(f["over"])}
                  for k, f in state["faults"].items()}
        return {"watching_since": float(state["watching_since"]), "faults": faults,
                "last_sent_at": state.get("last_sent_at"), "last_error": state.get("last_error")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"faults": {}}


def status(base: Optional[Path] = None) -> dict:
    """For the admin area: is the alarm on, what is open. Never the address."""
    state, mode = read_state(base), setup()
    return {"state": mode, "last_sent_at": state.get("last_sent_at"), "last_error": state.get("last_error"),
            "open": [{"key": k, "text": re.sub(r"<t:(\d+):\w>", _iso, f["text"]), "since": f["since"], "told": f["told"]}
                     for k, f in state["faults"].items() if f["over"] is None] if mode == "on" else []}


def _iso(match) -> str:
    return datetime.fromtimestamp(int(match.group(1)), timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


# ---------------------------------------------------------------- start and end with the server

def begin(tasks) -> Optional[Monitor]:
    """Called by the server's lifespan before the background tasks start; None when the alarm is off."""
    mode = setup()
    if mode != "on" or tasks is None:
        if mode == "invalid":
            logger.warning("GARAGE16_ALERT_WEBHOOK_URL is not a Discord webhook address "
                           "(https://discord.com/api/webhooks/...): the alarm is OFF")
        elif mode == "on":
            logger.warning("GARAGE16_BACKGROUND_TASKS=0: the Discord alarm is OFF")
        try:       # no marker without the alarm: switched on again later it would tell of an old crash
            (_base() / RUN_MARKER).unlink(missing_ok=True)
        except OSError:
            pass
        return None
    monitor = Monitor(failing=lambda: {k: v for k, v in tasks.failing.items() if k != "alerts"})
    monitor.start()
    _on_stop_signal(monitor.stopping)
    return monitor


def _on_stop_signal(callback: Callable[[], None]) -> None:
    """Runs `callback` when Docker asks the server to stop, then whatever uvicorn does with the signal."""
    def chain(previous):
        def handler(signum, frame):
            callback()
            previous(signum, frame)
        return handler

    for sig in (signal.SIGTERM, signal.SIGINT):
        previous = signal.getsignal(sig)
        if callable(previous):
            try:
                signal.signal(sig, chain(previous))
            except ValueError:       # not the main thread (tests): the lifespan's end calls stopping()
                return


# ---------------------------------------------------------------- the command

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m server.ops.alerts", description="Alarm per Discord: testen, Zustand zeigen.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--test", action="store_true", help="eine Testmeldung senden (0 = gesendet, 1 = nicht gesendet, 2 = nicht eingerichtet)")
    group.add_argument("--status", action="store_true", help="offene Störungen zeigen, ohne etwas zu senden")
    args = parser.parse_args(argv)
    mode = setup()
    if mode == "off":
        print("Alarm ist aus: GARAGE16_ALERT_WEBHOOK_URL ist leer. In der .env eintragen, dann den Server neu starten (up -d server).")
        return 2
    if mode == "invalid":
        print("GARAGE16_ALERT_WEBHOOK_URL ist keine Discord-Webhook-Adresse. Sie muss mit https://discord.com/api/webhooks/ "
              "beginnen und ohne Zusatz kopiert sein.")
        return 2
    if args.status:
        info = status()
        print("Alarm ist an.")
        if info["last_error"]:
            print(f"Letzter Versand fehlgeschlagen: {info['last_error']}")
        for fault in info["open"]:
            print(f"Offen: {fault['text']}" + ("" if fault["told"] else " (noch nicht gesendet)"))
        if not info["open"]:
            print("Keine offene Störung.")
        return 0
    try:
        send(f"**{_instance()}**\n**Test:** Der Alarm ist richtig eingerichtet.")
    except AlertError as exc:
        hint = {"HTTP 401": " Die Adresse gilt nicht mehr: in Discord einen neuen Webhook anlegen.",
                "HTTP 404": " Der Webhook wurde in Discord gelöscht: einen neuen anlegen."}.get(str(exc), "")
        print(f"Nicht gesendet: {exc}.{hint}")
        return 1
    print("Testmeldung gesendet. Sie steht jetzt im Discord-Kanal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
