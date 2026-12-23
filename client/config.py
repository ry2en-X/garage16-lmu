"""
config.py — Client credential loading.

Previously the client hard-required GARAGE16_AUTH_TOKEN and
GARAGE16_CLIENT_SECRET as environment variables, set manually in every
new shell before `python -m client.main` — easy to forget, and gone the
moment you close the terminal.

Resolution order (highest priority first):
  1. Environment variables (GARAGE16_API_URL / _AUTH_TOKEN / _CLIENT_SECRET).
     Kept as the top priority on purpose: useful for CI, service accounts,
     or anyone who deliberately wants to override the saved config for one
     run without touching the file.
  2. A local config file at ~/.garage16/client_config.json (until 1.0.1 ~/.lmu_garage), written once
     by an interactive setup wizard and reused on every future run.
  3. If neither is present, run the wizard: prompt for the three values,
     save them, and continue.

Threat model note: the client_secret has to be readable by the client
process (it's used to HMAC-sign every upload) — an env var isn't
meaningfully safer than a file, and is easier to accidentally leak (shell
history, process listing, CI logs). The file is written with owner-only
permissions where the OS supports it (POSIX chmod 600). On Windows,
where chmod does nothing, the auth token and the client secret are stored
encrypted with the Windows Data Protection API (client/secret_store.py) —
only the same Windows user on the same PC can read them; a plain-text file
from 1.0.0 is rewritten encrypted the first time it is read.
Run with --reconfigure or --rotate-secret (server/api/v1/accounts.py) if
a secret needs to change.
"""

from __future__ import annotations

import json
import logging
import os
import stat
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from client import secret_store
from client.env import env
from client.i18n import t

logger = logging.getLogger("garage16.client_config")

# One lock for every read-change-write of client_config.json: the window size, the debug switch, a server move and a new
# login are written from different threads (V1.0.6 WP-11d: without it a new login could be overwritten by a stale copy).
_CONFIG_LOCK = threading.RLock()

def _default_config_dir() -> Path:
    """~/.garage16 (until 1.0.1: ~/.lmu_garage). An existing old folder is moved once — the
    login stays, nobody has to connect again (the credentials are bound to the Windows user, not to
    the folder). If the move is not possible (another client still running), the old folder is used."""
    override = env("CONFIG_DIR")
    if override:
        return Path(override)
    new, old = Path.home() / ".garage16", Path.home() / ".lmu_garage"
    if not new.exists() and old.is_dir():
        try:
            old.rename(new)
        except OSError:
            return old
    return new


CONFIG_DIR = _default_config_dir()
CONFIG_PATH = CONFIG_DIR / "client_config.json"

DEFAULT_API_URL = "http://localhost:8000"

# The person who builds/distributes the friend-facing package can
# drop a one-line text file with their server's URL next to the
# executable (or, running from source, next to this file) — friends then
# never have to type or even see a server address during setup. See
# docs/CLIENT_BUILD.md. Resolution order for the pre-filled default:
# GARAGE16_API_URL env var > this file > DEFAULT_API_URL (localhost,
# only sensible for developers).
BUNDLED_SERVER_FILENAME = "garage16_server.txt"


def bundled_file_candidates(filename: str) -> list:
    """Where a file baked into the package (next to the executable) can be:
    the executable's folder, PyInstaller's _MEIPASS, or — running from source —
    next to this file. Used for garage16_server.txt and garage16_edition.txt."""
    import sys
    candidates = []
    if getattr(sys, "frozen", False):  # PyInstaller
        candidates.append(Path(sys.executable).resolve().parent / filename)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / filename)
    candidates.append(Path(__file__).resolve().parent / filename)
    return candidates


def _bundled_server_file_candidates() -> list:
    return bundled_file_candidates(BUNDLED_SERVER_FILENAME)


def read_setting(key: str, default=None):
    """One extra setting from client_config.json that ClientConfig does not model
    (save_config keeps such keys). Missing or unreadable file -> default."""
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data.get(key, default) if isinstance(data, dict) else default


def write_setting(key: str, value) -> None:
    """Sets one extra setting in client_config.json, atomically, keeping every
    other key. Does nothing (and never raises) before the client is set up."""
    with _CONFIG_LOCK:
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        data[key] = value
        tmp_path = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        try:
            tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            try:
                os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
            os.replace(tmp_path, CONFIG_PATH)
        except OSError:
            logger.warning("Could not save the setting %s", key)


def default_api_url() -> str:
    env_url = env("API_URL")
    if env_url:
        return env_url
    for candidate in _bundled_server_file_candidates():
        try:
            if candidate.is_file():
                value = candidate.read_text(encoding="utf-8").strip().splitlines()[0].strip()
                if value:
                    return value
        except (OSError, IndexError):
            continue
    return DEFAULT_API_URL


@dataclass
class ClientConfig:
    api_url: str
    auth_token: str
    client_secret: str


