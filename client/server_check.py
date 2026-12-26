"""client/server_check.py — ONE health request per check, three answers
: is the server reachable, is this client too old for it, and has
it moved. client/main.py's upload loop calls this at startup and then
periodically (so a migration or a minimum-version bump that happens while
a friend's client is already running is picked up without a restart).

Pure logic with no GUI import — tests/test_client_server_check.py drives
it against real local HTTP servers.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import List, Optional

from client.config import ClientConfig
from client.migration import HEALTH_CHECK_TIMEOUT_SECONDS, apply_migration_if_safe, check_for_migration
from client.edition import download_url_for_this_edition
from client.gui.status import Notice
from client.i18n import N_
from client.update_notice import (
    format_update_available_message, format_update_required_message, is_safe_download_url, update_available_notice,
    update_required_notice, whats_new_url,
)

logger = logging.getLogger("garage16.server_check")


def _version_tuple(v: str) -> tuple:
    try:
        return tuple(int(p) for p in v.split(".")[:4])  # x.y.z[.w]
    except (ValueError, AttributeError):
        return (0,)


@dataclass
class ServerCheckResult:
    config: ClientConfig
    reachable: bool
    update_required: bool = False
    update_available: bool = False   # Optional update, the client keeps working
    # Text for the persistent GUI banner: "" = nothing to show (clears
    # any previous banner), otherwise the message.
    notice: str = ""
    notice_url: Optional[str] = None
    log_lines: List[str] = field(default_factory=list)
    migrated: bool = False
    latency_ms: Optional[int] = None   # V1.0.6: how long the server took to answer (None: no answer)
    # V1.0.6: the same hints as `notice`, one each, for the window's banners (client/gui/app.py)
    notices: List[Notice] = field(default_factory=list)
    telemetry_format: int = 1              # V1.2: the newest lap file the server reads (client/telemetry/compact_file.py)
    server_version: Optional[str] = None   # V1.1: what the server says it runs; laps with a measured time wait for 1.1.0


OFFLINE_TEXT = N_("Can't reach the Garage16 server right now — your laps are saved and will upload automatically once it's back.")


def run_server_check(
    config: ClientConfig, client_version: str, timeout: float = HEALTH_CHECK_TIMEOUT_SECONDS
) -> ServerCheckResult:
    started = time.perf_counter()
    body = check_for_migration(config.api_url, timeout=timeout, client_version=client_version)
    latency_ms = round((time.perf_counter() - started) * 1000)
    if body is None:
        return ServerCheckResult(
            config=config,
            reachable=False,
            notice=OFFLINE_TEXT,
            notices=[Notice("offline", OFFLINE_TEXT)],
            log_lines=[f"Could not reach the server at {config.api_url}. Will keep retrying in the background."],
        )

    log_lines: List[str] = []
    notice_parts: List[str] = []
    notices: List[Notice] = []

    # --- migration first: if the server moved, the update verdict below
    # is about the OLD server and will be re-evaluated against the new one
    # on the very next check (seconds later, since a successful switch
    # schedules an immediate re-check in main.py). ---
    migration = apply_migration_if_safe(config, body)
    if migration.message:
        log_lines.append(migration.message)                 # English, for the log file
        # A successful switch is good news, not a warning — only surface a
        # banner for the "couldn't follow automatically" cases.
        if not migration.migrated:
            notice_parts.append(migration.message)
            notices.append(Notice("moved", migration.key, migration.key_args))

    # --- update required: prefer the server's own verdict (single source
    # of truth, server/core/versioning.py); fall back to a local comparison
    # against min_client_version for servers that predate ?client_version. ---
    if "update_required" in body:
        update_required = bool(body["update_required"])
    else:
        min_v = body.get("min_client_version")
        update_required = bool(min_v) and _version_tuple(client_version) < _version_tuple(min_v)

    # The download of THIS client's edition (Client / Client + analysis app)
    download_url = download_url_for_this_edition(body, "client_download_url", "client_app_download_url")
    news_url = whats_new_url(migration.config.api_url)   # V1.1
    if update_required:
        msg = format_update_required_message(body.get("min_client_version"), download_url)
        log_lines.append(msg)
        notice_parts.insert(0, msg)
        notices.append(update_required_notice(body.get("min_client_version"), download_url, news_url))

    # An optional update — the server names the newest client (latest_client_version)
    if "update_available" in body:
        update_available = bool(body["update_available"])
    else:
        latest = body.get("latest_client_version")
        update_available = bool(latest) and _version_tuple(client_version) < _version_tuple(str(latest))
    update_available = update_available and not update_required
    if update_available:
        msg = format_update_available_message(body.get("latest_client_version"), download_url)
        log_lines.append(msg)
        notice_parts.append(msg)
        notices.append(update_available_notice(body.get("latest_client_version"), download_url, news_url))

    return ServerCheckResult(
        config=migration.config,
        reachable=True,
        update_required=update_required,
        update_available=update_available,
        notice=" ".join(notice_parts),
        notice_url=download_url if (update_required or update_available) and is_safe_download_url(download_url) else None,
        log_lines=log_lines,
        migrated=migration.migrated,
        latency_ms=latency_ms,
        notices=notices,
        telemetry_format=body["telemetry_format"] if isinstance(body.get("telemetry_format"), int) else 1,
        server_version=body["version"] if isinstance(body.get("version"), str) else None,
    )
