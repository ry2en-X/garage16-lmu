"""
bot_role.py — the Discord bot's own database role, with only the rights it needs (V1.0.9).

Without it the bot signs in with the server's database user and could read everything. With
GARAGE16_BOT_DB_PASSWORD in .env it signs in as "garage16_bot": RIGHTS below is the complete list of what that
role may do. Of a driver it can read the id, the name and the Discord id — not the password hash, the tokens,
the client secret or the email; it has no access at all to web sessions, devices, reset links, API keys and the
audit log. In app_settings it sees only its own rows (SETTINGS_KEYS, a row policy), not the admin's settings.

docker/entrypoint.sh runs `--apply` after the migrations at EVERY start of the server. So it is one line in
.env and `docker compose up -d`, and nothing is forgotten later:
  * a new table or a new column of `drivers` is closed for the bot until it is added to RIGHTS;
  * if a migration removes or renames something in RIGHTS, --apply stops with an error (the old rights stay);
  * a restored backup holds no rights (scripts/ops/backup.sh dumps --no-privileges) and gets them here.
tests/ops/test_v109_bot_role.py runs the bot's real code as this role; a query that needs more fails there.

Everything happens in one transaction: the role has the whole list or what it had before.

    python -m server.ops.bot_role --apply      sets up / repairs the role (needs GARAGE16_BOT_DB_PASSWORD)
    python -m server.ops.bot_role --remove     removes the role (after the line was taken out of .env)

Exit codes: 0 done, 1 failed, 2 not possible (no password, not PostgreSQL).
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from typing import Dict, Optional, Tuple

from server.core.env import env

logger = logging.getLogger("garage16.bot_role")

ROLE = "garage16_bot"
SETTINGS_KEYS = ("sr:%", "bot:%")            # session reports to post, the bot's sign of life
POLICY = "garage16_bot_rows"                 # a new list of keys needs a new name here (_row_policy)

# table -> {right: columns, None = the whole table}. The whole table only where nothing in it is secret.
RIGHTS: Dict[str, Dict[str, Optional[Tuple[str, ...]]]] = {
    "drivers": {"SELECT": ("id", "display_name", "discord_user_id"), "UPDATE": ("discord_user_id",)},
    "laps": {"SELECT": None},
    "teams": {"SELECT": None},                                   # with the invite code: /link_team asks for it
    "team_memberships": {"SELECT": None},
    "record_events": {"SELECT": None, "UPDATE": ("announced_at",)},
    "discord_channels": {"SELECT": None, "INSERT": None, "UPDATE": ("team_id",), "DELETE": None},
    "link_codes": {"SELECT": None, "UPDATE": ("used_at", "expires_at")},
    "app_settings": {"SELECT": None, "INSERT": None, "UPDATE": ("value", "updated_at")},
}
SEQUENCES = ("discord_channels_id_seq",)


class RoleError(Exception):
    pass


def _password() -> str:
    value = (env("BOT_DB_PASSWORD") or "").strip()
    if not value:
        raise RoleError("GARAGE16_BOT_DB_PASSWORD is empty")
    # it becomes part of a database URL (docker/entrypoint-discord-bot.sh)
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,}", value):
        raise RoleError("GARAGE16_BOT_DB_PASSWORD must have at least 16 letters and digits (openssl rand -hex 24)")
    from server.core.database import engine

    if engine.url.username == ROLE:
        raise RoleError(f"the server itself signs in as {ROLE}")
    if value == engine.url.password:
        raise RoleError("GARAGE16_BOT_DB_PASSWORD must not be the server's database password")
    return value


def _exists(cur) -> bool:
    return cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone() is not None


def _revoke_all(cur) -> None:
    # revoking a right on a table also revokes it on its columns
    cur.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}")
    cur.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {ROLE}")
    cur.execute(f"REVOKE ALL ON SCHEMA public FROM {ROLE}")


def apply(connection, password: str) -> None:
    """`connection`: psycopg, as the server's database user. One transaction; raises on any problem."""
    from psycopg import sql

    with connection.transaction(), connection.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '15s'")
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('garage16_bot_role'))")
        # the password only reaches the database as its SCRAM hash, so it cannot end up in a server log
        secret = connection.pgconn.encrypt_password(password.encode(), ROLE.encode(), b"scram-sha-256").decode()
        verb = "ALTER" if _exists(cur) else "CREATE"
        cur.execute(sql.SQL(verb + f" ROLE {ROLE} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS "
                            "CONNECTION LIMIT 30 PASSWORD {}").format(sql.Literal(secret)))
        for (group,) in cur.execute("SELECT g.rolname FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid "
                                    "JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s", (ROLE,)).fetchall():
            cur.execute(sql.SQL(f"REVOKE {{}} FROM {ROLE}").format(sql.Identifier(group)))
        _revoke_all(cur)
        cur.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
        for table, rights in RIGHTS.items():
            for right, columns in rights.items():
                cur.execute(f"GRANT {right}{' (' + ', '.join(columns) + ')' if columns else ''} ON public.{table} TO {ROLE}")
        for sequence in SEQUENCES:
            cur.execute(f"GRANT USAGE ON SEQUENCE public.{sequence} TO {ROLE}")
        _row_policy(cur)
        problems = check(cur)
        if problems:
            raise RoleError("the role would have more rights than intended: " + ", ".join(problems))


def _row_policy(cur) -> None:
    """app_settings also holds the admin's switches. The policy names no role ("TO PUBLIC"), so a dump that
    holds it can be restored where the role does not exist; the owner of the table (the server) and superusers are
    not affected by it. Only touched when it is missing: enabling needs a short exclusive lock."""
    condition = " OR ".join(f"key LIKE '{pattern}'" for pattern in SETTINGS_KEYS)
    on = cur.execute("SELECT relrowsecurity FROM pg_class WHERE oid = 'public.app_settings'::regclass").fetchone()[0]
    have = cur.execute("SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'app_settings' "
                       "AND policyname = %s", (POLICY,)).fetchone()
    if not have:
        cur.execute(f"CREATE POLICY {POLICY} ON public.app_settings TO PUBLIC USING ({condition}) WITH CHECK ({condition})")
    if not on:
        cur.execute("ALTER TABLE public.app_settings ENABLE ROW LEVEL SECURITY")


def check(cur) -> list:
    """What the role can do beyond RIGHTS — through a grant to everybody, for example. Empty = nothing."""
    problems = []
    rows = cur.execute(
        "SELECT c.relname, a.attname, p.privilege FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
        "CROSS JOIN (VALUES ('SELECT'), ('INSERT'), ('UPDATE')) AS p(privilege) "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm') "
        "AND has_column_privilege(%s, c.oid, a.attnum, p.privilege)", (ROLE,)).fetchall()
    for table, column, right in rows:
        allowed = RIGHTS.get(table, {}).get(right, ())
        if allowed is not None and column not in allowed:
            problems.append(f"{right} {table}.{column}")
    for (table,) in cur.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
            "AND c.relkind IN ('r', 'p') AND has_table_privilege(%s, c.oid, 'DELETE, TRUNCATE')", (ROLE,)).fetchall():
        if "DELETE" not in RIGHTS.get(table, {}):
            problems.append(f"DELETE {table}")
    return sorted(problems)


def remove(connection) -> str:
    """The role, its rights and the row policy are gone afterwards; returns what to tell the operator."""
    from psycopg import errors

    with connection.transaction(), connection.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '15s'")
        cur.execute(f"DROP POLICY IF EXISTS {POLICY} ON public.app_settings")
        cur.execute("ALTER TABLE public.app_settings DISABLE ROW LEVEL SECURITY")
        if not _exists(cur):
            return "There was no role."
        cur.execute(f"ALTER ROLE {ROLE} NOLOGIN PASSWORD NULL")
        cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = %s", (ROLE,))
        cur.execute(f"DROP OWNED BY {ROLE}")
        try:
            with connection.transaction():
                cur.execute(f"DROP ROLE {ROLE}")
        except errors.DependentObjectsStillExist:
            # the rollback point of a restore (<db>_pre_restore_<stamp>) is a database of its own with the same rights
            return ("Removed from this database and locked. The empty role stays because another database (the "
                    "rollback point of a restore?) still names it.")
        return "Removed."


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m server.ops.bot_role", description=__doc__.split("\n\n")[0].strip())
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", action="store_true", help="set the role up with exactly the rights the bot needs")
    group.add_argument("--remove", action="store_true", help="remove the role and its rights")
    args = parser.parse_args(argv)

    from server.core.database import engine

    if engine.dialect.name != "postgresql":
        print("[bot-role] Only PostgreSQL knows roles; this database is " + engine.dialect.name + ".")
        return 2
    try:
        password = _password() if args.apply else ""
    except RoleError as exc:
        print(f"[bot-role] {exc}.")
        return 2
    raw = engine.raw_connection()
    try:
        connection = raw.driver_connection
        connection.autocommit = True         # apply() / remove() open their own transaction
        if args.remove:
            print(f"[bot-role] {remove(connection)}")
            return 0
        apply(connection, password)
        print(f"[bot-role] Role {ROLE} is set up: the bot reads and writes only what it needs.")
        return 0
    except Exception as exc:  # noqa: BLE001 — a command: say what is wrong, in one line
        print(f"[bot-role] FAILED, nothing was changed: {type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}", file=sys.stderr)
        return 1
    finally:
        raw.invalidate()
        raw.close()


if __name__ == "__main__":
    sys.exit(main())
