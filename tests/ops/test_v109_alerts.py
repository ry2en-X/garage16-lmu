"""V1.0.9 B1: the alarm per Discord (server/ops/alerts.py). Every fault is told once, then one all-clear, also
across restarts; Discord being unreachable disturbs nothing and the message is sent later; a proper stop is no
crash, a killed server is; the webhook address appears nowhere but in the request itself."""
from __future__ import annotations

import asyncio
import http.client
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import requests

from server.core.database import SessionLocal
from server.core.models import AppSetting, DiscordChannel, UploadEvent
from server.ops import alerts, background
from tests.local_servers import free_port

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "SeCrEt-tOkEn_0123456789abcdefghijklmnopqrstuvwxyz"
URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"
NOW = 1_790_000_000.0


class Discord:
    """A local stand-in for Discord: `answers` are used up one by one, then 200."""

    def __init__(self):
        self.messages, self.answers, self.requests = [], [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers), body))
                status, headers, answer = outer.answers.pop(0) if outer.answers else (200, {}, b"{}")
                if status < 300:
                    outer.messages.append(body["content"])
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def discord(monkeypatch):
    d = Discord()
    monkeypatch.setenv("GARAGE16_ALERT_WEBHOOK_URL", URL)
    monkeypatch.setenv("GARAGE16_FRONTEND_URL", "https://garage16.de")
    monkeypatch.setenv("GARAGE16_DISK_WARN_FREE_MB", "0")          # not the disk of the test machine
    monkeypatch.setattr(alerts, "_connect", lambda host: http.client.HTTPConnection("127.0.0.1", d.server.server_port, timeout=2))
    yield d
    d.server.shutdown()
    d.server.server_close()


class Run:
    """One server run with a clock of its own."""

    def __init__(self, base, at=NOW, failing=None):
        self.now = at
        self.tasks = failing if failing is not None else {}
        self.monitor = alerts.Monitor(base, failing=lambda: self.tasks, clock=lambda: self.now)
        self.monitor.start()

    def cycle(self, after=60.0):
        self.now += after
        self.monitor.cycle()


def _stamp(base, name, at, text=""):
    (base / name).write_text(f"{int(at)} {text}\n")


# ---------------------------------------------------------------- the address

@pytest.mark.parametrize("good", [URL, URL + "/", URL.replace("discord.com", "discordapp.com"), URL.replace("//", "//ptb."),
                                  URL.replace("//", "//canary."), URL.replace("/api/", "/api/v10/"), f"  {URL}\n"])
def test_discord_addresses_are_accepted(good):
    host, path = alerts.parse_webhook(good)
    assert host in alerts.HOSTS and path.endswith(TOKEN)


@pytest.mark.parametrize("bad", ["", "x", URL.replace("https", "http"), URL.replace("discord.com", "discord.com.evil.example"),
                                 URL.replace("discord.com", "evildiscord.com"), URL.replace("//", "//user@"),
                                 URL.replace("discord.com", "discord.com:8443"), URL.replace("discord.com", "discord.com:x"),
                                 URL + "?wait=true", URL + "#x", URL + "/slack", URL + "/../../x", "https://discord.com/api/webhooks/",
                                 "https://hooks.slack.com/services/T0/B0/xyz", URL.replace("https://discord.com", "https://discord.com@evil.example")])
def test_everything_else_is_refused(bad):
    assert alerts.parse_webhook(bad) is None


