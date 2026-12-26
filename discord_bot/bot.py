"""
discord_bot/bot.py — Announces lap-time records to registered channels and
answers on-demand queries via slash commands.

Two jobs, one process:
  1. Background poll loop: reads unannounced rows from RecordEvent (written
     by server/laps/records.py whenever an uploaded lap sets a record) and posts
     an embed. WR events (shown as "Garage16 Best") go to every channel registered with /link_global;
     TEAM_BEST events go to the channels registered for that team via
     /link_team. PR events aren't broadcast — nobody but the driver cares,
     and they're already answerable on demand via /pb.
  2. Slash commands: /link (connect a Discord account to a driver profile),
     /link_team, /link_global, /channels, /unlink_channel, /pb, /wr, /teambest,
     /leaderboard — each filterable by track and car (V1.0.6: with suggestions while typing).

This talks directly to the same database as the FastAPI server (it's one
deployment, two processes), so there's no extra internal API to keep in
sync. If you ever split the bot onto different infrastructure than the
server, swap the direct DB calls below for HTTP calls to the backend.

Setup:
    pip install -r discord_bot/requirements.txt
    export DISCORD_BOT_TOKEN=...          # from the Discord developer portal
    export GARAGE16_DB_URL=...          # same value the server uses, if not sqlite default
    python -m discord_bot.bot
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import discord
from discord import app_commands
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from server.catalog.catalog import short_track_name
from server.core.database import SessionLocal
from server.accounts.discord_link import BOT_DRIVER, redeem_account_link_code, unlink_discord_user
from server.core.models import AppSetting, Driver, DiscordChannel, Lap, RecordEvent, Team, TeamMembership
from server.core.config import discord_digest_seconds
from server.core.env import env
from server.laps.official import official_filter
from server.ops.alerts import BOT_ALIVE_KEY

from discord_bot import lookup

logger = logging.getLogger("garage16.discord_bot")

POLL_SECONDS = 10

intents = discord.Intents.default()
# V1.1.2: no message of the bot ever pings anybody, whatever a name says
client = discord.Client(intents=intents, allowed_mentions=discord.AllowedMentions.none())
tree = app_commands.CommandTree(client)


def plain(name: object) -> str:
    """V1.1.2: a name somebody chose, shown as it is: no link, no formatting, no mention."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(str(name)))


# Guards against on_ready firing more than once (e.g. after a gateway
# reconnect) and spinning up a second, parallel announce_loop() — which
# would poll and post the same RecordEvents twice.
_announce_task: Optional[asyncio.Task] = None


def _fmt(seconds: Optional[float]) -> str:
    if not seconds or seconds <= 0:
        return "—"
    minutes, secs = divmod(seconds, 60)
    return f"{int(minutes)}:{secs:06.3f}"


def _db() -> Session:
    return SessionLocal()


# ------------------------------------------------------------- outbox loop --

# Path the container's HEALTHCHECK probes (see docker-compose.yml /
# Dockerfile.discord_bot). A bot process has no port to open for a
# conventional TCP/HTTP healthcheck, so this file's mtime is the signal
# instead: "was the main loop still turning within the last N seconds?"
# Touched once per cycle, success or failure — a caught exception inside
# the loop (logged, not re-raised) still updates it, since the process
# itself is alive and will retry; only a genuine hang or crash lets the
# file go stale.
_HEARTBEAT_PATH = env("BOT_HEARTBEAT_PATH", "/tmp/discord_bot_heartbeat")  # nosec B108 — the container's own /tmp, read by its healthcheck


def _touch_heartbeat() -> None:
    try:
        Path(_HEARTBEAT_PATH).touch()
    except OSError:
        pass  # heartbeat is a best-effort signal, never worth crashing the bot over


# V1.0.9: the same signal for the server's alarm (server/ops/alerts.py), which cannot see this container's
# files: a row in app_settings with the time, every ALIVE_EVERY_S.
ALIVE_EVERY_S = 120
_alive_written = 0.0


def _record_alive() -> None:
    """Best effort like the heartbeat file: a failure is retried at the next turn of the loop."""
    global _alive_written
    if _alive_written and time.monotonic() - _alive_written < ALIVE_EVERY_S:
        return
    now = str(int(time.time()))
    db = _db()
    try:
        row = db.get(AppSetting, BOT_ALIVE_KEY)
        if row is None:
            db.add(AppSetting(key=BOT_ALIVE_KEY, value=now))
        else:
            row.value = now
        db.commit()
        _alive_written = time.monotonic()
    except Exception as exc:
        db.rollback()
        logger.warning("Could not record the bot's sign of life (%s)", type(exc).__name__)
    finally:
        db.close()


