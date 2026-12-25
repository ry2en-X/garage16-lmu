"""client/gui/setup_dialog.py — GUI first-run / reconfigure dialog.

Replaces the console `input()` wizard for the friend-facing app: a
packaged Windows build has no terminal at all, so setup has to happen in
a window. The validation logic (`validate_setup_input`) is deliberately a
plain function separate from the Tkinter widget code — it needs no
display, so it's directly unit-testable (tests/client/test_client_setup.py);
only `run_setup_dialog` itself touches Tkinter.

If the person building the package baked a server URL in
(client/config.py's garage16_server.txt), the URL field arrives
pre-filled and — since friends usually shouldn't touch it — the dialog
shows it as a normal editable field.

V1.1: a server that offers it also gets "Sign in in the browser" (client/browser_sign_in.py) — for accounts that sign
in with Google, Discord or Steam.

The driver signs in with the email and password of their Garage16
account (POST /accounts/desktop-login hands the client its credentials) —
nothing to copy from the website any more. Pasting an auth token and client
secret is still there, folded away as "advanced" (accounts without a
password, servers older than 1.0). Links to the website's sign-up, setup
guide and privacy policy sit right in the window.

The client sends this PC's name (each PC gets its own token, so the rig and a laptop can
both stay connected), understands the server's two new answers — "confirm your email first" and
"accept the changed terms" (a checkbox appears) — and warns before a password would travel over
plain http:// to anything but this computer.
"""

from __future__ import annotations

import logging
import queue
import re
import socket
import threading
import webbrowser
from typing import Callable, Optional, Tuple
from urllib.parse import urlparse

import requests

from client import browser_sign_in
from client.config import ClientConfig
from client.i18n import N_, t

logger = logging.getLogger("garage16.sign_in")

LOGIN_TIMEOUT_S = 15
_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(:\d{1,5})?$")


