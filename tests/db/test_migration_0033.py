"""Migration 0033 (V1.2.1.1): admins and team races. Only additions: nobody is an admin afterwards, laps and sessions stay, and the
way back leaves nothing. SQLite always, PostgreSQL when GARAGE16_TEST_PG_ADMIN_URL is set."""
from __future__ import annotations

import pytest
import sqlalchemy as sa

from tests.db.test_migration_0026 import _alembic, _fill, url  # noqa: F401 — url: a fresh database of each kind

TABLES = {"team_races", "team_race_parts"}


def _columns(engine, table):
    return {c["name"]: c["nullable"] for c in sa.inspect(engine).get_columns(table)}


def test_up_and_down(url):  # noqa: F811
    from server.core.models import Base

    _alembic(url, "upgrade", "0032")
    engine = sa.create_engine(url)
    try:
        tables, drivers, sessions = set(sa.inspect(engine).get_table_names()), _columns(engine, "drivers"), _columns(engine, "sessions")
        _fill(engine)
        with engine.begin() as conn:
            conn.execute(sa.text("INSERT INTO sessions (session_token_hash, driver_id, expires_at) VALUES ('h', 1, '2027-01-01')"))
        engine.dispose()
        _alembic(url, "upgrade", "0033")
        assert set(sa.inspect(engine).get_table_names()) == tables | TABLES
        for name in TABLES:
            table = Base.metadata.tables[name]
            assert _columns(engine, name) == {c.name: c.nullable for c in table.columns}, name
            indexed = {tuple(i["column_names"]) for i in sa.inspect(engine).get_indexes(name)}
            assert {(c.name,) for c in table.columns if c.index} <= indexed, name
        for name in ("drivers", "sessions"):
            assert set(_columns(engine, name)) == {c.name for c in Base.metadata.tables[name].columns}, name
        race = ("INSERT INTO team_races (owner_id, name, track_name, car_model, car_name, session_type, zero_at) "
                "VALUES (1, 'R', 'Monza', '499P', '499P #51', 10, 1.5)")
        part = "INSERT INTO team_race_parts (race_id, driver_id, anchor_at, proven, confirmed) VALUES (1, 1, 5, {0}, {0})".format(
            "true" if engine.dialect.name == "postgresql" else "1")
        with engine.begin() as conn:
            assert not conn.execute(sa.text("SELECT is_admin FROM drivers")).scalar(), "nobody is an admin by the update"
            assert conn.execute(sa.text("SELECT admin_until FROM sessions")).scalar() is None
            # a server from before this version does not know the new column
            conn.execute(sa.text("INSERT INTO drivers (id, display_name, token_hash, client_secret, is_locked, email_verified) VALUES "
                                 + ("(2, 'B', 'u', 'd', false, false)" if engine.dialect.name == "postgresql" else "(2, 'B', 'u', 'd', 0, 0)")))
            conn.execute(sa.text(race))
            conn.execute(sa.text(part))
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(sa.text(part))
        engine.dispose()
        _alembic(url, "downgrade", "0032")
        assert set(sa.inspect(engine).get_table_names()) == tables
        assert _columns(engine, "drivers") == drivers and _columns(engine, "sessions") == sessions
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM drivers")).scalar() == 2 and conn.execute(sa.text("SELECT count(*) FROM laps")).scalar() == 6
        engine.dispose()
        _alembic(url, "upgrade", "0033")
    finally:
        engine.dispose()