async def announce_loop() -> None:
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            await _post_pending_events()
        except Exception:
            logger.exception("Error posting record events")
        try:
            await _post_session_reports()
        except Exception:
            logger.exception("Error posting session reports")
        _touch_heartbeat()
        _record_alive()
        await asyncio.sleep(POLL_SECONDS)


# V1.0.2 fix for announcements repeating every 10 s: an event used to be stamped "announced" only
# when EVERY registered channel took it. One channel the bot cannot reach (deleted, bot removed,
# no permission) — or a failed stamp — left the event pending, so the next turn of the loop sent
# it again to the channels that had already shown it, and again, every POLL_SECONDS. Now:
#  * each channel gets an event at most once per bot process (_delivered);
#  * a channel that does not exist or refuses the bot is skipped for good (warning in the log);
#  * other errors retry, but at most MAX_SEND_ATTEMPTS times, then the event is dropped;
#  * a stamp that fails is retried without sending anything again;
#  * of several waiting events for the same record (same type, team, track, car) only the newest
#    is posted — after a pause the channel gets one message, not a backlog.
# V1.0.3: "digest". A driver who improves a team best four times in one session used to cause four
# messages. Now an event is held back until it is at least DIGEST seconds old AND no newer pending
# event exists for the same record (a newer one restarts the wait). Then ONE message is posted for
# the newest event, saying how many improvements it sums up and the time before the first of them;
# the older events of the group are stamped announced without a message. The wait is the setting
# GARAGE16_DISCORD_DIGEST_S (seconds, default 300; 0 = post at once, as before V1.0.3). The car of
# a record is its model (Lap.car_model, as in records.py), not the livery name of the event.
MAX_SEND_ATTEMPTS = 30            # about five minutes at POLL_SECONDS = 10
DEFAULT_DIGEST_S = 300
PENDING_LIMIT = 200               # a digest keeps more events pending than the old 50 per turn
_delivered: dict[int, set[str]] = {}
_attempts: dict[int, int] = {}


def _digest_seconds() -> int:
    """GARAGE16_DISCORD_DIGEST_S, read at every turn (see server/core/config.py)."""
    return discord_digest_seconds(DEFAULT_DIGEST_S)


def _car_model(event: RecordEvent) -> Optional[str]:
    """The readable car model of the event's lap (what the leaderboard shows); None for laps from
    clients that sent no model."""
    lap = event.lap
    return lap.car_model if lap is not None and lap.car_model else None


def _record_key(event: RecordEvent) -> tuple:
    model = _car_model(event)
    car = ("model", model) if model else ("name", event.car_name)
    return (event.record_type, event.team_id, event.track_name, car)


def _group_records(pending: list) -> list[list]:
    """Pending events (oldest first) grouped per record, each group oldest first."""
    groups: dict[tuple, list] = {}
    for event in pending:
        groups.setdefault(_record_key(event), []).append(event)
    return list(groups.values())


def _coalesce(pending: list, digest_s: int = 0, now: Optional[datetime] = None) -> tuple[list, list, dict]:
    """(newest event of each record that is ready, the older events it replaces, {newest id: group}).
    `pending` is oldest first. A record is ready when its newest event is at least `digest_s`
    seconds old — so a newer event restarts the wait. PR events (never posted) are always ready."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    ready, superseded, groups_by_id = [], [], {}
    for group in _group_records(pending):
        newest = group[-1]
        created = newest.created_at
        if created is not None and created.tzinfo is not None:
            created = created.astimezone(timezone.utc).replace(tzinfo=None)
        if newest.record_type != "PR" and digest_s > 0 and created is not None \
                and now - created < timedelta(seconds=digest_s):
            continue
        ready.append(newest)
        superseded.extend(group[:-1])
        groups_by_id[newest.id] = group
    ready.sort(key=lambda e: (e.created_at or datetime.min, e.id))
    return ready, superseded, groups_by_id


def _is_permanent(exc: Exception) -> bool:
    """Errors that sending again will not fix: the channel is gone or the bot may not post there."""
    return isinstance(exc, (discord.NotFound, discord.Forbidden))


def _lap_url(lap_id: Optional[int]) -> Optional[str]:
    """V1.2: the title of a record message opens the lap's analysis. None (no link) without a public address."""
    base = env("FRONTEND_URL", "").strip().rstrip("/")
    return f"{base}/analysis/{lap_id}" if lap_id and base.startswith("https://") else None


async def _post_pending_events() -> None:
    # Read pending events and their data in a short-lived session, then
    # close it BEFORE awaiting Discord sends. The V0.5.2 approach held
    # the session (and under SQLite, the write lock) across every
    # `await channel.send()`, meaning Discord latency blocked the API.
    db = _db()
    try:
        pending = (
            db.query(RecordEvent)
            .filter(RecordEvent.announced_at.is_(None))
            .order_by(RecordEvent.created_at.asc(), RecordEvent.id.asc())
            .limit(PENDING_LIMIT)
            .all()
        )
        pending, _superseded, groups_by_id = _coalesce(pending, _digest_seconds())
        # Materialize everything we need into plain dicts so the session
        # can close before any network I/O.
        events_to_send = []
        for event in pending:
            driver = db.get(Driver, event.driver_id, options=[BOT_DRIVER])
            is_wr = event.record_type == "WR"
            if is_wr:
                channel_rows = db.query(DiscordChannel).filter(DiscordChannel.team_id.is_(None)).all()
            else:
                team = db.get(Team, event.team_id) if event.team_id else None
                # A team can opt out of TEAM_BEST announcements via
                # the web dashboard (PATCH /teams/{id}). Treat "opted out"
                # the same as "no channels registered" — the send loop
                # below already handles that case (stamps announced,
                # moves on) without needing a separate branch here.
                if team is not None and not team.discord_announcements_enabled:
                    channel_rows = []
                else:
                    channel_rows = db.query(DiscordChannel).filter(DiscordChannel.team_id == event.team_id).all()

            group = groups_by_id[event.id]
            events_to_send.append({
                "event_id": event.id,
                # older events of the same record: stamped together with this one (not before, so
                # a retry of this event still knows how many improvements it sums up)
                "superseded_ids": [e.id for e in group[:-1]],
                "improvements": len(group),
                "first_previous": group[0].previous_best,
                "record_type": event.record_type,
                "track_name": plain(event.track_name),
                # V1.0.3: the model name the leaderboard shows; the livery name for old laps
                "car_name": plain(_car_model(event) or event.car_name),
                "lap_time": event.lap_time,
                "lap_id": event.lap_id,
                "previous_best": event.previous_best,
                "driver_name": plain(driver.display_name) if driver else "Unknown driver",
                "is_wr": is_wr,
                # set: the same channel registered twice still gets one message
                "channel_ids": sorted({str(row.channel_id) for row in channel_rows}),
            })
    finally:
        db.close()

    # Now send — no DB session held.
    for evt in events_to_send:
        if evt["record_type"] == "PR":
            # PR is queryable via /pb, not broadcast.
            _finish(evt)
            continue

        if not evt["channel_ids"]:
            _finish(evt)
            continue

        # P0-5: Don't broadcast "first time set" WR — any invented
        # track/car combination creates one, enabling WR spam.
        if evt["is_wr"] and evt["previous_best"] is None:
            _finish(evt)
            continue

        # Truncate title to Discord's 256-char limit.
        raw_title = ("🌍 Garage16 Best" if evt["is_wr"] else "🏁 Team Best") + f": {short_track_name(evt['track_name'])} — {evt['car_name']}"
        title = raw_title[:256]

        # "previous" is the record before the FIRST improvement of the digest group
        previous = evt["first_previous"] if evt["improvements"] > 1 else evt["previous_best"]
        notes = []
        if previous:
            notes.append(f"previous: {_fmt(previous)}")
        if evt["improvements"] > 1:
            notes.append(f"{evt['improvements']} improvements this session")
        embed = discord.Embed(
            title=title,
            description=(
                f"**{evt['driver_name']}** set **{_fmt(evt['lap_time'])}**"
                + (f" ({' · '.join(notes)})" if notes else "")
            ),
            color=discord.Color.gold() if evt["is_wr"] else discord.Color.blue(),
            url=_lap_url(evt["lap_id"]),
        )

        event_id = evt["event_id"]
        done = _delivered.setdefault(event_id, set())
        retry = False
        for ch_id in evt["channel_ids"]:
            if ch_id in done:
                continue
            channel = client.get_channel(int(ch_id))
            if channel is None:
                logger.warning("Channel %s not found or not visible to the bot; skipping it for event %s "
                               "(re-register it with /link_team or /link_global)", ch_id, event_id)
                done.add(ch_id)
                continue
            try:
                await channel.send(embed=embed)
                done.add(ch_id)
            except discord.DiscordException as exc:
                if _is_permanent(exc):
                    logger.warning("Channel %s refuses the bot (%s); skipping it for event %s", ch_id, exc, event_id)
                    done.add(ch_id)
                else:
                    logger.exception("Failed to send announcement to channel %s", ch_id)
                    retry = True

        if retry:
            _attempts[event_id] = _attempts.get(event_id, 0) + 1
            if _attempts[event_id] < MAX_SEND_ATTEMPTS:
                continue
            logger.error("Giving up on announcing event %s after %s attempts", event_id, _attempts[event_id])
        _finish(evt)


# ------------------------------------------------- V1.0.5: session reports (manual share) --
# A driver presses "Share in team Discord" on the dashboard; server/api/v1/dashboard.py then writes an
# AppSetting "sr:<driver>:<team>:<key lap id>" = "pending <unix>" (the outbox — no table of its own).
# Nothing here posts on its own: only rows a driver asked for. Each row is posted once (_sr_done keeps a
# row whose stamp failed from being posted again), at most SR_MAX_ATTEMPTS tries, rows older than
# SR_MAX_AGE_S are dropped instead of being posted late.
SR_PREFIX = "sr:"
SR_MAX_ATTEMPTS = 6
SR_MAX_AGE_S = 3600
SR_PER_TURN = 10
_sr_done: set[str] = set()
_sr_attempts: dict[str, int] = {}


def _stamp_session_report(key: str, state: str) -> None:
    db = _db()
    try:
        row = db.get(AppSetting, key)
        if row is not None:
            row.value = f"{state} {int(datetime.now(timezone.utc).timestamp())}"
            db.commit()
        _sr_done.discard(key)
        _sr_attempts.pop(key, None)
    except Exception:
        db.rollback()
        logger.exception("Could not stamp session report %s as %s", key, state)
    finally:
        db.close()


async def _post_session_reports() -> None:
    from server.analysis.session_report import discord_text, report_for

    db = _db()
    jobs = []
    stamps = []   # (key, state) for rows that need no message
    try:
        rows = (db.query(AppSetting).filter(AppSetting.key.like(SR_PREFIX + "%"), AppSetting.value.like("pending%"))
                .order_by(AppSetting.updated_at.asc()).limit(SR_PER_TURN).all())
        now = datetime.now(timezone.utc).timestamp()
        for row in rows:
            try:
                _p, driver_id, team_id, key_lap_id = row.key.split(":")
                queued_at = float(row.value.split()[1])
                driver_id, team_id, key_lap_id = int(driver_id), int(team_id), int(key_lap_id)
            except (ValueError, IndexError):
                stamps.append((row.key, "invalid"))
                continue
            if row.key in _sr_done:
                stamps.append((row.key, "sent"))
                continue
            team = db.get(Team, team_id)
            if now - queued_at > SR_MAX_AGE_S or team is None or not team.discord_announcements_enabled:
                stamps.append((row.key, "skipped"))
                continue
            report = report_for(db, driver_id, key_lap_id)
            driver = db.get(Driver, driver_id, options=[BOT_DRIVER])
            channels = sorted({str(c.channel_id) for c in db.query(DiscordChannel).filter(DiscordChannel.team_id == team_id)})
            if report is None or driver is None or not channels:
                stamps.append((row.key, "skipped"))
                continue
            jobs.append({"key": row.key, "channels": channels, **discord_text(report, driver.display_name, plain)})
    finally:
        db.close()
    for key, state in stamps:
        _stamp_session_report(key, state)
    for job in jobs:
        embed = discord.Embed(title=job["title"], description=job["description"], color=discord.Color.blue())
        retry = False
        for ch_id in job["channels"]:
            channel = client.get_channel(int(ch_id))
            if channel is None:
                logger.warning("Channel %s not found or not visible to the bot; skipping it for session report %s", ch_id, job["key"])
                continue
            try:
                await channel.send(embed=embed)
                _sr_done.add(job["key"])
            except discord.DiscordException as exc:
                if not _is_permanent(exc):
                    logger.exception("Failed to send session report to channel %s", ch_id)
                    retry = True
        if retry and job["key"] not in _sr_done:
            _sr_attempts[job["key"]] = _sr_attempts.get(job["key"], 0) + 1
            if _sr_attempts[job["key"]] < SR_MAX_ATTEMPTS:
                continue
        _stamp_session_report(job["key"], "sent" if job["key"] in _sr_done else "failed")