def test_without_an_address_nothing_happens(monkeypatch, tmp_path, caplog):
    tasks = background.BackgroundTasks()
    monkeypatch.setattr(alerts, "_base", lambda base=None: tmp_path)
    (tmp_path / alerts.RUN_MARKER).write_text("1 x")
    for value in (None, "", "   "):
        monkeypatch.delenv("GARAGE16_ALERT_WEBHOOK_URL", raising=False)
        if value is not None:
            monkeypatch.setenv("GARAGE16_ALERT_WEBHOOK_URL", value)
        assert alerts.setup() == "off" and alerts.begin(tasks) is None
    assert list(tmp_path.iterdir()) == [], "an old marker would be a crash when the alarm is switched on again"
    monkeypatch.setenv("GARAGE16_ALERT_WEBHOOK_URL", URL.replace("https", "http"))
    with caplog.at_level(logging.DEBUG):
        assert alerts.setup() == "invalid" and alerts.begin(tasks) is None
    assert "alarm is OFF" in caplog.text and TOKEN not in caplog.text


# ---------------------------------------------------------------- sending

def test_the_message_pings_nobody_and_names_the_instance(discord):
    alerts.send("hallo @everyone")
    path, headers, body = discord.requests[0]
    assert path == f"/api/webhooks/123456789012345678/{TOKEN}?wait=true"
    assert body["allowed_mentions"] == {"parse": []} and headers["User-Agent"].startswith("DiscordBot (")
    assert alerts._instance() == "Garage16 (garage16.de)"


def test_no_redirect_is_followed(discord):
    discord.answers = [(302, {"Location": f"http://127.0.0.1:{discord.server.server_port}/elsewhere"}, b"")]
    with pytest.raises(alerts.AlertError, match="HTTP 302"):
        alerts.send("x")
    assert len(discord.requests) == 1


def test_the_address_is_in_no_error_and_no_log(discord, monkeypatch, tmp_path, caplog, client):
    """Errors of the standard library quote the path (InvalidURL) — ours never do, not even in a traceback."""
    import traceback

    class Broken:
        def __init__(self, exc):
            self.exc = exc

        def request(self, method, path, **kw):
            raise self.exc(f"cannot open {path}")

        def close(self):
            pass

    run = Run(tmp_path, failing={"prewarm": 1.0})
    with caplog.at_level(logging.DEBUG):
        for exc in (http.client.InvalidURL, OSError, TimeoutError, ValueError):
            monkeypatch.setattr(alerts, "_connect", lambda host, exc=exc: Broken(exc))
            with pytest.raises(alerts.AlertError) as caught:
                alerts.send("x")
            assert TOKEN not in "".join(traceback.format_exception(caught.value)) and str(caught.value) == exc.__name__
            run.cycle(after=3600)
        monkeypatch.setattr(alerts, "_connect", lambda host: http.client.HTTPConnection("127.0.0.1", discord.server.server_port, timeout=2))
        discord.answers = [(404, {}, b"{}")]
        run.cycle(after=3600)
    assert "could not be sent" in caplog.text and TOKEN not in caplog.text
    everything = "".join(p.read_text() for p in tmp_path.iterdir())
    assert TOKEN not in everything and "webhooks" not in everything
    assert TOKEN not in json.dumps(alerts.status(tmp_path)) and alerts.status(tmp_path)["last_error"] == "HTTP 404"
    answer = client.get("/admin/operations", headers={"X-Admin-Token": "test-admin-token"})
    assert answer.status_code == 200 and answer.json()["alerts"]["state"] == "on" and TOKEN not in answer.text


# ---------------------------------------------------------------- once, then one all-clear

def test_each_fault_is_told_once_and_cleared_once_also_across_restarts(discord, tmp_path):
    run = Run(tmp_path, failing={"auto_release": NOW})
    for _ in range(5):
        run.cycle()
    assert len(discord.messages) == 1 and "Hintergrundaufgabe abgestürzt: Automatische Freigabe" in discord.messages[0]
    run.monitor.stopping()
    run = Run(tmp_path, at=run.now + 30, failing={"auto_release": NOW})      # an update: still broken, nothing new to say
    for _ in range(3):
        run.cycle()
    assert len(discord.messages) == 1
    run.tasks.clear()
    for _ in range(3):
        run.cycle()
    assert len(discord.messages) == 2 and "Entwarnung" in discord.messages[1] and "Automatische Freigabe" in discord.messages[1]
    run.tasks["auto_release"] = run.now
    run.cycle()
    assert len(discord.messages) == 3, "a new fault is a new message"


