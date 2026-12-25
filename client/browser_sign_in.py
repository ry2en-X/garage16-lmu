"""client/browser_sign_in.py — "Sign in in the browser" (V1.1): the client's side of server/accounts/client_sign_in.py.

The server gives a short code, shown in the window and typed by the driver on the website, and a secret poll token
that stays here. Once confirmed, polling with it returns the normal token of a connected PC, exactly once. No Tk in
here: wait_for_browser() runs in a thread of its own and reports what happens through a callback.

The poll token is never shown or logged, and no request follows a redirect with it.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

import requests

from client.config import ClientConfig
from client.i18n import t

logger = logging.getLogger("garage16.sign_in")

TIMEOUT_S = 15
PROBE_TIMEOUT_S = 6
FETCH_S = 120            # the server keeps a confirmed sign-in this long beyond the code's own time
_API = "/api/v1/auth"


@dataclass(frozen=True)
class Started:
    code: str
    url: str
    poll_token: str
    expires_in: int
    interval: int


class Failed(Exception):
    """Its text is for the driver."""


def _post(api_url: str, path: str, body: dict):
    return requests.post(api_url.rstrip("/") + _API + path, json=body, timeout=TIMEOUT_S, allow_redirects=False)


def offered(api_url: str) -> bool:
    """True only when the server says so: an older one (404) or one without a service set up offers nothing."""
    try:
        resp = requests.get(api_url.rstrip("/") + _API + "/providers", timeout=PROBE_TIMEOUT_S, allow_redirects=False)
        return resp.status_code == 200 and resp.json().get("client_browser_sign_in") is True
    except (requests.RequestException, ValueError, AttributeError):
        return False


def _site(host: str) -> str:
    for prefix in ("api.", "www."):
        if host.startswith(prefix):
            return host[len(prefix):]
    return host


def trusted_page(api_url: str, url: str) -> bool:
    """Whether `url` is the confirmation page of the server this client is set to: https (plain http only for a server
    that is used over http), the same host (api./www. aside) and port, and nothing but /account#connect. The code is not in it: the driver types it."""
    try:
        own, page = urlsplit(api_url), urlsplit(url)
        same_host = bool(page.hostname) and _site(page.hostname) == _site(own.hostname or "") and page.port == own.port
    except ValueError:
        return False
    secure = page.scheme == "https" or (page.scheme == "http" and own.scheme == "http")
    return (secure and same_host and "@" not in page.netloc and page.path.endswith("/account") and not page.query
            and page.fragment == "connect" and url.isprintable() and " " not in url and "\\" not in url)


def start(api_url: str, device_name: str) -> Started:
    from client.uploader.uploader import CLIENT_VERSION

    try:
        resp = _post(api_url, "/client/start", {"device_name": device_name[:80], "client_version": CLIENT_VERSION})
    except requests.RequestException:
        raise Failed(t("Couldn't reach that server. Check the address and your internet connection, then try again.")) from None
    if resp.status_code == 429:
        raise Failed(t("Too many attempts. Please wait a few minutes and try again."))
    if resp.status_code == 404:
        raise Failed(t("This server does not offer signing in in the browser. Use email and password."))
    if resp.status_code != 200:
        raise Failed(t("The server answered with an error ({0}). Please try again later.", resp.status_code))
    try:
        body = resp.json()
        started = Started(str(body["code"]), str(body["url"]), str(body["poll_token"]), int(body["expires_in"]), int(body["interval"]))
    except (ValueError, KeyError, TypeError):
        raise Failed(t("The server sent an unexpected answer. Please try again later.")) from None
    if not trusted_page(api_url, started.url):
        raise Failed(t("The server wants to open a page at a different address than the server address set here, so Garage16 did not open it."))
    return started


def wait_for_browser(api_url: str, started: Started, stop: threading.Event, report: Callable[..., None],
                     clock: Callable[[], float] = time.monotonic) -> None:
    """Asks every few seconds until the driver decided, the code ran out or `stop` is set. Calls report("waiting"),
    report("offline"), and at the end report("connected", config, driver_name) or report("failed", message); nothing
    after `stop`."""
    interval = min(max(started.interval, 1), 10)
    deadline = clock() + max(started.expires_in, 0) + FETCH_S
    pause = interval
    while not stop.wait(pause):
        if clock() > deadline:
            report("failed", t("The code has expired. Start again."))
            return
        pause = interval
        try:
            resp = _post(api_url, "/client/poll", {"poll_token": started.poll_token})
        except requests.RequestException:
            report("offline")
            continue
        if stop.is_set():
            return
        if resp.status_code == 429:
            pause = interval * 5
            continue
        if resp.status_code == 403:
            report("failed", t("This account has been locked. Please contact whoever runs the Garage16 server."))
            return
        if resp.status_code != 200:          # a restart or an update of the server: keep asking until the code ran out
            report("offline")
            continue
        try:
            body = resp.json()
            state = body["status"]
        except (ValueError, KeyError, TypeError):
            report("offline")
            continue
        if state == "pending":
            report("waiting")
        elif state == "denied":
            report("failed", t("The sign-in was rejected in the browser."))
            return
        elif state == "connected":
            token, secret = body.get("auth_token"), body.get("client_secret")
            if isinstance(token, str) and token and isinstance(secret, str) and secret:
                config = ClientConfig(api_url=api_url.rstrip("/"), auth_token=token, client_secret=secret)
                report("connected", config, str(body.get("display_name") or ""))
            else:
                report("failed", t("The server sent an unexpected answer. Please try again later."))
            return
        else:
            report("failed", t("The code has expired. Start again."))
            return
    logger.info("Sign-in in the browser cancelled")
