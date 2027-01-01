"""Migration 0029 (V1.1): sign-in with services — there and back, drivers and sessions stay, tables = models. SQLite
always, PostgreSQL when GARAGE16_TEST_PG_ADMIN_URL is set."""
from __future__ import annotations

from datetime import datetime

import pytest
import sqlalchemy as sa

from tests.db.test_migration_0026 import ROOT, _alembic, _fill, url  # noqa: F401 — url: a fresh database of each kind

TABLES = {"driver_identities", "sign_in_flows", "client_sign_ins"}


def _before() -> str:
    text = (ROOT / "alembic" / "versions" / "0029_sign_in_services.py").read_text(encoding="utf-8")
    return text.split('down_revision: Union[str, None] = "', 1)[1][:4]      # 0027, or 0028 once that one is there


def _columns(engine, table):
    return {c["name"] for c in sa.inspect(engine).get_columns(table)}


def test_up_and_down(url):  # noqa: F811
    from server.core.models import Base

    _alembic(url, "upgrade", _before())
    engine = sa.create_engine(url)
    try:
        tables = set(sa.inspect(engine).get_table_names())
        sessions, codes = _columns(engine, "sessions"), _columns(engine, "link_codes")
        _fill(engine)
        with engine.begin() as conn:
            conn.execute(sa.text("INSERT INTO sessions (session_token_hash, driver_id, expires_at) VALUES ('h', 1, '2027-01-01')"))
        engine.dispose()
        _alembic(url, "upgrade", "0029")
        inspector = sa.inspect(engine)
        assert set(inspector.get_table_names()) == tables | TABLES
        for name in TABLES | {"sessions", "link_codes"}:
            table = Base.metadata.tables[name]
            assert _columns(engine, name) == {c.name for c in table.columns} - {"made_with", "admin_until"}, name      # 0032, 0033
            nullable = {c["name"]: c["nullable"] for c in inspector.get_columns(name)}
            assert name in ("sessions", "link_codes") or nullable == {c.name: c.nullable for c in table.columns}, name
            indexed = {tuple(i["column_names"]) for i in inspector.get_indexes(name)} | {tuple(u["column_names"]) for u in inspector.get_unique_constraints(name)}
            assert {(c.name,) for c in table.columns if c.index or c.unique} <= indexed, name
        now = datetime(2026, 12, 24)
        row = "INSERT INTO driver_identities (driver_id, provider, subject, created_at) VALUES (1, :p, :s, :t)"
        with engine.begin() as conn:
            conn.execute(sa.text(row), {"p": "google", "s": "1", "t": now})
            assert conn.execute(sa.text("SELECT reauth_at FROM sessions")).scalar() is None, "an old session has proven nothing"
        for provider, subject in (("google", "1"), ("google", "2")):    # the same account again; a second one of the service
            with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
                conn.execute(sa.text(row), {"p": provider, "s": subject, "t": now})
        engine.dispose()
        _alembic(url, "downgrade", _before())
        assert set(sa.inspect(engine).get_table_names()) == tables
        assert _columns(engine, "sessions") == sessions and _columns(engine, "link_codes") == codes
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM sessions")).scalar() == 1 and conn.execute(sa.text("SELECT count(*) FROM laps")).scalar() == 6
        engine.dispose()
        _alembic(url, "upgrade", "0029")
    finally:
        engine.dispose()
