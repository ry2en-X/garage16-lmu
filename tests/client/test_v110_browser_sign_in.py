"""V1.1 C2: "Sign in in the browser" in the desktop client, against the real server over HTTP; C1: the sign-in window
hides the password again when it is sent."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest
import requests

from client import browser_sign_in
from client.browser_sign_in import Started, trusted_page
from tests.accounts.test_v110_sign_in_services import account, fake  # noqa: F401 — fixtures by name
from tests.local_servers import RealAppServer

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def server(client, fake, monkeypatch):  # noqa: F811
    from server.core.config import settings

    running = RealAppServer().start()
    monkeypatch.setattr(settings, "frontend_url", running.url)
    try:
        yield running
    finally:
        running.stop()


@pytest.mark.parametrize("api, page, ok", [
    ("https://garage16.de", "https://garage16.de/account#connect", True),
    ("https://api.garage16.de", "https://garage16.de/account#connect", True),
    ("https://garage16.de", "https://www.garage16.de/account#connect", True),
    ("http://192.168.0.5:8000", "http://192.168.0.5:8000/account#connect", True),
    ("https://garage16.de", "http://garage16.de/account#connect", False),
    ("https://garage16.de", "https://garage16.de.evil.example/account#connect", False),
    ("https://garage16.de", "https://garage16.de@evil.example/account#connect", False),
    ("https://garage16.de", "https://evil.example/account#connect", False),
    ("https://garage16.de", "https://garage16.de:8443/account#connect", False),
    ("https://garage16.de", "https://garage16.de/elsewhere#connect", False),
    ("https://garage16.de", "https://garage16.de/account?next=x#connect", False),
    ("https://garage16.de", "file:///account#connect", False),
    ("https://garage16.de", "https://garage16.de/account#connect=AB", False),
    ("https://garage16.de", "https://evil.example\\@garage16.de/account#connect", False),
])
def test_only_the_page_of_the_set_server_is_opened(api, page, ok):
    assert trusted_page(api, page) is ok


def _approve(server, started_code, decide="approve"):
    web = requests.Session()
    assert web.post(f"{server.url}/api/v1/accounts/login", json={"email": "max@example.com", "password": "the right password"}).ok
    # the test server is plain http: a Secure cookie would not come back
    cookies = {c.name: c.value for c in web.cookies}
    answer = requests.post(f"{server.url}/api/v1/auth/client/{decide}", json={"code": started_code}, cookies=cookies)
    assert answer.status_code == 200, answer.text


def test_the_whole_way_over_http(server):
    account()
    assert browser_sign_in.offered(server.url) is True
    started = browser_sign_in.start(server.url, "RIG-01")
    assert started.url == f"{server.url}/account#connect", "the driver types the code, the address does not carry it"
    seen, stop = [], threading.Event()

    def report(kind, *data):
        seen.append((kind, *data))
        if seen == [("waiting",)]:
            _approve(server, started.code)

    browser_sign_in.wait_for_browser(server.url, Started(**{**started.__dict__, "interval": 1}), stop, report)
    kind, config, name = seen[-1]
    assert kind == "connected" and name == "Max" and config.api_url == server.url
    mine = requests.get(f"{server.url}/api/v1/accounts/me", headers={"Authorization": f"Bearer {config.auth_token}"})
    assert mine.json()["display_name"] == "Max" and config.client_secret


def test_rejected_cancelled_and_run_out(server):
    account()
    started = Started(**{**browser_sign_in.start(server.url, "RIG").__dict__, "interval": 1})
    _approve(server, started.code, "deny")
    seen = []
    browser_sign_in.wait_for_browser(server.url, started, threading.Event(), lambda *a: seen.append(a))
    assert [a[0] for a in seen] == ["failed"] and "rejected" in seen[0][1]
    stop = threading.Event()
    stop.set()
    seen.clear()
    browser_sign_in.wait_for_browser(server.url, started, stop, lambda *a: seen.append(a))
    assert seen == []
    times = iter([0.0, 10_000.0])
    browser_sign_in.wait_for_browser(server.url, started, threading.Event(), lambda *a: seen.append(a), clock=lambda: next(times))
    assert [a[0] for a in seen] == ["failed"] and "expired" in seen[0][1]


def test_a_server_without_it_offers_nothing(client, fake, monkeypatch):  # noqa: F811
    from server.core.config import settings

    for name in ("google_client_id", "google_client_secret", "discord_client_id", "discord_client_secret"):
        monkeypatch.setattr(settings, name, None)
    monkeypatch.setattr(settings, "steam_login", False)
    running = RealAppServer().start()
    try:
        assert browser_sign_in.offered(running.url) is False
        assert browser_sign_in.offered(running.url + "/older-server") is False       # 404
        with pytest.raises(browser_sign_in.Failed, match="does not offer"):
            browser_sign_in.start(running.url, "RIG")
    finally:
        running.stop()


WINDOW = """
import threading, time, webbrowser, requests
import tkinter as tk
from tkinter import ttk
from client.gui.widgets import Dialog
from client.gui import setup_dialog