def test_an_unsent_message_is_sent_later_and_429_is_respected(discord, tmp_path):
    discord.answers = [(500, {}, b""), (429, {"Retry-After": "7"}, b'{"retry_after": 300.0}')]
    run = Run(tmp_path, failing={"prewarm": NOW})
    run.cycle()
    assert discord.messages == [] and alerts.read_state(tmp_path)["faults"]["task:prewarm"]["told"] is False
    run.cycle()
    assert len(discord.requests) == 2 and discord.messages == []
    for _ in range(4):
        run.cycle(after=60)
    assert len(discord.requests) == 2, "Discord asked for 300 s"
    run.cycle(after=90)
    assert len(discord.messages) == 1 and alerts.read_state(tmp_path)["last_error"] is None


def test_the_pauses_grow_and_a_fault_that_passed_meanwhile_is_still_told(discord, tmp_path):
    discord.answers = [(503, {}, b"")] * 8
    run = Run(tmp_path, failing={"prewarm": NOW})
    for _ in range(60):
        run.cycle()
    assert 5 <= len(discord.requests) <= 8, "an hour of trying is a handful of requests, not sixty"
    discord.answers = []
    run.tasks.clear()
    run.cycle(after=3600)
    assert len(discord.messages) == 1 and "Schon vorbei" in discord.messages[0] and "Entwarnung" not in discord.messages[0]
    run.cycle()
    assert len(discord.messages) == 1 and alerts.read_state(tmp_path)["faults"] == {}


