"""client/i18n.py — English and German for the desktop client, the same simple way as the website
(web/js/core/i18n.js).

  * The ENGLISH text in the code is the key: t("Waiting to upload"). In English it comes back unchanged.
  * In German t() looks the same string up in client/i18n_de.py. A string without an entry is shown in
    English — never a key, never blank. tests/client/test_v106_i18n.py fails when a t("…") has no German
    entry, when an entry is no longer used, or when the placeholders differ.
  * Placeholders: t("Lap {0}", 12) or t("{count} laps", count=3). Plurals: tp("{0} lap", "{0} laps", n).
  * A text kept in a table and translated later is marked with N_("…"), so the test sees it:
        LABELS = {"race": N_("Race")}   …   t(LABELS[kind])
  * t() takes a literal, never an f-string or a joined text (the test refuses those).

Which language: the setting "language" in client_config.json — "auto" (as Windows: German when Windows
is German, English otherwise), "en" or "de". The environment variable GARAGE16_LANGUAGE wins over it.

t() may be called from any thread. It translates at the moment of the call: after set_language() the
window rebuilds itself (client/gui/app.py), lines already written to the activity list stay as they are.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Optional

from client.env import env
from client.i18n_de import DE

SETTING_KEY = "language"
AUTO = "auto"
LANGUAGES = ("en", "de")
CHOICES = (AUTO,) + LANGUAGES

_LANG_GERMAN = 0x07   # primary language id of every German variant (de-DE, de-AT, de-CH …)
_PLACEHOLDER = re.compile(r"\{(\w+)\}")

_language = "en"


def system_language() -> str:
    """"de" when Windows itself is German, otherwise "en". Elsewhere (development) the locale decides."""
    if sys.platform == "win32":
        try:
            import ctypes

            if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == _LANG_GERMAN:
                return "de"
        except Exception:  # noqa: BLE001 — never let a language question stop the start
            pass
        return "en"
    locale = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return "de" if locale.lower().startswith("de") else "en"


def language_setting() -> str:
    """What the driver chose: "auto", "en" or "de"."""
    from client.config import read_setting

    chosen = (env("LANGUAGE") or "").strip().lower()
    if chosen not in CHOICES:
        chosen = read_setting(SETTING_KEY, AUTO)
    return chosen if chosen in CHOICES else AUTO


def resolve(setting: Optional[str]) -> str:
    return setting if setting in LANGUAGES else system_language()


def load_language() -> str:
    """Reads the setting and switches to it. Called once at the start (client/main.py)."""
    return use_language(language_setting())


def use_language(setting: str) -> str:
    """Switches this process, without saving. Returns the language now in use."""
    global _language
    _language = resolve(setting)
    return _language


def save_language(setting: str) -> None:
    from client.config import write_setting

    if setting not in CHOICES:
        raise ValueError(f"unknown language {setting!r}")
    write_setting(SETTING_KEY, setting)


def language() -> str:
    return _language


def N_(text: str) -> str:  # noqa: N802 — the usual name of this marker
    """Marks a text that is translated later (see the module docstring). Returns it unchanged."""
    return text


def _fill(text: str, args: tuple, kwargs: dict) -> str:
    if not args and not kwargs:
        return text

    def value(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name.isdigit():
            return str(args[int(name)]) if int(name) < len(args) else match.group(0)
        return str(kwargs[name]) if name in kwargs else match.group(0)

    return _PLACEHOLDER.sub(value, text)


def t(text: str, *args, **kwargs) -> str:
    return _fill(DE.get(text, text) if _language == "de" else text, args, kwargs)


def tp(one: str, other: str, n, *args) -> str:
    """tp("{0} lap", "{0} laps", n) — English and German both use the first form for exactly 1."""
    return t(one if n == 1 else other, *(args or (n,)))