def _from_env() -> Optional[ClientConfig]:
    auth_token = env("AUTH_TOKEN")
    client_secret = env("CLIENT_SECRET")
    if not auth_token or not client_secret:
        return None
    return ClientConfig(
        # Without GARAGE16_API_URL the server baked into the package (garage16_server.txt),
        # like the setup window — before, it fell back to http://localhost:8000
        api_url=default_api_url(),
        auth_token=auth_token,
        client_secret=client_secret,
    )


def _set_broken_file_aside() -> None:
    """A file that is not readable at all (damaged, not UTF-8, not a JSON object) is kept as client_config.json.broken — the
    driver can still look at it — and the client asks to connect again instead of stopping with an error."""
    target = CONFIG_PATH.with_name(CONFIG_PATH.name + ".broken")
    try:
        os.replace(CONFIG_PATH, target)
        logger.warning("%s is damaged — kept as %s; connect again.", CONFIG_PATH, target)
    except OSError:
        logger.warning("%s is damaged and could not be moved aside — connect again.", CONFIG_PATH)


def _from_file() -> Optional[ClientConfig]:
    if not CONFIG_PATH.exists():
        return None
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))        # a ValueError: bad JSON or bytes that are not UTF-8
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except ValueError:
        _set_broken_file_aside()
        return None
    except OSError:
        logger.warning("Could not read %s — re-running setup.", CONFIG_PATH)
        return None
    try:
        stored_token, stored_secret = data["auth_token"], data["client_secret"]
        config = ClientConfig(
            api_url=data.get("api_url", DEFAULT_API_URL),
            auth_token=secret_store.unprotect(stored_token),
            client_secret=secret_store.unprotect(stored_secret),
        )
    except (KeyError, TypeError, AttributeError):
        logger.warning("Could not read %s — re-running setup.", CONFIG_PATH)
        return None
    except secret_store.SecretUnavailable:
        # copied from another PC or Windows user: the credentials cannot be decrypted here
        logger.warning("The saved Garage16 credentials belong to another PC or user — connect again.")
        return None
    # A plain-text file from 1.0.0 is rewritten encrypted (Windows)
    if secret_store.available() and not (secret_store.is_protected(stored_token) and secret_store.is_protected(stored_secret)):
        try:
            save_config(config)
        except OSError:
            logger.warning("Could not re-save %s encrypted — kept as it is.", CONFIG_PATH)
    return config


def save_config(config: ClientConfig) -> None:
    """Atomic: writes to a sibling temp file, then os.replace()s it over
    the real one. A crash, power loss, or full disk mid-write leaves the
    PREVIOUS config fully intact instead of a truncated/corrupt file
    (V0.8.6 §8: a failed migration — or any failed save — must never
    destroy a working configuration). os.replace is atomic on both
    POSIX and Windows when source and destination are on the same
    filesystem, which a sibling file always is."""
    with _CONFIG_LOCK:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        # Keep settings this dataclass does not model (e.g. "local_retention_days").
        # Reconnecting an account or a server migration rewrites this file; it must not
        # silently reset a setting the user chose — "0" (never delete local laps) falling
        # back to the 14-day default would delete files the user wanted to keep.
        merged: dict = {}
        try:
            existing = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                merged.update(existing)
        except (OSError, ValueError):
            pass
        stored = asdict(config)
        # Encrypted on Windows (client/secret_store.py), unchanged elsewhere
        stored["auth_token"] = secret_store.protect(config.auth_token)
        stored["client_secret"] = secret_store.protect(config.client_secret)
        merged.update(stored)
        tmp_path = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        tmp_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        try:
            # Owner read/write only. No-op on Windows (which ignores POSIX
            # chmod bits), but harmless there.
            os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        os.replace(tmp_path, CONFIG_PATH)


def clear_config() -> None:
    with _CONFIG_LOCK:
        CONFIG_PATH.unlink(missing_ok=True)


def _run_setup_wizard() -> ClientConfig:
    print()
    print(t("=== Garage16 — first-time setup ==="))
    print(t("Get an auth token and client secret from the web app's Account"))
    print(t("page (register a new driver, or use an existing token)."))
    print(t("These are saved to:"), CONFIG_PATH)
    print()
    api_url = input(t("Server URL [{0}]: ", DEFAULT_API_URL)).strip() or DEFAULT_API_URL
    auth_token = input(t("Auth token: ")).strip()
    client_secret = input(t("Client secret: ")).strip()
    while not auth_token or not client_secret:
        print(t("Both auth token and client secret are required."))
        auth_token = input(t("Auth token: ")).strip()
        client_secret = input(t("Client secret: ")).strip()

    config = ClientConfig(api_url=api_url, auth_token=auth_token, client_secret=client_secret)
    save_config(config)
    print(t("Saved. Re-run with --reconfigure any time to update these.") + "\n")
    return config