opened = []
webbrowser.open = opened.append
setup_dialog._BrowserSignIn.PROBE_DELAY_MS = 10
setup_dialog._BrowserSignIn.DONE_MS = 100

def walk(w):
    for c in w.winfo_children():
        yield c
        yield from walk(c)

def pump(window, seconds=0.2, until=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not until():
        window.update()
        time.sleep(0.02)

def button(window, text):
    return next(w for w in walk(window) if isinstance(w, ttk.Button) and str(w.cget("text")) == text)

def shows(window, text):
    out = []
    for w in walk(window):
        if isinstance(w, ttk.Label) and w.winfo_ismapped():
            var = str(w.cget("textvariable"))
            out.append(str(window.tk.globalgetvar(var)) if var else str(w.cget("text")))
    return any(text in s for s in out)

def shown_code(window):
    import re
    def find():
        for w in walk(window):
            if isinstance(w, ttk.Label) and w.winfo_ismapped() and str(w.cget("textvariable")):
                text = str(window.tk.globalgetvar(str(w.cget("textvariable"))))
                if re.fullmatch("[A-Z2-9]{4}-[A-Z2-9]{4}", text):
                    return text
    pump(window, 5, lambda: bool(find()))
    return find()

def body(window):
    entries = [w for w in walk(window) if isinstance(w, ttk.Entry)]
    email, password = entries[:2]
    pump(window, 5, lambda: button(window, "Sign in in the browser").winfo_ismapped())
    assert button(window, "Sign in in the browser").winfo_ismapped()
    eye = next(b for b in walk(window) if isinstance(b, ttk.Button) and str(b.cget("compound")) == "image")
    eye.invoke(); assert password.cget("show") == ""
    button(window, "Connect").invoke()                       # nothing filled in: still sent, so hidden again
    assert password.cget("show") == "•"

    button(window, "Sign in in the browser").invoke()
    pump(window, 5, lambda: bool(opened))
    assert opened[0].endswith("/account#connect"), opened
    code = shown_code(window)
    pump(window, 0.3)
    assert shows(window, code) and not email.winfo_ismapped()
    assert button(window, "Connect").instate(["disabled"])
    button(window, "Open the page again").invoke(); assert len(opened) == 2
    button(window, "Cancel").invoke()
    pump(window, 0.3)
    assert email.winfo_ismapped() and not shows(window, code) and not button(window, "Connect").instate(["disabled"])

    opened.clear()
    button(window, "Sign in in the browser").invoke()
    pump(window, 5, lambda: bool(opened))
    code = shown_code(window)
    web = requests.Session()
    web.post(URL + "/api/v1/accounts/login", json={"email": "max@example.com", "password": "the right password"}).raise_for_status()
    cookies = {c.name: c.value for c in web.cookies}
    requests.post(URL + "/api/v1/auth/client/approve", json={"code": code}, cookies=cookies).raise_for_status()
    try:
        pump(window, 12, lambda: shows(window, "Connected as Max."))
        print("NAMED", shows(window, "Connected as Max."))
        pump(window, 2)
    except tk.TclError:                                       # it closes by itself
        pass

Dialog.run = lambda self: (self.present(), body(self.window))
config = setup_dialog.run_setup_dialog(URL)
print("RESULT", bool(config and config.auth_token and config.client_secret and config.api_url == URL))
"""


def test_the_window_shows_the_code_can_cancel_and_connects(server, tmp_path):
    account()
    env = dict(os.environ, GARAGE16_CONFIG_DIR=str(tmp_path), LANG="C.UTF-8")
    env.pop("GARAGE16_LANGUAGE", None)
    env.pop("LANGUAGE", None)
    result = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x1400x24", sys.executable, "-c",
                             f"URL = {server.url!r}\n" + textwrap.dedent(WINDOW)],
                            cwd=ROOT, capture_output=True, text=True, timeout=90, env=env)
    assert "NAMED True" in result.stdout and "RESULT True" in result.stdout, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr
