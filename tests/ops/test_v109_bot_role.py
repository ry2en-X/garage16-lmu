"""V1.0.9 A6: the Discord bot's own database role (server/ops/bot_role.py), against a real PostgreSQL with the
migrated schema. The bot's REAL code (posting, session reports, every command) runs as the role; the same role
cannot read a password, a token, an email or a web session. Migrations, --remove and a dump are covered too."""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from server.accounts import discord_link
from server.core.models import AppSetting, Driver, DiscordChannel, Lap, LinkCode, RecordEvent, Session, Team, TeamMembership
from server.ops import bot_role

discord = pytest.importorskip("discord")
ROOT = Path(__file__).resolve().parents[2]
PG_URL = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL", "")
pytestmark = pytest.mark.skipif(not PG_URL or shutil.which("psql") is None,
                                reason="needs PostgreSQL (GARAGE16_TEST_PG_ADMIN_URL, a superuser) and psql")
PASSWORD = "bot-" + uuid.uuid4().hex
TRACK, CAR = "Circuit de la Sarthe", "Porsche 963"


def _url(db, user=None, password=None):
    u = sa.engine.make_url(PG_URL).set(database=db, drivername="postgresql+psycopg")
    return u.set(username=user, password=password) if user else u


def _text(url):
    return url.render_as_string(hide_password=False)


class World:
    def __init__(self, db):
        self.db = db
        self.admin_url = _text(_url(db))
        self.owner = sa.create_engine(self.admin_url)
        self.bot = None

    def command(self, arg, **env):
        return subprocess.run([sys.executable, "-m", "server.ops.bot_role", arg], cwd=ROOT, capture_output=True, text=True,
                              env={**os.environ, "GARAGE16_DB_URL": self.admin_url, "GARAGE16_BOT_DB_PASSWORD": PASSWORD, **env})

    def apply(self):
        r = self.command("--apply")
        assert r.returncode == 0, r.stdout + r.stderr
        assert PASSWORD not in r.stdout + r.stderr
        self.bot = self.bot or sa.create_engine(_url(self.db, bot_role.ROLE, PASSWORD), connect_args={"options": "-c timezone=UTC"})
        return self

    def owner_sql(self, sql):
        with self.owner.connect() as c:
            result = c.execute(sa.text(sql))
            rows = result.fetchall() if result.returns_rows else None
            c.commit()
            return rows

    def as_bot(self, sql):
        with self.bot.connect() as c:
            result = c.execute(sa.text(sql))
            rows = result.fetchall() if result.returns_rows else result.rowcount
            c.commit()
            return rows

    def denied(self, sql):
        with pytest.raises(sa.exc.ProgrammingError, match="permission denied|must be owner|row-level security"):
            self.as_bot(sql)


@pytest.fixture(scope="module")
def migrated():
    """A migrated, empty database — the template of each test's own one."""
    admin = sa.create_engine(_url("postgres"), isolation_level="AUTOCOMMIT")
    name = f"g16_ops_role_{uuid.uuid4().hex[:8]}"
    with admin.connect() as c:
        c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    env = {**os.environ, "GARAGE16_DB_URL": _text(_url(name)), "GARAGE16_ENV": "development"}
    r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    yield admin, name
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        if c.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": bot_role.ROLE}).first():
            c.execute(sa.text(f"DROP ROLE {bot_role.ROLE}"))
    admin.dispose()


@pytest.fixture
def world(migrated):
    admin, template = migrated
    name = f"{template}_t"
    with admin.connect() as c:
        c.execute(sa.text(f'CREATE DATABASE "{name}" TEMPLATE "{template}"'))
    w = World(name)
    try:
        yield w
    finally:
        w.owner.dispose()
        if w.bot is not None:
            w.bot.dispose()
        with admin.connect() as c:
            c.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))


def _fill(w):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sessionmaker(bind=w.owner)() as db:
        anna = Driver(display_name="Anna", email="anna@example.com", password_hash="HASH", token_hash="t1", client_secret="s1", discord_user_id="42")
        ben = Driver(display_name="Ben", token_hash="t2", client_secret="s2")
        team = Team(name="Crew", invite_code="CREW1234")
        db.add_all([anna, ben, team])
        db.flush()
        laps = [Lap(driver_id=d.id, track_name=TRACK, car_name=f"Crew #{i}", car_model=CAR, session_type=10, lap_number=i, lap_time=200.0 - i,
                    sector_times=[60.0, 60.0, 80.0 - i], is_valid=True, started_at=float(i), recorded_at=1_700_000_000 + 200 * i,
                    telemetry_hash=f"h{i}", telemetry_path=f"p{i}") for i, d in enumerate((anna, anna, ben), 1)]
        db.add_all(laps)
        db.flush()
        db.add_all([TeamMembership(team_id=team.id, driver_id=anna.id, role="owner"), TeamMembership(team_id=team.id, driver_id=ben.id),
                    DiscordChannel(team_id=team.id, guild_id="1", channel_id="111", registered_by="9"),
                    LinkCode(code="ABCDEFGH", kind="account", driver_id=ben.id, expires_at=now + timedelta(minutes=9)),
                    AppSetting(key="other", value="x"), AppSetting(key=f"sr:{anna.id}:{team.id}:{laps[1].id}", value=f"pending {int(now.replace(tzinfo=timezone.utc).timestamp())}"),
                    Session(session_token_hash="st", driver_id=anna.id, expires_at=now)])
        for t in (199.5, 199.0):
            db.add(RecordEvent(lap_id=laps[0].id, driver_id=anna.id, team_id=team.id, record_type="TEAM_BEST", track_name=TRACK,
                               car_name="Crew #1", lap_time=t, previous_best=200.0))
        db.commit()
        return {"anna": anna.id, "ben": ben.id, "team": team.id, "report": f"sr:{anna.id}:{team.id}:{laps[1].id}"}


# ---------------------------------------------------------------- the bot's code as the role

class _Channel:
    def __init__(self):
        self.sent = []

    async def send(self, embed=None):
        self.sent.append(f"{embed.title} | {embed.description}")


class _Interaction:
    """What a slash command gets from Discord."""

    def __init__(self, user_id=42, channel_id=111, guild_id=1, **namespace):
        self.user = type("U", (), {"id": user_id})()
        self.channel_id, self.guild_id, self.answers = channel_id, guild_id, []
        self.response = self
        self.namespace = type("NS", (), namespace)()

    async def send_message(self, content, ephemeral=False):
        self.answers.append(content)


def test_the_real_bot_code_works_with_only_these_rights(world, monkeypatch):
    import discord_bot.bot as bot

    ids = _fill(world)
    world.apply()
    restricted = sessionmaker(autocommit=False, autoflush=False, bind=world.bot)
    channel = _Channel()
    monkeypatch.setattr(bot, "_db", restricted)
    monkeypatch.setattr(bot, "client", type("C", (), {"get_channel": staticmethod(lambda i: channel if i == 111 else None)})())
    monkeypatch.setenv("GARAGE16_DISCORD_DIGEST_S", "0")
    monkeypatch.setattr(bot, "_alive_written", 0.0)
    bot._name_cache.catalog = None
    bot._sr_done.clear()
    discord_link.failed_attempts.clear()

    def ask(command, *args, **who):
        interaction = _Interaction(**who)
        asyncio.run(command.callback(interaction, *args))
        [answer] = interaction.answers
        return answer

    # the loop: records, session reports, the sign of life; nothing is posted twice
    for _ in range(2):
        asyncio.run(bot._post_pending_events())
        asyncio.run(bot._post_session_reports())
    bot._record_alive()
    assert len(channel.sent) == 2 and "Anna" in channel.sent[0] and "Session report" in channel.sent[1], channel.sent
    assert world.owner_sql("select count(*) from record_events where announced_at is null") == [(0,)]
    assert world.owner_sql(f"select value like 'sent%' from app_settings where key = '{ids['report']}'") == [(True,)]
    assert len(world.owner_sql("select 1 from app_settings where key = 'bot:alive'")) == 1

    # the questions, with the suggestions while typing
    assert {c.value for c in asyncio.run(bot._suggest_tracks(_Interaction(), "sarthe"))} == {TRACK}
    assert {c.value for c in asyncio.run(bot._suggest_cars(_Interaction(track=TRACK), "por"))} == {CAR}
    assert "3:18.000" in ask(bot.pb, TRACK, CAR)
    assert "by Ben" in ask(bot.wr, TRACK, CAR)
    assert "**Crew**: 3:17.000 by Ben" in ask(bot.teambest, TRACK, CAR)
    assert "1. Ben" in ask(bot.leaderboard, TRACK, CAR) and "2. Anna" in ask(bot.leaderboard, TRACK, CAR)

    # linking and unlinking
    assert "invalid or expired" in ask(bot.link, "WRONG", user_id=77)
    assert "already linked to **Anna**" in ask(bot.link, "ABCD-EFGH", user_id=42)
    assert "Linked to driver **Ben**" in ask(bot.link, "ABCD-EFGH", user_id=77)
    assert world.owner_sql(f"select discord_user_id from drivers where id = {ids['ben']}") == [("77",)]
    assert "invalid or expired" in ask(bot.link, "ABCD-EFGH", user_id=78), "a code works once"
    world.owner_sql(f"insert into link_codes (code, kind, driver_id, expires_at) values ('JKLMNPQR', 'account', {ids['ben']}, now() + interval '3 hours')")
    assert "different Discord account" in ask(bot.link, "JKLMNPQR", user_id=78)
    world.owner_sql(f"insert into link_codes (code, kind, driver_id, expires_at) values ('STUVWXYZ', 'account', {ids['ben']}, now() + interval '3 hours')")
    assert "Unlinked from driver **Ben**" in ask(bot.unlink, user_id=77)
    assert "isn't linked" in ask(bot.unlink, user_id=77)
    assert "isn't linked yet" in ask(bot.pb, TRACK, CAR, user_id=77)

    # the channels
    assert "**Crew** team bests" in ask(bot.link_team, "crew1234", channel_id=222)
    assert "Garage16 Best records" in ask(bot.link_global, channel_id=222)
    assert "Garage16 Best records" in ask(bot.link_global, channel_id=333)
    assert "No team" in ask(bot.link_team, "NOPE")
    listed = ask(bot.channels)
    assert "team **Crew**" in listed and listed.count("global") == 2
    assert "no longer gets" in ask(bot.unlink_channel, "222") and "isn't registered" in ask(bot.unlink_channel, "222")
    assert world.owner_sql("select channel_id from discord_channels order by 1") == [("111",), ("333",)]


# ---------------------------------------------------------------- what it cannot do

def test_the_role_reads_no_password_token_mail_or_session(world):
    _fill(world)
    world.apply()
    assert world.as_bot("select id, display_name, discord_user_id from drivers where display_name = 'Anna'")[0][1:] == ("Anna", "42")
    for column in ("password_hash", "token_hash", "client_secret", "email", "is_locked", "llm_access"):
        world.denied(f"select {column} from drivers")
        world.denied(f"select 1 from drivers where {column} is null")       # not even by asking questions about it
    world.denied("select * from drivers")
    for table in ("sessions", "device_tokens", "password_reset_tokens", "email_verification_tokens", "api_keys", "audit_events", "upload_events"):
        if world.owner_sql(f"select to_regclass('public.{table}')") != [(None,)]:
            world.denied(f"select * from {table}")
    for sql in ("update drivers set password_hash = 'x'", "update drivers set display_name = 'x'", "update drivers set is_locked = false",
                "insert into drivers (display_name) values ('x')", "delete from drivers", "update laps set is_valid = true", "delete from laps",
                "update record_events set lap_time = 1", "update link_codes set driver_id = 1", "insert into link_codes (code) values ('x')",
                "update teams set invite_code = 'x'", "update team_memberships set role = 'owner'", "truncate discord_channels",
                "create table x (i int)", "alter table drivers disable trigger all", "select pg_read_file('/etc/passwd')",
                "select rolpassword from pg_authid", "copy drivers to '/tmp/x'"):
        world.denied(sql)
    assert world.as_bot("select rolsuper, rolcreaterole, rolcreatedb, rolbypassrls from pg_roles where rolname = current_user") == [(False,) * 4]


def test_the_role_sees_only_its_own_settings(world):
    ids = _fill(world)
    world.apply()
    before = dict(map(tuple, world.owner_sql("select key, value from app_settings")))["llm_access"]      # a migration sets it
    assert before != "all"
    assert world.as_bot("select key from app_settings") == [(ids["report"],)]
    assert world.as_bot("update app_settings set value = 'all' where key = 'llm_access'") == 0
    world.denied("insert into app_settings (key, value) values ('llm_access2', 'all')")
    assert dict(map(tuple, world.owner_sql("select key, value from app_settings")))["llm_access"] == before


def test_the_server_and_its_owner_are_not_affected_by_the_row_policy(world):
    """A managed PostgreSQL: the server's user owns the tables but is no superuser."""
    _fill(world)
    world.apply()
    owner = f"g16_ops_owner_{uuid.uuid4().hex[:6]}"
    world.owner_sql(f"create role {owner}")
    try:
        world.owner_sql(f"alter table app_settings owner to {owner}")
        with world.owner.connect() as c:
            c.execute(sa.text(f"set role {owner}"))
            assert c.execute(sa.text("select count(*) from app_settings")).scalar() >= 3
    finally:
        world.owner_sql(f"alter table app_settings owner to current_user; drop role {owner}")


# ---------------------------------------------------------------- again and again, migrations, the way back

def test_apply_repairs_and_new_things_stay_closed(world):
    _fill(world)
    world.apply().apply()
    world.owner_sql(f"grant select on drivers to {bot_role.ROLE}; grant update on laps to {bot_role.ROLE}; alter role {bot_role.ROLE} superuser")
    world.apply()
    world.denied("select password_hash from drivers")
    world.denied("update laps set is_valid = true")
    # a migration adds a column and a table: closed, without anybody thinking of it
    world.owner_sql("alter table drivers add column totp_secret text; create table vault (secret text)")
    world.denied("select totp_secret from drivers")
    world.denied("select secret from vault")
    # rights somebody gave to everybody would open it again: said loudly, and nothing is changed
    world.owner_sql("grant select on vault to public")
    r = world.command("--apply")
    assert r.returncode == 1 and "SELECT vault.secret" in r.stderr
    world.owner_sql("revoke select on vault from public")
    # a migration renames something the bot needs: loud, and the old rights stay
    world.owner_sql("alter table drivers rename column display_name to shown_name")
    r = world.command("--apply")
    assert r.returncode == 1 and "display_name" in r.stderr and PASSWORD not in r.stdout + r.stderr
    assert world.as_bot("select count(shown_name) from drivers") == [(2,)]


def test_a_new_password_counts_and_the_old_one_does_not(world):
    world.apply()
    r = world.command("--apply", GARAGE16_BOT_DB_PASSWORD="another-" + PASSWORD)
    assert r.returncode == 0
    world.bot.dispose()
    with pytest.raises(sa.exc.OperationalError, match="password authentication failed"):
        world.as_bot("select 1")
    fresh = sa.create_engine(_url(world.db, bot_role.ROLE, "another-" + PASSWORD))
    with fresh.connect() as c:
        assert c.execute(sa.text("select 1")).scalar() == 1
    fresh.dispose()


@pytest.mark.parametrize("password", ["", "short", "with space and more text", "p@ss:word/withsigns!!", "server"])
def test_unusable_passwords_are_refused_before_anything_happens(world, password):
    if password == "server":
        password = sa.engine.make_url(PG_URL).password
    r = world.command("--apply", GARAGE16_BOT_DB_PASSWORD=password)
    assert r.returncode == 2 and "GARAGE16_BOT_DB_PASSWORD" in r.stdout and (not password or password not in r.stdout)


def test_remove_is_the_way_back(world, migrated):
    _fill(world)
    world.apply()
    r = world.command("--remove")
    assert r.returncode == 0 and "Removed." in r.stdout, r.stdout + r.stderr
    assert world.owner_sql(f"select 1 from pg_roles where rolname = '{bot_role.ROLE}'") == []
    assert world.owner_sql("select relrowsecurity from pg_class where relname = 'app_settings'") == [(False,)]
    assert world.owner_sql("select 1 from pg_policies") == []
    assert "no role" in world.command("--remove").stdout
    # another database (the rollback point of a restore) still names the role: locked, and said so
    world.bot.dispose()
    world.bot = None
    world.apply()
    admin, template = migrated
    other = sa.create_engine(_url(template))
    with other.connect() as c:
        c.execute(sa.text(f"grant select on laps to {bot_role.ROLE}"))
        c.commit()
    r = world.command("--remove")
    with other.connect() as c:
        c.execute(sa.text(f"revoke all on laps from {bot_role.ROLE}"))
        c.commit()
    other.dispose()
    assert r.returncode == 0 and "still names it" in r.stdout, r.stdout + r.stderr
    assert world.owner_sql(f"select rolcanlogin from pg_roles where rolname = '{bot_role.ROLE}'") == [(False,)]


def test_a_dump_of_the_backup_scripts_restores_where_the_role_is_unknown(world, migrated):
    """backup.sh and backup-loop.sh dump --no-privileges; the row policy names no role. A dump with rights would stop
    a restore on a new machine ("role garage16_bot does not exist")."""
    for script in ("scripts/ops/backup.sh", "docker/backup-loop.sh"):
        [call] = re.findall(r"^[^#\n]*\bpg_dump (?!-line)[^\n]*\| gzip", (ROOT / script).read_text(), re.M)
        assert "--no-privileges" in call
    _fill(world)
    world.apply()
    dump = subprocess.run(["pg_dump", "--no-privileges", "-d", _text(_url(world.db).set(drivername="postgresql"))], capture_output=True, text=True, check=True).stdout
    assert bot_role.ROLE + ";" not in dump and "GRANT" not in dump and "CREATE POLICY" in dump
    admin, template = migrated
    copy = f"{template}_copy"
    with admin.connect() as c:
        c.execute(sa.text(f'CREATE DATABASE "{copy}"'))
    try:
        target = World(copy)
        r = subprocess.run(["psql", "-q", "-v", "ON_ERROR_STOP=1", "-d", _text(_url(copy).set(drivername="postgresql"))], input=dump, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        target.bot = sa.create_engine(_url(copy, bot_role.ROLE, PASSWORD))
        target.denied("select count(*) from laps")
        target.apply()                                      # what the entrypoint does when the server starts again
        assert target.as_bot("select count(*) from laps") == [(3,)]
        target.owner.dispose()
        target.bot.dispose()
    finally:
        with admin.connect() as c:
            c.execute(sa.text(f'DROP DATABASE "{copy}" WITH (FORCE)'))


# ---------------------------------------------------------------- the containers

def _entrypoint_url(**env):
    """The database address docker/entrypoint-discord-bot.sh makes; `python` is replaced by a stub that prints it."""
    script = (ROOT / "docker" / "entrypoint-discord-bot.sh").read_text().replace("exec python -m discord_bot.bot", 'echo "URL=$GARAGE16_DB_URL"')
    r = subprocess.run(["sh", "-c", script], capture_output=True, text=True,
                       env={"PATH": os.environ["PATH"], "DISCORD_BOT_TOKEN": "x", "POSTGRES_USER": "garage16", "POSTGRES_HOST": "db", **env})
    assert r.returncode == 0, r.stderr
    return r.stdout.split("URL=")[1].strip()


def test_the_bot_container_uses_the_role_only_when_it_is_switched_on():
    assert _entrypoint_url(POSTGRES_PASSWORD="main", GARAGE16_BOT_DB_PASSWORD="") == "postgresql+psycopg://garage16:main@db:5432/garage16"
    assert _entrypoint_url(POSTGRES_PASSWORD="main", GARAGE16_BOT_DB_PASSWORD="own") == "postgresql+psycopg://garage16_bot:own@db:5432/garage16"
    import yaml

    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    bot = services["discord_bot"]["environment"]
    assert bot["POSTGRES_PASSWORD"].startswith("${GARAGE16_BOT_DB_PASSWORD:-${POSTGRES_PASSWORD"), "with the role the server's password never enters the container"
    assert bot["GARAGE16_BOT_DB_PASSWORD"] == services["server"]["environment"]["GARAGE16_BOT_DB_PASSWORD"] == "${GARAGE16_BOT_DB_PASSWORD:-${LMU_GARAGE_BOT_DB_PASSWORD:-}}"
    entry = (ROOT / "docker" / "entrypoint.sh").read_text()
    assert entry.index("alembic upgrade head\n") < entry.index("server.ops.bot_role --apply") < entry.index("exec gosu garage uvicorn")