def load_config(force_setup: bool = False, setup_ui: Optional[Callable[[str], Optional[ClientConfig]]] = None) -> ClientConfig:
    """Resolve client credentials: env vars > saved file > interactive setup.

    `force_setup=True` (from `python -m client.main --reconfigure`) skips
    straight to the wizard and overwrites the saved file — use this after
    rotating a token/secret via the server's /accounts/rotate-* endpoints.

    `setup_ui`: an optional `(default_api_url: str) ->
    Optional[ClientConfig]` callable, used INSTEAD of the console
    `input()` wizard when interactive setup is actually needed. The
    packaged friend-facing app (client/main.py) passes a Tkinter dialog
    here — see client/gui/setup_dialog.py — so first-run setup never
    needs a terminal at all. Left as `None` for anything headless (tests,
    a developer running `python -m client.main` from a real terminal,
    CI): falls back to the original console wizard, unchanged. A `setup_ui`
    that returns `None` (user cancelled) re-raises as SystemExit — there's
    no sensible config to continue with.
    """
    if force_setup:
        return _run_setup_wizard() if setup_ui is None else _run_setup_ui(setup_ui)

    config = _from_env()
    if config is not None:
        return config

    config = _from_file()
    if config is not None:
        return config

    return _run_setup_wizard() if setup_ui is None else _run_setup_ui(setup_ui)


def _run_setup_ui(setup_ui) -> ClientConfig:
    result = setup_ui(default_api_url())
    if result is None:
        raise SystemExit(t("Setup cancelled — Garage16 needs a server URL, auth token, and client secret to run."))
    save_config(result)
    return result


DEFAULT_LOCAL_RETENTION_DAYS = 14
MAX_LOCAL_RETENTION_DAYS = 3650


def local_retention_days() -> float:
    """How long a lap's local telemetry file is kept AFTER it was uploaded.

    Order: env GARAGE16_LOCAL_RETENTION_DAYS, then "local_retention_days" in
    client_config.json, then 14. `0` means "never delete anything". A value that is
    not a non-negative number is ignored (the default applies): a typo must never
    turn into a surprise deletion policy. Capped at ten years.
    """
    def parse(value) -> Optional[float]:
        if isinstance(value, bool) or value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number or number < 0 or number == float("inf"):  # NaN, negative, infinite
            return None
        return min(number, float(MAX_LOCAL_RETENTION_DAYS))

    from_env = parse(env("LOCAL_RETENTION_DAYS"))
    if from_env is not None:
        return from_env
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        from_file = parse(data.get("local_retention_days")) if isinstance(data, dict) else None
    except (OSError, ValueError):
        from_file = None
    return DEFAULT_LOCAL_RETENTION_DAYS if from_file is None else from_file


# V1.0.9: the notification area and the record window (client/gui/app.py, client/gui/record_popup.py)
TRAY_SETTING = "minimize_to_tray"
RECORD_SETTING = "record_window"
RECORDS_OFF, RECORDS_OWN, RECORDS_ALL = "off", "own", "all"
RECORD_LEVELS = (RECORDS_OFF, RECORDS_OWN, RECORDS_ALL)


def minimize_to_tray() -> bool:
    """Off unless the driver switched it on; anything but a real `true` in the file is off."""
    return read_setting(TRAY_SETTING, False) is True


def record_level() -> str:
    """Which records the small window tells: "off", "own" (standard) or "all" (also new Garage16 Bests of other drivers)."""
    chosen = read_setting(RECORD_SETTING, RECORDS_OWN)
    return chosen if chosen in RECORD_LEVELS else RECORDS_OWN


def resolve_data_dir() -> Path:
    """Where recorded laps (and pending uploads) live. The
    previous hardcoded `./lmu_garage_data` was relative to the CURRENT
    WORKING DIRECTORY — fine when a developer runs `python -m client.main`
    from the project folder, broken for an installed app started from a
    Start-menu shortcut (arbitrary cwd, possibly a read-only Program Files
    folder).

    Resolution order:
      1. GARAGE16_DATA_DIR env var (explicit override)
      2. an existing ./lmu_garage_data in the cwd — keeps a developer's or
         early tester's already-recorded, possibly still-pending laps
         where the client will find them, instead of silently orphaning
         them behind a new default
      3. the per-user application data folder (%LOCALAPPDATA%\\Garage16 on
         Windows, ~/.garage16 otherwise) + /laps
    """
    override = env("DATA_DIR")
    if override:
        return Path(override)
    legacy = Path("lmu_garage_data")
    if legacy.is_dir():
        return legacy.resolve()
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "Garage16" / "laps"
    old = Path.home() / ".lmu_garage" / "laps"      # Laps recorded before stay where they are
    return old if old.is_dir() and not (Path.home() / ".garage16" / "laps").exists() else Path.home() / ".garage16" / "laps"


def log_file_path() -> Path:
    """Client log file — in windowed (no-console) builds there's nowhere
    else for log output to go, and it's what a friend sends the admin
    when something's wrong."""
    return resolve_data_dir().parent / "garage16-client.log"
