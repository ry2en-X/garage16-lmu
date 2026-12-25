"""Migration 0030 (V1.1): reference_times — there and back, nothing else changes. SQLite always, PostgreSQL when
GARAGE16_TEST_PG_ADMIN_URL is set."""
from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Session

from tests.db.test_migration_0026 import _alembic, url  # noqa: F401 — url: a fresh database of each kind
from tests.helpers.ohne_speed_sheet import CLASSES, TRACKS, table, text


def test_up_and_down(url):  # noqa: F811
    from server.core.models import ReferenceTime
    from server.references import ohne_speed

    _alembic(url, "upgrade", "0030")
    engine = sa.create_engine(url)
    try:
        tables = set(sa.inspect(engine).get_table_names())
        assert {c["name"] for c in sa.inspect(engine).get_columns("reference_times")} == {c.name for c in ReferenceTime.__table__.columns}
        with Session(engine) as db:
            assert ohne_speed.refresh(db, lambda: text(table()), datetime(2026, 12, 24))["ok"] is True
            assert db.scalar(sa.select(sa.func.count()).select_from(ReferenceTime)) == CLASSES * len(TRACKS)
        engine.dispose()
        _alembic(url, "downgrade", "-1")
        assert set(sa.inspect(engine).get_table_names()) == tables - {"reference_times"}
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM app_settings WHERE key = 'references_ohne_speed'")).scalar() == 0, "the next upgrade fetches at once"
        engine.dispose()
        _alembic(url, "upgrade", "head")
        assert "reference_times" in sa.inspect(engine).get_table_names()
    finally:
        engine.dispose()