def validate_login_input(api_url: str, email: str, password: str) -> Tuple[Optional[str], Optional[str]]:
    """(normalized server url, None) or (None, error for a non-technical reader)."""
    url = normalize_server_url(api_url)
    if not url:
        return None, t("Please enter the server address you were given.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None, t("That server address doesn't look right. It should look like https://garage16.example.com")
    if not email.strip() or "@" not in email:
        return None, t("Please enter the email address of your Garage16 account.")
    if not password:
        return None, t("Please enter your password.")
    return url, None


class LoginError(str):
    """The message for the driver (a str, as before) plus the server's code when it sent one
    ("email_not_verified", "terms_required") — the dialog reacts to the code."""

    code: Optional[str] = None

    def __new__(cls, message: str, code: Optional[str] = None):
        obj = super().__new__(cls, message)
        obj.code = code
        return obj


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


def insecure_http(api_url: str) -> bool:
    """True if the password would go unencrypted to another computer (http://, not this PC)."""
    parsed = urlparse(normalize_server_url(api_url))
    return parsed.scheme == "http" and (parsed.hostname or "") not in _LOCAL_HOSTS


def this_pc_name() -> str:
    """How this PC appears in Account → Connected PCs (the computer name; "PC" if unknown)."""
    try:
        name = socket.gethostname().strip()
    except OSError:
        name = ""
    return name[:80] or "PC"


def desktop_login(api_url: str, email: str, password: str, timeout: float = LOGIN_TIMEOUT_S,
                  accept_terms: bool = False, device_name: Optional[str] = None) -> Tuple[Optional[ClientConfig], Optional[str]]:
    """Signs in with email + password (POST /accounts/desktop-login, V1.0) and returns the client's
    configuration, or (None, what to tell the driver — a LoginError). Never raises for network or
    server errors."""
    from client.uploader.uploader import CLIENT_VERSION

    from client.api_paths import fall_back, url_for

    body = {"email": email.strip(), "password": password, "accept_terms": bool(accept_terms),
            "device_name": (device_name or this_pc_name())[:80], "client_version": CLIENT_VERSION}
    path = "/api/v1/accounts/desktop-login"
    try:
        resp = requests.post(url_for(api_url, path), json=body, timeout=timeout)
        if fall_back(api_url, path, resp):      # A server before 1.0.2 (client/api_paths.py)
            resp = requests.post(url_for(api_url, path), json=body, timeout=timeout)
    except requests.RequestException:
        return None, t("Couldn't reach that server. Check the address and your internet connection, then try again.")
    if resp.status_code == 200:
        try:
            body = resp.json()
            token, secret = body["auth_token"], body["client_secret"]
        except (ValueError, KeyError, TypeError):
            return None, t("The server sent an unexpected answer. Please try again later.")
        if not (isinstance(token, str) and token and isinstance(secret, str) and secret):
            return None, t("The server sent an unexpected answer. Please try again later.")
        return ClientConfig(api_url=api_url.rstrip("/"), auth_token=token, client_secret=secret), None
    if resp.status_code == 401:
        return None, LoginError(t("Email or password is wrong. Use the ones you signed up with on the Garage16 website."))
    if resp.status_code == 403:
        return None, LoginError(t("This account has been locked. Please contact whoever runs the Garage16 server."))
    if resp.status_code == 409:
        # {"detail": {"code": ..., "message": ...}}
        try:
            detail = resp.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if isinstance(detail, dict):
            code = detail.get("code")
            if code == "email_not_verified":
                return None, LoginError(
                    t("Please confirm your email address first: open the link in the email we sent you (check the "
                      "spam folder). On the website under Account you can send a new link. Then click Connect again."),
                    code)
            if code == "terms_required":
                return None, LoginError(
                    t("The terms of use and the privacy policy have changed. Read them (link below), tick "
                      "\"I accept…\" and click Connect again."), code)
            if isinstance(detail.get("message"), str):
                return None, LoginError(detail["message"][:300], code)
    if resp.status_code == 429:
        return None, LoginError(t("Too many attempts. Please wait a few minutes and try again."))
    if resp.status_code in (404, 405):
        return None, LoginError(t("This server does not support signing in with email (it is older than Garage16 1.0). "
                                  "Tick \"Use an auth token instead\" and paste your token and secret."))
    return None, LoginError(t("The server answered with an error ({0}). Please try again later.", resp.status_code))


def website_link(api_url: str, page: str) -> Optional[str]:
    """The website page for a link in the window (#/account, #/setup, #/legal?...), or None for an
    address that is not a plain http(s) URL — never hand anything else to the browser."""
    url = normalize_server_url(api_url)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not _HOST_RE.match(parsed.netloc):
        return None
    return f"{url}/#/{page}"


def normalize_server_url(raw: str) -> str:
    """Friendly input handling: trims whitespace and trailing slashes,
    and assumes https:// when a bare hostname is typed (the overwhelmingly
    likely intent for a public/tunnelled server; anyone deliberately
    running plain HTTP on a LAN has to type `http://` explicitly)."""
    url = raw.strip()
    if url and "://" not in url:
        url = "https://" + url
    # Strip trailing slashes only AFTER the scheme is settled — doing it
    # first turned a bare "https://" into "https:" and then into the
    # bogus-but-valid-looking "https://https:".
    return url.rstrip("/")


def validate_setup_input(api_url: str, auth_token: str, client_secret: str) -> Tuple[Optional[ClientConfig], Optional[str]]:
    """Returns (config, None) on success or (None, human-readable error).
    Errors are written for a non-technical reader — say what to fix, not
    what the parser choked on."""
    url = normalize_server_url(api_url)
    auth_token = auth_token.strip()
    client_secret = client_secret.strip()

    if not url:
        return None, t("Please enter the server address you were given.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None, t("That server address doesn't look right. It should look like https://garage16.example.com")
    if not auth_token:
        return None, t("Please paste your Auth token (shown once when you created your account).")
    if not client_secret:
        return None, t("Please paste your Client secret (shown together with the Auth token).")
    return ClientConfig(api_url=url, auth_token=auth_token, client_secret=client_secret), None


def check_server_reachable(api_url: str, timeout: float = 5) -> bool:
    try:
        resp = requests.get(f"{api_url.rstrip('/')}/health", timeout=timeout)
        return resp.status_code == 200
    except requests.RequestException:
        return False




UNREACHABLE_KEY = N_("Couldn't reach that server. Check the address and your internet connection. Click again to save these settings anyway.")


class _BrowserSignIn:
    """The window's "Sign in in the browser" (V1.1). The server is asked from threads; the answers come back through a
    queue that pump() empties on the UI thread. close() ends every thread's say."""

    PROBE_DELAY_MS = 700
    PUMP_MS = 150
    DONE_MS = 1800

    def __init__(self, dialog, result: dict, on_show: Callable[[bool], None], on_waiting: Callable[[bool], None],
                 on_error: Callable[[str], None]):
        import tkinter as tk
        from tkinter import ttk

        from client.gui.widgets import button, wrap_to_width

        self.root, px = dialog.window, dialog.theme.px
        self.result, self.on_show, self.on_waiting, self.on_error = result, on_show, on_waiting, on_error
        self.events: "queue.Queue" = queue.Queue()
        self.stop: Optional[threading.Event] = None          # set while a sign-in is under way
        self.closed = False
        self.url = self.probed = self.api_url = ""
        self._probe_timer = None
        self.offered = False

        self.row = ttk.Frame(dialog.body)                    # the button, under "Create account"
        self.button = button(self.row, t("Sign in in the browser"), lambda: None)
        self.button.pack(anchor="w")
        self.panel = ttk.Frame(dialog.body)                  # the code, while waiting

        def wrap(label) -> None:
            wrap_to_width(label).pack(fill="x", pady=(px(12), 0))

        wrap(ttk.Label(self.panel, justify="left", text=t("Your browser opens the Garage16 website. Type this code there:")))
        self.code = tk.StringVar(self.root, value="")
        ttk.Label(self.panel, textvariable=self.code, style="Title.TLabel").pack(anchor="w", pady=(px(12), 0))
        self.status = tk.StringVar(self.root, value="")
        wrap(ttk.Label(self.panel, textvariable=self.status, style="Muted.TLabel", justify="left"))
        row = ttk.Frame(self.panel)
        row.pack(fill="x", pady=(px(12), 0))
        self.again = button(row, t("Open the page again"), self._open)
        self.again.pack(side="left", padx=(0, px(8)))
        self.cancel_button = button(row, t("Cancel"), self.cancel)
        self.cancel_button.pack(side="left")
        self._pump_timer = self.root.after(self.PUMP_MS, self.pump)
        self.root.bind("<Destroy>", lambda event: self.close() if event.widget is self.root else None, add="+")

    def probe_later(self, raw_url: str) -> None:
        """Asks (again) whether the server at `raw_url` offers it, a moment after the last change of the address."""
        url = normalize_server_url(raw_url)
        if url == self.probed:
            return
        self.probed = url
        if self.offered:
            self.offered = False
            self.on_show(False)
        if self._probe_timer is not None:
            self.root.after_cancel(self._probe_timer)
        self._probe_timer = self.root.after(self.PROBE_DELAY_MS, self._probe, url)

    def _probe(self, url: str) -> None:
        self._probe_timer = None
        if website_link(url, "account") is None:
            return
        threading.Thread(target=lambda: self.events.put(("offered", url, browser_sign_in.offered(url))), daemon=True).start()

    def begin(self, api_url: str) -> None:
        if self.stop is not None:
            return
        self.api_url, stop = api_url, threading.Event()
        self.stop = stop
        self.code.set("…")
        self.status.set(t("Connecting…"))
        self.again.state(["disabled"])
        self.on_waiting(True)
        device = this_pc_name()

        def work() -> None:
            def report(kind: str, *data) -> None:
                self.events.put((kind, stop, *data))

            try:
                started = browser_sign_in.start(api_url, device)
                report("code", started.code, started.url)
                browser_sign_in.wait_for_browser(api_url, started, stop, report)
            except browser_sign_in.Failed as exc:
                report("failed", str(exc))
            except Exception:  # noqa: BLE001 — never leave the window waiting for nothing
                logger.exception("Signing in in the browser failed")
                report("failed", t("Signing in in the browser did not work. Please try again."))

        threading.Thread(target=work, daemon=True).start()

    def _open(self) -> None:
        if self.url:
            webbrowser.open(self.url)

    def cancel(self) -> None:
        if self.stop is not None:
            self.stop.set()
            self.stop, self.url = None, ""
            self.on_waiting(False)

    def close(self) -> None:
        """The window is gone: threads stay silent, and no timer is left behind."""
        import tkinter as tk

        if self.closed:
            return
        self.closed = True
        if self.stop is not None:
            self.stop.set()
        for timer in (self._pump_timer, self._probe_timer):
            if timer is not None:
                try:
                    self.root.after_cancel(timer)
                except tk.TclError:
                    pass

    def pump(self) -> None:
        if self.closed:
            return
        while True:
            try:
                kind, *data = self.events.get_nowait()
            except queue.Empty:
                break
            self._handle(kind, data)
        self._pump_timer = self.root.after(self.PUMP_MS, self.pump)

    def _handle(self, kind: str, data: list) -> None:
        if kind == "offered":
            url, yes = data
            if url == self.probed and yes != self.offered:
                self.offered = yes
                self.on_show(yes)
            return
        stop, *data = data
        if stop is not self.stop:          # an answer for a sign-in that was cancelled
            return
        if kind == "code":
            code, self.url = data
            self.code.set(code)
            self.status.set(t("Waiting for you to confirm it in the browser…"))
            self.again.state(["!disabled"])
            self._open()
        elif kind == "waiting":
            self.status.set(t("Waiting for you to confirm it in the browser…"))
        elif kind == "offline":
            self.status.set(t("The server can't be reached right now. Trying again…"))
        elif kind == "failed":
            self.cancel()
            self.on_error(data[0])
        elif kind == "connected":
            config, name = data
            self.result["config"] = config          # kept even if the window is closed during the good-bye
            self.stop = None
            self.status.set(t("Connected as {0}.", name))
            self.again.state(["disabled"])
            self.cancel_button.state(["disabled"])
            self.root.after(self.DONE_MS, lambda: None if self.closed else self.root.destroy())


def run_setup_dialog(default_api_url: str, parent=None) -> Optional[ClientConfig]:
    """Blocks until the user connects or closes the window. Returns the ClientConfig, or None if they closed it
    without finishing. `parent` (an existing Tk window) makes this a modal Toplevel of it — used by the running
    app's 'Reconnect account' button; without one (first run, before any main window exists) it creates its own root.

    V1.0.6: logo and a short explanation, the password can be shown (eye), "Create account" and "Forgot password" are
    buttons, the server address is folded under "Advanced" together with the old way (auth token + client secret).
    The window opens "Advanced" by itself when the problem is the server address."""
    import tkinter as tk
    from tkinter import ttk

    from client.gui.widgets import Dialog, button, icon_button, wrap_to_width

    dialog = Dialog(parent, t("Garage16 — Connect your account"))
    root, px = dialog.window, dialog.theme.px
    result: dict = {"config": None}
    unreachable_warned = {"value": False}
    insecure_warned = {"value": False}
    frame = dialog.body

    head = ttk.Frame(frame)
    head.pack(fill="x")
    logo = dialog.theme.logo(56)
    if logo is not None:
        ttk.Label(head, image=logo).pack(side="left", padx=(0, px(16)))
    titles = ttk.Frame(head)
    titles.pack(side="left", fill="x", expand=True)
    ttk.Label(titles, text=t("Connect Garage16 to your account"), style="Title.TLabel").pack(anchor="w")
    wrap_to_width(ttk.Label(titles, text=t("Sign in with the email and password of your Garage16 account. After that Garage16 "
                                           "uploads your laps by itself."), justify="left", style="Muted.TLabel")).pack(fill="x", pady=(px(4), 0))

    def add_field(parent_frame, label: str, initial: str = "", secret: bool = False):
        ttk.Label(parent_frame, text=label).pack(anchor="w", pady=(px(12), px(4)))
        var = tk.StringVar(root, value=initial)
        line = ttk.Frame(parent_frame)
        line.pack(fill="x")
        entry = ttk.Entry(line, textvariable=var, show="•" if secret else "", width=44, font="G16Body")
        entry.pack(side="left", fill="x", expand=True)
        return var, entry, line

    login_frame = ttk.Frame(frame)
    login_frame.pack(fill="x")
    email_var, email_entry, _ = add_field(login_frame, t("Email"))
    password_var, password_entry, password_line = add_field(login_frame, t("Password"), secret=True)

    shown = tk.BooleanVar(root, value=False)

    def toggle_password() -> None:
        shown.set(not shown.get())
        password_entry.configure(show="" if shown.get() else "•")
        eye.set_icon("eye_off" if shown.get() else "eye")

    eye = icon_button(password_line, "", toggle_password, "eye", kind="link", size=20)
    eye.pack(side="left", padx=(px(8), 0))
    from client.gui.widgets import Tooltip

    Tooltip(eye, lambda: t("Hide the password") if shown.get() else t("Show the password"))

    terms_var = tk.BooleanVar(root, value=False)
    terms_box = ttk.Checkbutton(frame, text=t("I accept the terms of use and have read the privacy policy"), variable=terms_var)

    error_var = tk.StringVar(root, value="")
    error_label = wrap_to_width(ttk.Label(frame, textvariable=error_var, style="Error.TLabel", justify="left"))
    error_label.pack(fill="x", pady=(px(8), 0))

    # --- the buttons for what to do before signing in
    helpers = ttk.Frame(frame)
    helpers.pack(fill="x", pady=(px(8), 0))

    def website(page: str) -> None:
        url = website_link(url_var.get(), page)
        if url:
            webbrowser.open(url)

    button(helpers, t("Create an account"), lambda: website("account"), kind="small").pack(side="left", padx=(0, px(8)))
    button(helpers, t("Forgot password?"), lambda: website("account"), kind="small").pack(side="left")

    # --- advanced: the server address and the old way with token and secret
    use_token = tk.BooleanVar(root, value=False)
    advanced_open = tk.BooleanVar(root, value=False)
    advanced = ttk.Frame(frame)
    advanced_button = button(frame, "", lambda: toggle_advanced(), kind="link")
    advanced_button.pack(anchor="w", pady=(px(12), 0))
    advanced.columnconfigure(0, weight=1)
    url_var, _, _ = add_field(advanced, t("Server address"), default_api_url)
    token_frame = ttk.Frame(advanced)
    token_var, _, _ = add_field(token_frame, t("Auth token"), secret=True)
    secret_var, _, _ = add_field(token_frame, t("Client secret"), secret=True)
    button_var = tk.StringVar(root, value=t("Connect"))

    def toggle_token() -> None:
        browser.cancel()
        error_var.set("")
        unreachable_warned["value"] = False
        button_var.set(t("Connect"))
        if use_token.get():
            login_frame.pack_forget()
            helpers.pack_forget()
            browser.row.pack_forget()
            token_frame.pack(fill="x")
        else:
            token_frame.pack_forget()
            login_frame.pack(fill="x", after=head)
            helpers.pack(fill="x", pady=(px(8), 0), after=error_label)
            show_browser_button(browser.offered)

    ttk.Checkbutton(advanced, text=t("Use an auth token instead"), variable=use_token, command=toggle_token).pack(anchor="w", pady=(px(12), 0))

    def toggle_advanced(show: Optional[bool] = None) -> None:
        advanced_open.set(not advanced_open.get() if show is None else show)
        if advanced_open.get():
            advanced.pack(fill="x", after=advanced_button)
        else:
            advanced.pack_forget()
        advanced_button.configure(text=("▾ " if advanced_open.get() else "▸ ") + t("Advanced"))

    toggle_advanced(False)

    links = ttk.Frame(frame)
    links.pack(anchor="w", fill="x", pady=(px(8), 0))
    for text, page in ((t("Setup guide"), "setup"), (t("Terms of use"), "legal?tab=terms"), (t("Privacy"), "legal?tab=privacy")):
        button(links, text, lambda page=page: website(page), kind="link").pack(side="left", padx=(0, px(16)))

    def fail(message: str, server_problem: bool = False) -> None:
        error_var.set(message)
        if server_problem and not advanced_open.get():
            toggle_advanced(True)

    def on_connect() -> None:
        if shown.get():
            toggle_password()            # hidden again once it is sent
        if use_token.get():
            config, error = validate_setup_input(url_var.get(), token_var.get(), secret_var.get())
            if error:
                fail(error, server_problem=True)
                unreachable_warned["value"] = False
                button_var.set(t("Connect"))
                return
            if not unreachable_warned["value"] and not check_server_reachable(config.api_url):
                fail(t(UNREACHABLE_KEY), server_problem=True)
                unreachable_warned["value"] = True
                button_var.set(t("Save anyway"))
                return
            result["config"] = config
            root.destroy()
            return
        url, error = validate_login_input(url_var.get(), email_var.get(), password_var.get())
        if error:
            fail(error, server_problem=error in (t("Please enter the server address you were given."), t("That server address doesn't look right. It should look like https://garage16.example.com")))
            return
        if insecure_http(url) and not insecure_warned["value"]:
            fail(t("This address starts with http:// — your password would be sent unencrypted. "
                   "Use https:// if you can, or click Connect again to continue anyway."), server_problem=True)
            insecure_warned["value"] = True
            return
        error_var.set(t("Connecting…"))
        root.update_idletasks()
        config, error = desktop_login(url, email_var.get(), password_var.get(), accept_terms=terms_var.get())
        if error:
            error_var.set(error)
            if getattr(error, "code", None) == "terms_required" and not terms_box.winfo_ismapped():
                terms_box.pack(anchor="w", pady=(px(8), 0), after=login_frame)
            elif type(error) is str:               # "could not reach it", "unexpected answer": a matter of the address
                toggle_advanced(True)
            return
        result["config"] = config
        root.destroy()

    connect = dialog.add_button("", on_connect, primary=True, textvariable=button_var)

    def show_browser_button(yes: bool) -> None:
        if yes and not use_token.get() and browser.stop is None:
            browser.row.pack(fill="x", pady=(px(12), 0), after=helpers)
        else:
            browser.row.pack_forget()

    def show_waiting(waiting: bool) -> None:
        if waiting:
            error_var.set("")
            login_frame.pack_forget()
            helpers.pack_forget()
            browser.row.pack_forget()
            browser.panel.pack(fill="x", after=head)
            connect.state(["disabled"])
        else:
            browser.panel.pack_forget()
            connect.state(["!disabled"])
            if not use_token.get():
                login_frame.pack(fill="x", after=head)
                helpers.pack(fill="x", pady=(px(8), 0), after=error_label)
                show_browser_button(browser.offered)

    browser = _BrowserSignIn(dialog, result, show_browser_button, show_waiting, lambda message: error_var.set(message))

    def on_browser() -> None:
        if shown.get():
            toggle_password()
        url = normalize_server_url(url_var.get())
        if website_link(url, "account") is None:
            fail(t("That server address doesn't look right. It should look like https://garage16.example.com"), server_problem=True)
            return
        if insecure_http(url) and not insecure_warned["value"]:
            fail(t("This address starts with http:// — your sign-in would be sent unencrypted. "
                   "Use https:// if you can, or click again to continue anyway."), server_problem=True)
            insecure_warned["value"] = True
            return
        browser.begin(url)

    browser.button.configure(command=on_browser)
    url_var.trace_add("write", lambda *_: browser.probe_later(url_var.get()))
    browser.probe_later(url_var.get())
    root.bind("<Return>", lambda event: connect.invoke() if isinstance(event.widget, ttk.Entry) else None)
    email_entry.focus_set()
    try:
        dialog.run()
    finally:
        browser.close()
    return result["config"]