def _finish(evt: dict) -> None:
    """The event is done (posted, skipped or given up): stamp it together with the older events of
    its digest group, which never get a message of their own — in ONE transaction, so a failed
    stamp cannot leave an older, slower time behind to be announced on its own later."""
    _stamp_announced(evt["event_id"], *evt["superseded_ids"])


def _stamp_announced(event_id: int, *also: int) -> None:
    """Short-lived session to stamp announced_at — no lock held during sends. If the stamp fails,
    the events stay pending, but _delivered keeps the channels from getting them a second time."""
    ids = [event_id, *also]
    db = _db()
    try:
        now = datetime.now(timezone.utc)
        for event in db.query(RecordEvent).filter(RecordEvent.id.in_(ids)).all():
            event.announced_at = now
        db.commit()
        for i in ids:
            _delivered.pop(i, None)
            _attempts.pop(i, None)
    except Exception:
        db.rollback()
        logger.exception("Could not mark events %s as announced; will try again (without re-sending)", ids)
    finally:
        db.close()


# ------------------------------------------------------------------ helpers --

def _driver_for(discord_user_id: int, db: Session) -> Optional[Driver]:
    return db.query(Driver).options(BOT_DRIVER).filter(Driver.discord_user_id == str(discord_user_id)).one_or_none()


