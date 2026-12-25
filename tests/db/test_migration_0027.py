"""Migration 0027 (V1.1): laps.lap_time_source and laps.game_version — additive, back and forth, the laps stay.
SQLite always, PostgreSQL when GARAGE16_TEST_PG_ADMIN_URL is set."""
from __future__ import annotations

import json

import sqlalchemy as sa

from tests.db.test_migration_0026 import _alembic, _fill, url  # noqa: F401 — url: a fresh database of each kind

NEW = {"lap_time_source", "game_version"}


def _columns(engine):
    return {c["name"] for c in sa.inspect(engine).get_columns("laps")}


def test_up_and_down_keep_the_laps(url):  # noqa: F811
    from server.core.models import Lap

    _alembic(url, "upgrade", "0026")
    engine = sa.create_engine(url)
    try:
        before = _columns(engine)
        assert not NEW & before
        _fill(engine)
        engine.dispose()
        assert "0026 -> 0027" in _alembic(url, "upgrade", "0027").stderr
        assert _columns(engine) == before | NEW
        with engine.begin() as conn:
            rows = conn.execute(sa.text("SELECT lap_time_source, game_version FROM laps")).all()
            assert len(rows) == 6 and set(rows) == {(None, None)}, "old laps: LMU's time, version unknown"
            conn.execute(sa.text("UPDATE laps SET lap_time_source = 'measured', game_version = 1410, is_valid = false WHERE id = 1"))
            conn.execute(sa.text("UPDATE laps SET review_status = 'not_scored' WHERE id = 2"))
            for lap_id, before_it in ((4, "not_scored"), (5, "cleared")):        # N4: what a release gives back
                conn.execute(sa.text("UPDATE laps SET review_status = 'quarantined', validation = :v WHERE id = :id"),
                             {"id": lap_id, "v": json.dumps({"status": "review", "quarantine": {"reason": "x", "previous_review_status": before_it}})})
        engine.dispose()
        _alembic(url, "downgrade", "0026")
        assert _columns(engine) == before
        with engine.connect() as conn:
            assert dict(conn.execute(sa.text("SELECT id, review_status FROM laps WHERE id < 4")).fetchall()) == {1: None, 2: "held", 3: None}, \
                "V1.0.9 would count a lap it does not know the status of"
            stored = dict(conn.execute(sa.text("SELECT id, validation FROM laps WHERE id IN (4, 5)")).fetchall())
            stored = {k: json.loads(v) if isinstance(v, str) else v for k, v in stored.items()}
            assert stored[4] == {"status": "review", "quarantine": {"reason": "x", "previous_review_status": "held"}}
            assert stored[5]["quarantine"]["previous_review_status"] == "cleared"
            laps = {r[0]: (bool(r[1]), r[2]) for r in conn.execute(sa.text("SELECT id, is_valid, lap_time FROM laps"))}
        assert laps == {1: (False, 100.0), **{i: (True, 100.0) for i in range(2, 7)}}, "the laps stay, the measured one still invalid"
        engine.dispose()
        _alembic(url, "upgrade", "head")
        assert NEW <= _columns(engine) == {c.name for c in Lap.__table__.columns}, "model = migrations"
    finally:
        engine.dispose()