def test_a_state_that_cannot_be_written_or_read_does_not_stop_the_alarm(discord, tmp_path, monkeypatch):
    (tmp_path / alerts.STATE_NAME).write_text('{"faults": [1')
    monkeypatch.setattr(alerts, "_write", lambda path, text: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    run = Run(tmp_path, failing={"prewarm": NOW})
    run.cycle()
    run.cycle()
    assert len(discord.messages) == 1


# ---------------------------------------------------------------- the checks

def test_storage(monkeypatch, tmp_path):
    from collections import namedtuple

    usage = namedtuple("usage", "total used free")
    free = {"mb": 5000}
    monkeypatch.setattr(alerts.shutil, "disk_usage", lambda p: usage(0, 0, free["mb"] * 1024 * 1024))
    monkeypatch.setenv("GARAGE16_DISK_WARN_FREE_MB", "2048")
    assert alerts.check_storage(tmp_path, False) == ""
    free["mb"] = 1500
    assert "nur noch 1,5 GB frei" in alerts.check_storage(tmp_path, False)
    free["mb"] = 2100
    assert alerts.check_storage(tmp_path, True) != "" and alerts.check_storage(tmp_path, False) == "", "no flapping around the limit"


def test_backup_failed_too_old_and_never_recorded(monkeypatch, tmp_path):
    hour = 3600.0
    monkeypatch.delenv("GARAGE16_ALERT_BACKUP_MAX_AGE_H", raising=False)
    # the first days with this version: nothing recorded yet, no alarm at once
    assert alerts.check_backup(tmp_path, NOW, NOW + 60) == "" and alerts.check_backup(tmp_path, NOW, NOW + 30 * hour) == ""
    assert "kein Backup gemeldet" in alerts.check_backup(tmp_path, NOW, NOW + 37 * hour)
    _stamp(tmp_path, alerts.BACKUP_OK, NOW, "0025")
    assert alerts.check_backup(tmp_path, 0, NOW + 30 * hour) == ""
    assert "zu alt" in alerts.check_backup(tmp_path, 0, NOW + 37 * hour)
    _stamp(tmp_path, alerts.BACKUP_FAILED, NOW + hour, "the dump `failed` <@1>")
    text = alerts.check_backup(tmp_path, 0, NOW + 2 * hour)
    assert "fehlgeschlagen" in text and "the dump failed" in text and "Letztes gutes Backup" in text and "@" not in text and "`" not in text
    _stamp(tmp_path, alerts.BACKUP_OK, NOW + 3 * hour, "0025")          # the newer result counts
    assert alerts.check_backup(tmp_path, 0, NOW + 4 * hour) == ""
    monkeypatch.setenv("GARAGE16_ALERT_BACKUP_MAX_AGE_H", "0")
    assert alerts.check_backup(tmp_path, 0, NOW + 9999 * hour) == ""
    for broken in ("abc", "-3", ""):
        monkeypatch.setenv("GARAGE16_ALERT_BACKUP_MAX_AGE_H", broken)
        assert alerts.backup_max_age_h() in (0.0, 36.0)
    (tmp_path / alerts.BACKUP_OK).write_bytes(b"\xff\xfe not a time")
    assert alerts.check_backup(tmp_path, NOW, NOW) != "", "an unreadable good result does not hide a failed one"


def _uploads(db, now, **outcomes):
    for key, n in outcomes.items():
        outcome, _, status = key.partition("_")
        for _ in range(n):
            db.add(UploadEvent(outcome=outcome, status_code=int(status), created_at=now - timedelta(minutes=5),
                               reason="MAINTENANCE" if status == "503" else "x"))
    db.commit()


@pytest.mark.parametrize("outcomes, alarm", [
    ({"error_500": 12}, True), ({"rejected_422": 10, "accepted_200": 10}, True), ({"rejected_422": 9}, False),
    ({"rejected_422": 12, "accepted_200": 40}, False), ({"rejected_503": 50}, False), ({"rejected_401": 50, "rejected_429": 50}, False),
])
def test_many_failed_uploads(client, outcomes, alarm):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with SessionLocal() as db:
        _uploads(db, now, **outcomes)
        assert bool(alerts.check_uploads(db, False, now)) is alarm
        assert alerts.check_uploads(db, False, now + timedelta(hours=2)) == "", "only the last hour counts"


def test_the_bot(client):
    with SessionLocal() as db:
        assert alerts.check_bot(db, 9999, NOW) == "", "no bot in use"
        db.add(DiscordChannel(guild_id="1", channel_id="2", registered_by="3"))
        db.commit()
        assert alerts.check_bot(db, 60, NOW) is None, "it may just be starting"
        assert "meldet sich nicht" in alerts.check_bot(db, 1300, NOW)
        db.add(AppSetting(key=alerts.BOT_ALIVE_KEY, value=str(int(NOW - 100))))
        db.commit()
        assert alerts.check_bot(db, 60, NOW) == "" and alerts.check_bot(db, 60, NOW + 3600) is None
        assert "nicht mehr" in alerts.check_bot(db, 700, NOW + 3600)


def test_the_bot_leaves_its_sign_of_life(client, monkeypatch):
    bot = pytest.importorskip("discord_bot.bot")
    monkeypatch.setattr(bot, "_alive_written", 0.0)
    bot._record_alive()
    with SessionLocal() as db:
        first = db.get(AppSetting, alerts.BOT_ALIVE_KEY)
        assert abs(float(first.value) - time.time()) < 5
        first.value = "1"
        db.commit()
    bot._record_alive()
    with SessionLocal() as db:
        assert db.get(AppSetting, alerts.BOT_ALIVE_KEY).value == "1", "not at every turn of the loop"
    monkeypatch.setattr(bot, "_alive_written", 0.0)
    bot._record_alive()
    with SessionLocal() as db:
        assert db.get(AppSetting, alerts.BOT_ALIVE_KEY).value != "1"
    monkeypatch.setattr(bot, "_alive_written", 0.0)
    monkeypatch.setattr(bot, "BOT_ALIVE_KEY", None)
    bot._record_alive()          # a failing database is no reason to end the loop


def test_a_database_that_does_not_answer_changes_nothing(client, discord, tmp_path, monkeypatch):
    run = Run(tmp_path)
    run.monitor.state["faults"]["bot"] = {"text": "x", "since": NOW, "told": True, "over": None}
    monkeypatch.setattr("server.core.database.SessionLocal", lambda: (_ for _ in ()).throw(RuntimeError("db gone")))
    run.cycle()
    assert discord.messages == [] and "bot" in run.monitor.state["faults"]


# ---------------------------------------------------------------- crash

def test_a_crash_is_told_once_and_a_proper_stop_never(client, discord, tmp_path):
    first = Run(tmp_path)
    first.cycle()
    first.monitor.stopping()
    second = Run(tmp_path, at=first.now + 30)                       # docker compose down / up
    second.cycle()
    assert discord.messages == []
    third = Run(tmp_path, at=second.now + 30)                       # killed: no stopping()
    third.cycle()
    assert len(discord.messages) == 1 and "abgestürzt oder der Strom war weg" in discord.messages[0]
    fourth = Run(tmp_path, at=third.now + 30)                       # and again: a crash loop is one message
    fourth.cycle()
    fourth.monitor.stopping()
    fifth = Run(tmp_path, at=fourth.now + 30)                       # a proper restart is not yet the all-clear
    fifth.cycle()
    assert len(discord.messages) == 1
    fifth.cycle(after=alerts.CRASH_CALM_S)
    assert len(discord.messages) == 2 and "läuft wieder stabil" in discord.messages[1]


def _server(base, port, tmp_path):
    env = {**os.environ, "GARAGE16_ALERT_WEBHOOK_URL": URL, "GARAGE16_BACKGROUND_TASKS": "1", "GARAGE16_STORAGE_DIR": str(base),
           "GARAGE16_DB_URL": f"sqlite:///{tmp_path}/crash.db", "GARAGE16_PREWARM_DELAY_S": "600", "GARAGE16_AUTO_RELEASE_FIRST_S": "600"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "server.main:app", "--port", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(300):
        try:
            requests.get(f"http://127.0.0.1:{port}/health/live", timeout=1)
            return proc
        except requests.RequestException:
            time.sleep(0.1)
    proc.kill()
    raise AssertionError(proc.communicate()[0])


def test_the_real_server_sigterm_is_a_proper_stop_and_sigkill_is_a_crash(tmp_path):
    """uvicorn as in the container. SIGTERM removes the marker at once, also while a request is still open (Docker
    kills the process after 10 s then — an update, not a crash)."""
    import socket

    base, port = tmp_path / "storage", free_port()
    marker = base / alerts.RUN_MARKER
    proc = _server(base, port, tmp_path)
    assert marker.exists()
    proc.kill()
    proc.communicate()
    assert marker.exists()

    proc = _server(base, port, tmp_path)
    hanging = socket.create_connection(("127.0.0.1", port))
    hanging.sendall(b"POST /api/v1/accounts/login HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{")
    time.sleep(0.3)
    proc.send_signal(signal.SIGTERM)
    for _ in range(50):
        if not marker.exists():
            break
        time.sleep(0.1)
    assert not marker.exists()
    hanging.close()
    out = proc.communicate(timeout=30)[0]
    assert "ended without a proper stop" in out and TOKEN not in out

    proc = _server(base, port, tmp_path)
    proc.send_signal(signal.SIGTERM)
    out = proc.communicate(timeout=30)[0]
    assert "ended without a proper stop" not in out and "Application shutdown complete" in out


# ---------------------------------------------------------------- with the server's background tasks

def test_a_crashed_task_reaches_the_alarm_and_the_alarm_disturbs_no_task(client, discord, monkeypatch, tmp_path):
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_FIRST_S", "0.01")
    monkeypatch.setenv("GARAGE16_AUTO_RELEASE_INTERVAL_S", "0.03")
    monkeypatch.setenv("GARAGE16_PREWARM_DELAY_S", "0.01")
    monkeypatch.setattr(alerts, "FIRST_S", 0.05)
    monkeypatch.setattr(alerts, "INTERVAL_S", 0.05)
    monkeypatch.setattr(alerts, "_base", lambda base=None: tmp_path)
    broken = {"release": True}

    def release(stop):
        if broken["release"]:
            raise RuntimeError("database gone")

    async def until(predicate):
        for _ in range(200):
            if predicate():
                return
            await asyncio.sleep(0.02)
        raise AssertionError(discord.messages)

    async def go():
        tasks = background.BackgroundTasks()
        monitor = alerts.begin(tasks)
        tasks.start(release=release, prewarm=lambda stop: None, alerts=monitor.cycle)
        await until(lambda: len(discord.messages) == 1)
        broken["release"] = False
        await until(lambda: len(discord.messages) == 2)
        monitor.stopping()
        await tasks.shutdown()
        return tasks

    tasks = asyncio.run(go())
    assert "Automatische Freigabe" in discord.messages[0] and "Entwarnung" in discord.messages[1]
    assert tasks.cycles["auto_release"] >= 1 and tasks.failing == {}


def test_the_figures_refresh_reports_from_its_own_process(client, monkeypatch, tmp_path):
    from server.ops import figures_refresh

    monkeypatch.setattr(alerts, "_base", lambda base=None: Path(base) if base else tmp_path)
    monkeypatch.setattr(figures_refresh, "run", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    assert figures_refresh.main() == 1
    assert "Neuberechnung der Rundenwerte" in Run(tmp_path).monitor.evaluate()["task:figures_refresh"]
    monkeypatch.setattr(figures_refresh, "run", lambda: {})
    assert figures_refresh.main() == 0 and not list(tmp_path.glob(alerts.TASK_FAILED + "*"))


# ---------------------------------------------------------------- the command

def test_the_test_command(discord, monkeypatch, capsys):
    assert alerts.main(["--test"]) == 0
    assert "Test:" in discord.messages[0]
    discord.answers = [(404, {}, b"")]
    assert alerts.main(["--test"]) == 1
    out = capsys.readouterr()
    assert "gesendet" in out.out and "HTTP 404" in out.out and TOKEN not in out.out + out.err
    monkeypatch.setenv("GARAGE16_ALERT_WEBHOOK_URL", URL + "x?y=1")
    assert alerts.main(["--test"]) == 2
    monkeypatch.setenv("GARAGE16_ALERT_WEBHOOK_URL", "")
    assert alerts.main(["--test"]) == 2 and alerts.main(["--status"]) == 2
    assert TOKEN not in capsys.readouterr().out


def test_the_command_runs_as_in_the_container_without_a_database_address(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GARAGE16_")}
    env.update(GARAGE16_ENV="production", GARAGE16_STORAGE_DIR=str(tmp_path), GARAGE16_ALERT_WEBHOOK_URL=URL,
               GARAGE16_OPEN_REGISTRATION="1")
    r = subprocess.run([sys.executable, "-m", "server.ops.alerts", "--status"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "Keine offene Störung" in r.stdout, r.stdout + r.stderr
    assert TOKEN not in r.stdout + r.stderr


def test_the_new_settings_reach_the_container():
    compose, example = (ROOT / "docker-compose.yml").read_text(), (ROOT / ".env.example").read_text()
    for name in ("GARAGE16_ALERT_WEBHOOK_URL", "GARAGE16_ALERT_BACKUP_MAX_AGE_H", "GARAGE16_DISK_WARN_FREE_MB"):
        assert f"{name}: ${{{name}:-" in compose and name in example


def test_every_background_task_has_a_german_name():
    """V1.1 N10: "sign_ins" was missing."""
    from server.ops import alerts
    from server.ops.background import BackgroundTasks

    assert set(BackgroundTasks().cycles) - {"alerts", "errors"} <= set(alerts.TASK_NAMES)
