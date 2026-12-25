"""client/update_notice.py — the single place that words the
"you need a newer Garage16" message, used both when GET /health
says so in advance and when an upload gets a 426 UPDATE_REQUIRED back,
so a friend always sees the same plain-language text either way."""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from client.gui.status import Notice
from client.i18n import N_

# The banner texts (V1.0.6). The link is a button, not part of the text. Each text is ONE N_ key, so the
# German banner is translated as a whole (a joined text would not find its entry).
UPDATE_REQUIRED = N_("A new version of Garage16 (v{0} or newer) is required. Please update Garage16 to keep using the server. "
                     "Your recorded laps are kept and will upload after you update.")
UPDATE_REQUIRED_ANY = N_("A new version of Garage16 is required. Please update Garage16 to keep using the server. "
                         "Your recorded laps are kept and will upload after you update.")
UPDATE_REQUIRED_NO_LINK = N_("A new version of Garage16 (v{0} or newer) is required. Please update Garage16 to keep using the server. "
                             "Your recorded laps are kept and will upload after you update. "
                             "Ask whoever runs your Garage16 server for the new version.")
UPDATE_REQUIRED_ANY_NO_LINK = N_("A new version of Garage16 is required. Please update Garage16 to keep using the server. "
                                 "Your recorded laps are kept and will upload after you update. "
                                 "Ask whoever runs your Garage16 server for the new version.")
UPDATE_AVAILABLE = N_("Garage16 v{0} is available. This version keeps working — updating is recommended.")
UPDATE_AVAILABLE_ANY = N_("A newer Garage16 is available. This version keeps working — updating is recommended.")
UPDATE_AVAILABLE_NO_LINK = N_("Garage16 v{0} is available. This version keeps working — updating is recommended. "
                              "Ask whoever runs your Garage16 server for it.")
UPDATE_AVAILABLE_ANY_NO_LINK = N_("A newer Garage16 is available. This version keeps working — updating is recommended. "
                                  "Ask whoever runs your Garage16 server for it.")


def whats_new_url(api_url: str) -> str:
    """The website's "What's new" page on the driver's own server ("" for an address that is no http(s) URL)."""
    url = f"{(api_url or '').rstrip('/')}/#/whats-new"
    return url if is_safe_download_url(url) else ""


def update_required_notice(min_version: Optional[str], download_url: Optional[str], news_url: str = "") -> Notice:
    """The banner "a new Garage16 is required", with the button "Open download page" when there is a safe link."""
    link = download_url if is_safe_download_url(download_url) else ""
    if link:
        text = UPDATE_REQUIRED if min_version else UPDATE_REQUIRED_ANY
    else:
        text = UPDATE_REQUIRED_NO_LINK if min_version else UPDATE_REQUIRED_ANY_NO_LINK
    return Notice("update_required", text, (min_version,) if min_version else (), "download" if link else "", link, news_url=news_url)


def update_available_notice(latest_version: Optional[str], download_url: Optional[str], news_url: str = "") -> Notice:
    link = download_url if is_safe_download_url(download_url) else ""
    if link:
        text = UPDATE_AVAILABLE if latest_version else UPDATE_AVAILABLE_ANY
    else:
        text = UPDATE_AVAILABLE_NO_LINK if latest_version else UPDATE_AVAILABLE_ANY_NO_LINK
    return Notice("update_available", text, (latest_version,) if latest_version else (), "download" if link else "", link, news_url=news_url)


def format_update_required_message(min_version: Optional[str], download_url: Optional[str]) -> str:
    """The same words in one piece, in ENGLISH (the log file stays English, and the server check's plain notice
    text is English too), with the link in the text. The banners use the Notice objects above instead."""
    head = f"A new version of Garage16 (v{min_version} or newer) is required." if min_version else "A new version of Garage16 is required."
    tail = f"Download the new version here: {download_url}" if download_url else "Ask whoever runs your Garage16 server for the new version."
    return " ".join([head, "Please update Garage16 to keep using the server. Your recorded laps are kept and will upload after you update.", tail])


def format_update_available_message(latest_version: Optional[str], download_url: Optional[str]) -> str:
    """An OPTIONAL update (GET /health latest_client_version) — this client keeps working. English, see above."""
    head = f"Garage16 v{latest_version} is available." if latest_version else "A newer Garage16 is available."
    tail = f"Download it here: {download_url}" if download_url else "Ask whoever runs your Garage16 server for it."
    return " ".join([head, "This version keeps working — updating is recommended.", tail])


def is_safe_download_url(url: Optional[str]) -> bool:
    """The download link comes from the SERVER (GARAGE16_CLIENT_DOWNLOAD_URL
    in /health and 426 responses), so it's treated as untrusted input
    before the GUI offers to open it in a browser: plain http(s) with a
    host only — never file:, javascript:, or anything else a browser or
    the OS might act on differently. The client never downloads or runs
    anything itself; this only ever gates opening a page for the user."""
    if not url or not isinstance(url, str) or len(url) > 2048:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)
