"""V1.1.2: the newest desktop client, read from the project's GitHub releases once an hour.

Until now the server knew the newest client only from its own code (server/core/versioning.py), so every quick fix of the
client needed a server update before anybody was told about it. Counted is a release with the tag client-v<version>, no
draft, no pre-release, with an installer (.exe) that is completely uploaded. The result is never older than the built-in
version, survives a restart (app_settings), and an error keeps the last one. A value in GARAGE16_LATEST_CLIENT_VERSION
wins; GARAGE16_CLIENT_RELEASES=0 switches this off. The minimum version stays a decision of the operator."""
from __future__ import annotations

import http.client
import json
import logging
import re
import urllib.request
from typing import Callable, Optional

from sqlalchemy.orm import Session

from server.core.config import _github_repo, settings
from server.core.env import env
from server.core.models import AppSetting
from server.core.versioning import LATEST_CLIENT_VERSION, parse_version

logger = logging.getLogger("garage16.client_releases")

KEY = "latest_client_release"
FIRST_S, EVERY_S = 60.0, 3600.0
TIMEOUT_S = 15.0
MAX_BYTES = 2 * 1024 * 1024
_TAG = re.compile(r"client-v(\d{1,4}(?:\.\d{1,4}){1,3})")
_REPO = re.compile(r"[\w.-]+/[\w.-]+")


def override() -> str:
    return (env("LATEST_CLIENT_VERSION") or "").strip()


def enabled() -> bool:
    return env("CLIENT_RELEASES", "1").strip() != "0" and not override() and bool(_REPO.fullmatch(_github_repo()))


def source() -> str:
    """V1.2.1: where the version the server names comes from: "setting" (.env), "github" or "server" (built in)."""
    if override():
        return "setting"
    return "server" if settings.latest_client_version == LATEST_CLIENT_VERSION else "github"


def override_problem() -> Optional[str]:
    """V1.2.1: "old" when .env names an older client than this server was built with (a line that was forgotten: nobody
    hears of updates any more), "unreadable" when it is no version. The setting still wins, it is only no longer silent."""
    value = override()
    if not value:
        return None
    if not _TAG.fullmatch(f"client-v{value}"):
        return "unreadable"
    return "old" if parse_version(value) < parse_version(LATEST_CLIENT_VERSION) else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch() -> list:
    request = urllib.request.Request(f"https://api.github.com/repos/{_github_repo()}/releases?per_page=30",
                                     headers={"User-Agent": "Garage16-Server", "Accept": "application/vnd.github+json"})
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT_S) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("the answer is too large")
    return json.loads(data)


def newest(releases) -> Optional[str]:
    """The highest finished client version in GitHub's answer."""
    found = []
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        tag = _TAG.fullmatch(str(release.get("tag_name") or ""))
        assets = [a for a in release.get("assets") or [] if isinstance(a, dict)]
        if tag and any(str(a.get("name") or "").lower().endswith(".exe") and a.get("state") == "uploaded" for a in assets):
            found.append(tag.group(1))
    return max(found, key=parse_version, default=None)


def use(version: Optional[str]) -> None:
    """Tells the rest of the server (GET /health, the admin area), never an older one than the built-in."""
    known = version if version and _TAG.fullmatch(f"client-v{version}") else LATEST_CLIENT_VERSION
    settings.latest_client_version = max(known, LATEST_CLIENT_VERSION, key=parse_version)


def load(db: Session) -> None:
    """At the start of the server: what the last run found."""
    entry = db.get(AppSetting, KEY)
    use(entry.value if entry else None)


def refresh(db: Session, get: Optional[Callable[[], list]] = None) -> Optional[str]:
    try:
        version = newest((get or fetch)())
    except (OSError, ValueError, http.client.HTTPException) as exc:
        logger.warning("The client releases could not be read (%s). The last known version stays.", type(exc).__name__)
        return None
    if version is None:
        return None
    entry = db.get(AppSetting, KEY)
    if entry is None:
        db.add(AppSetting(key=KEY, value=version))
    elif entry.value != version:
        entry.value = version
    db.commit()
    if version != settings.latest_client_version:
        logger.info("Newest desktop client on GitHub: %s", version)
    use(version)
    return version


def cycle(stop=None) -> None:
    from server.core.database import SessionLocal

    with SessionLocal() as db:
        load(db)
        db.rollback()       # no open transaction while the download runs
        refresh(db)