def _like(column, text: str):
    """Case-insensitive equality (ILIKE without the wildcards a typed % or _ would add)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(escaped, escape="\\")


def _track_clause(track: str):
    return _like(Lap.track_name, track)


def _car_clause(car: str):
    """The car model (what the leaderboard shows); laps of old clients without a model: the car name."""
    return or_(_like(Lap.car_model, car), and_(Lap.car_model.is_(None), _like(Lap.car_name, car)))


def _best_lap(
    db: Session, track: str, car: str,
    driver_id: Optional[int] = None, team_id: Optional[int] = None,
):
    # V1.0.6: the laps that count for the leaderboards and records (not held / quarantined ones), by car
    # model — the same laps and the same notion of "the car" as the announcements and the website.
    q = db.query(Lap).filter(official_filter(), _track_clause(track), _car_clause(car))
    if driver_id is not None:
        q = q.filter(Lap.driver_id == driver_id)
    if team_id is not None:
        q = q.join(TeamMembership, TeamMembership.driver_id == Lap.driver_id).filter(
            TeamMembership.team_id == team_id
        )
    return q.order_by(Lap.lap_time.asc()).first()


# ------------------------------------------------- V1.0.6: track / car names (autocomplete, typed names) --
# The catalog of names lives in discord_bot/lookup.py; here it is loaded off the event loop (one query,
# kept for lookup.CACHE_SECONDS) and used by the autocomplete and by the four query commands.
AUTOCOMPLETE_TIMEOUT_S = 2.0       # Discord drops an autocomplete answer after 3 s
_name_cache = lookup.CatalogCache()
_name_lock: Optional[asyncio.Lock] = None


def _load_names() -> lookup.Catalog:
    db = _db()
    try:
        return lookup.build_catalog(db)
    finally:
        db.close()


async def _names() -> lookup.Catalog:
    global _name_lock
    if _name_cache.fresh():
        return _name_cache.catalog
    if _name_lock is None:
        _name_lock = asyncio.Lock()
    async with _name_lock:
        if _name_cache.fresh():
            return _name_cache.catalog
        try:
            return _name_cache.store(await asyncio.to_thread(_load_names))
        except Exception:
            if _name_cache.catalog is not None:
                logger.exception("Could not refresh the track/car names; using the last ones")
                return _name_cache.catalog
            raise


def _choices(pairs) -> list:
    return [app_commands.Choice(name=name, value=value) for name, value in pairs]


async def _suggest_tracks(interaction: discord.Interaction, current: str) -> list:
    try:
        catalog = await asyncio.wait_for(_names(), AUTOCOMPLETE_TIMEOUT_S)
        return _choices(lookup.suggest(catalog.tracks, current))
    except Exception:
        logger.warning("Track autocomplete failed", exc_info=True)
        return []


async def _suggest_cars(interaction: discord.Interaction, current: str) -> list:
    try:
        catalog = await asyncio.wait_for(_names(), AUTOCOMPLETE_TIMEOUT_S)
        chosen = getattr(interaction.namespace, "track", None)
        track = None
        if chosen:
            pick = lookup.resolve(catalog.tracks, str(chosen))
            track = pick.entry.value if pick.entry is not None else None
        return _choices(lookup.suggest(lookup.car_entries(catalog, track), current))
    except Exception:
        logger.warning("Car autocomplete failed", exc_info=True)
        return []


class _Names:
    """What a typed track and car became for one command: the values to query with, the names to show,
    or `problem` (the answer to send instead — the text fits several tracks or cars)."""

    def __init__(self, track: str, car: str, track_label: str, car_label: str, problem: Optional[str] = None):
        self.track, self.car, self.track_label, self.car_label, self.problem = track, car, plain(track_label), plain(car_label), problem


async def _resolve_names(track: str, car: str) -> _Names:
    """Typed (or chosen) track and car -> one track and one car. A text that fits several asks which one;
    a text the catalog does not know (or a catalog that cannot be read) is used as typed, as before V1.0.6."""
    track, car = track.strip(), car.strip()
    try:
        catalog = await _names()
    except Exception:
        logger.warning("Track/car names unavailable; using the typed text", exc_info=True)
        return _Names(track, car, track, car)
    picked_track = lookup.resolve(catalog.tracks, track)
    if picked_track.many:
        return _Names(track, car, track, car, lookup.asked("track", track, picked_track.many))
    track_value = picked_track.entry.value if picked_track.entry is not None else track
    track_label = picked_track.entry.label if picked_track.entry is not None else track
    if picked_track.entry is None:
        return _Names(track, car, track, car)       # an unknown track has no cars to choose from
    picked_car = lookup.resolve(lookup.car_entries(catalog, track_value), car)
    if picked_car.many:
        return _Names(track_value, car, track_label, car, lookup.asked("car", car, picked_car.many))
    car_value = picked_car.entry.value if picked_car.entry is not None else car
    return _Names(track_value, car_value, track_label, car_value)


# -------------------------------------------------------------- slash cmds --

@tree.command(description="Link your Discord account to your Garage16 driver profile.")
@app_commands.describe(code="One-time code from the website (Account -> Link Discord), e.g. ABCD-EFGH")
async def link(interaction: discord.Interaction, code: str) -> None:
    # All rules (single use, expiry, one-to-one, throttling of wrong
    # guesses) live in server/accounts/discord_link.py so they're tested against a
    # real database; this command only relays the outcome. Ephemeral: only
    # the person who ran it sees it.
    db = _db()
    try:
        result = redeem_account_link_code(db, code, str(interaction.user.id))
    finally:
        db.close()
    await interaction.response.send_message(result.message, ephemeral=True)


@tree.command(description="Unlink your Discord account from your Garage16 driver profile.")
async def unlink(interaction: discord.Interaction) -> None:
    db = _db()
    try:
        name = unlink_discord_user(db, str(interaction.user.id))
    finally:
        db.close()
    if name is None:
        await interaction.response.send_message("Your Discord account isn't linked to any driver.", ephemeral=True)
    else:
        await interaction.response.send_message(
            f"Unlinked from driver **{name}**. Use `/link` with a fresh code to link again.", ephemeral=True
        )


@tree.command(description="Register this channel for a team's record announcements.")
@app_commands.default_permissions(manage_channels=True)
@app_commands.describe(invite_code="The team's invite code from the web app")
async def link_team(interaction: discord.Interaction, invite_code: str) -> None:
    db = _db()
    try:
        team = db.query(Team).filter(Team.invite_code == invite_code.strip().upper()).one_or_none()
        if team is None:
            await interaction.response.send_message("No team with that invite code.", ephemeral=True)
            return
        existing = db.query(DiscordChannel).filter(
            DiscordChannel.channel_id == str(interaction.channel_id)
        ).with_for_update().one_or_none()
        if existing:
            existing.team_id = team.id
        else:
            db.add(DiscordChannel(
                team_id=team.id, guild_id=str(interaction.guild_id),
                channel_id=str(interaction.channel_id), registered_by=str(interaction.user.id),
            ))
        db.commit()
        await interaction.response.send_message(f"This channel now announces **{plain(team.name)}** team bests.")
    finally:
        db.close()


@tree.command(description="Register this channel for global Garage16 Best announcements.")
@app_commands.default_permissions(manage_channels=True)
async def link_global(interaction: discord.Interaction) -> None:
    db = _db()
    try:
        existing = db.query(DiscordChannel).filter(
            DiscordChannel.channel_id == str(interaction.channel_id)
        ).with_for_update().one_or_none()
        if existing:
            existing.team_id = None
        else:
            db.add(DiscordChannel(
                team_id=None, guild_id=str(interaction.guild_id),
                channel_id=str(interaction.channel_id), registered_by=str(interaction.user.id),
            ))
        db.commit()
        await interaction.response.send_message("This channel now announces Garage16 Best records.")
    finally:
        db.close()


@tree.command(description="List the channels of this server that get record announcements.")
@app_commands.default_permissions(manage_channels=True)
async def channels(interaction: discord.Interaction) -> None:
    # V1.0.3: until now the only way to see (or remove) a registered channel was SQL.
    if interaction.guild_id is None:
        await interaction.response.send_message("Use this command in a server.", ephemeral=True)
        return
    db = _db()
    try:
        rows = (
            db.query(DiscordChannel)
            .filter(DiscordChannel.guild_id == str(interaction.guild_id))
            .order_by(DiscordChannel.id.asc())
            .all()
        )
        lines = []
        for row in rows:
            what = f"team **{row.team.name}**" if row.team is not None else "global (Garage16 Best)"
            visible = False
            try:
                visible = client.get_channel(int(row.channel_id)) is not None
            except ValueError:
                pass
            mark = "" if visible else " — the bot cannot see this channel (`/unlink_channel channel_id:%s` removes it)" % row.channel_id
            lines.append(f"<#{row.channel_id}> — {what}{mark}")
    finally:
        db.close()
    if not lines:
        await interaction.response.send_message(
            "No channel of this server is registered. Use `/link_team` or `/link_global` in a channel.",
            ephemeral=True,
        )
        return
    await interaction.response.send_message("Announcement channels:\n" + "\n".join(lines), ephemeral=True)


@tree.command(description="Stop record announcements in this channel (or another channel of this server).")
@app_commands.default_permissions(manage_channels=True)
@app_commands.describe(channel_id="Optional: ID of another channel of this server, also one that no longer exists")
async def unlink_channel(interaction: discord.Interaction, channel_id: Optional[str] = None) -> None:
    # accepts a plain ID or a pasted channel mention like <#123>
    target = (channel_id or "").strip().strip("<#>").strip() or str(interaction.channel_id)
    db = _db()
    try:
        # only channels of THIS server: another server's registration is none of our business
        row = db.query(DiscordChannel).filter(
            DiscordChannel.channel_id == target, DiscordChannel.guild_id == str(interaction.guild_id)
        ).one_or_none()
        if row is None:
            await interaction.response.send_message(
                "That channel isn't registered for announcements on this server.", ephemeral=True
            )
            return
        db.delete(row)
        db.commit()
    finally:
        db.close()
    await interaction.response.send_message(f"<#{target}> no longer gets announcements.", ephemeral=True)


@tree.command(name="pb", description="Your personal best on a track/car.")
@app_commands.describe(track="Track — start typing, then pick a suggestion", car="Car — start typing, then pick a suggestion")
@app_commands.autocomplete(track=_suggest_tracks, car=_suggest_cars)
async def pb(interaction: discord.Interaction, track: str, car: str) -> None:
    names = await _resolve_names(track, car)
    if names.problem:
        await interaction.response.send_message(names.problem, ephemeral=True)
        return
    db = _db()
    try:
        driver = _driver_for(interaction.user.id, db)
        if driver is None:
            await interaction.response.send_message(
                "Your Discord isn't linked yet — run `/link <code>` first.", ephemeral=True
            )
            return
        lap = _best_lap(db, names.track, names.car, driver_id=driver.id)
        if lap is None:
            await interaction.response.send_message(f"No valid laps for {names.track_label} / {names.car_label} yet.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"Your best on **{names.track_label} / {names.car_label}**: **{_fmt(lap.lap_time)}**")
    finally:
        db.close()


@tree.command(name="wr", description="Garage16 Best (fastest lap on Garage16) on a track/car.")
@app_commands.describe(track="Track — start typing, then pick a suggestion", car="Car — start typing, then pick a suggestion")
@app_commands.autocomplete(track=_suggest_tracks, car=_suggest_cars)
async def wr(interaction: discord.Interaction, track: str, car: str) -> None:
    names = await _resolve_names(track, car)
    if names.problem:
        await interaction.response.send_message(names.problem, ephemeral=True)
        return
    db = _db()
    try:
        lap = _best_lap(db, names.track, names.car)
        if lap is None:
            await interaction.response.send_message(f"No valid laps for {names.track_label} / {names.car_label} yet.", ephemeral=True)
            return
        driver = db.get(Driver, lap.driver_id, options=[BOT_DRIVER])
        await interaction.response.send_message(
            f"Garage16 Best on **{names.track_label} / {names.car_label}**: **{_fmt(lap.lap_time)}** by {plain(driver.display_name)}"
        )
    finally:
        db.close()


@tree.command(name="teambest", description="Your team's best on a track/car.")
@app_commands.describe(track="Track — start typing, then pick a suggestion", car="Car — start typing, then pick a suggestion",
                       team="Optional: the name of one of your teams")
@app_commands.autocomplete(track=_suggest_tracks, car=_suggest_cars)
async def teambest(interaction: discord.Interaction, track: str, car: str, team: Optional[str] = None) -> None:
    names = await _resolve_names(track, car)
    if names.problem:
        await interaction.response.send_message(names.problem, ephemeral=True)
        return
    db = _db()
    try:
        driver = _driver_for(interaction.user.id, db)
        if driver is None:
            await interaction.response.send_message(
                "Your Discord isn't linked yet — run `/link <code>` first.", ephemeral=True
            )
            return
        q = db.query(Team).join(TeamMembership, TeamMembership.team_id == Team.id).filter(
            TeamMembership.driver_id == driver.id
        )
        if team:
            q = q.filter(Team.name.ilike(team))
        teams = q.all()
        if not teams:
            await interaction.response.send_message(
                "You're not on a team (or no match for that name).", ephemeral=True
            )
            return
        lines = []
        for t in teams:
            lap = _best_lap(db, names.track, names.car, team_id=t.id)
            if lap is None:
                lines.append(f"**{plain(t.name)}**: no valid laps yet")
            else:
                d = db.get(Driver, lap.driver_id, options=[BOT_DRIVER])
                lines.append(f"**{plain(t.name)}**: {_fmt(lap.lap_time)} by {plain(d.display_name)}")
        await interaction.response.send_message(f"Team best — {names.track_label} / {names.car_label}\n" + "\n".join(lines))
    finally:
        db.close()


@tree.command(description="Top laps for a track/car.")
@app_commands.describe(track="Track — start typing, then pick a suggestion", car="Car — start typing, then pick a suggestion",
                       limit="How many drivers to show (1-20, default 5)")
@app_commands.autocomplete(track=_suggest_tracks, car=_suggest_cars)
async def leaderboard(interaction: discord.Interaction, track: str, car: str, limit: int = 5) -> None:
    from sqlalchemy import select
    names = await _resolve_names(track, car)
    if names.problem:
        await interaction.response.send_message(names.problem, ephemeral=True)
        return
    db = _db()
    try:
        # ROW_NUMBER approach — same fix as server/api/v1/leaderboard.py:
        # the previous GROUP BY + JOIN-on-min(lap_time) returned duplicate
        # rows when a driver had two laps with identical times.
        ranked = (
            select(
                Lap.id,
                Lap.driver_id,
                Lap.lap_time,
                func.row_number()
                .over(partition_by=Lap.driver_id, order_by=(Lap.lap_time.asc(), Lap.id.asc()))
                .label("rank"),
            )
            .where(_track_clause(names.track), _car_clause(names.car), official_filter())
            .subquery()
        )
        stmt = (
            select(ranked.c.lap_time, Driver.display_name)
            .join(Driver, Driver.id == ranked.c.driver_id)
            .where(ranked.c.rank == 1)
            .order_by(ranked.c.lap_time.asc())
            .limit(max(1, min(limit, 20)))
        )
        rows = db.execute(stmt).all()
        if not rows:
            await interaction.response.send_message(f"No valid laps for {names.track_label} / {names.car_label} yet.", ephemeral=True)
            return
        lines = [f"{i + 1}. {plain(name)} — {_fmt(time)}" for i, (time, name) in enumerate(rows)]
        await interaction.response.send_message(f"Leaderboard — {names.track_label} / {names.car_label}\n" + "\n".join(lines))
    finally:
        db.close()


@client.event
async def on_ready() -> None:
    global _announce_task
    await tree.sync()
    logger.info("Discord bot logged in as %s", client.user)
    # on_ready can fire again after a gateway reconnect. Only start the
    # poll loop if it isn't already running, or we'd end up with two (or
    # more) tasks posting the same RecordEvents in parallel.
    if _announce_task is None or _announce_task.done():
        _announce_task = client.loop.create_task(announce_loop())


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    token = os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        raise RuntimeError("Set DISCORD_BOT_TOKEN in the environment.")
    client.run(token)


if __name__ == "__main__":
    main()
