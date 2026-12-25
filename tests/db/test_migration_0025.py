"""Migration 0025 (V1.0.6): laps.lock_spots — additive, reversible, the model matches it, and the rows that
exist stay "not computed" (NULL), never "nothing locked" ([])."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "alembic" / "versions" / "0025_lap_lock_spots.py").read_text(encoding="utf-8")


def _alembic(url, *args):
    env = {**os.environ, "GARAGE16_DB_URL": url, "GARAGE16_ENV": "development"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)


def _lap_columns(url):
    return {c["name"] for c in sa.inspect(sa.create_engine(url)).get_columns("laps")}


def _insert_lap(conn, lap_id):
    conn.execute(sa.text(
        "INSERT INTO laps (id, driver_id, track_name, car_name, session_type, lap_number, lap_time, sector_times, "
        "is_valid, client_claimed_valid, started_at, recorded_at, sample_count, telemetry_hash, telemetry_path, uploaded_at) VALUES "
        "(:id, 1, 'Le Mans', '499P', 10, 1, 200.0, :s, 1, 1, 0, 0, 100, :h, '/x', '2026-12-01 10:00:00')"),
        {"id": lap_id, "s": json.dumps([60.0, 70.0, 70.0]), "h": f"{lap_id:064d}"})


def test_it_follows_0024_only_adds_and_leaves_one_head(tmp_path):
    assert 'revision: str = "0025"' in TEXT and 'down_revision: Union[str, None] = "0024"' in TEXT
    upgrade = TEXT.split("def upgrade", 1)[1].split("def downgrade", 1)[0]
    assert "drop" not in upgrade.lower() and "add_column" in upgrade and "lock_spots" in upgrade and "nullable=True" in upgrade
    assert "drop_column" in TEXT.split("def downgrade", 1)[1], "the downgrade removes the column"
    heads = _alembic(f"sqlite:///{tmp_path / 'h.db'}", "heads")
    assert heads.returncode == 0 and heads.stdout.count("(head)") == 1   # V1.0.9: 0026 follows, still one head


def test_upgrade_keeps_the_laps_with_null_and_downgrade_removes_the_column(tmp_path):
    from server.core.models import Lap

    url = f"sqlite:///{tmp_path / 'm.db'}"
    assert _alembic(url, "upgrade", "0024").returncode == 0
    assert "lock_spots" not in _lap_columns(url)
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        cols = {c["name"]: c for c in sa.inspect(engine).get_columns("drivers")}
        required = [n for n, c in cols.items() if not c["nullable"] and c["default"] is None and n != "id"]
        values = {n: ("2026-12-01 10:00:00" if "at" in n else ("0" if "access" in n else "x")) for n in required}
        conn.execute(sa.text(f"INSERT INTO drivers (id, {', '.join(required)}) VALUES (1, {', '.join(':' + n for n in required)})"), values)
        _insert_lap(conn, 1)
        _insert_lap(conn, 2)
    up = _alembic(url, "upgrade", "0025")
    assert up.returncode == 0, up.stderr
    assert "0024 -> 0025" in up.stderr
    later = {"lap_time_source", "game_version"}          # 0027 (tests/db/test_migration_0027.py compares the model with the head)
    assert _lap_columns(url) == {c.name for c in Lap.__table__.columns} - later, "model = migration"
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM laps WHERE lock_spots IS NULL")).scalar() == 2, \
            "existing laps: NOT COMPUTED (NULL), not 'no lock-ups'"
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE laps SET lock_spots = :v WHERE id = 1"), {"v": json.dumps([{"wheel": "fl", "at": 1.0}])})
    down = _alembic(url, "downgrade", "0024")
    assert down.returncode == 0, down.stderr
    assert "lock_spots" not in _lap_columns(url)
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM laps")).scalar() == 2, "no lap lost by the downgrade"
    assert _alembic(url, "upgrade", "head").returncode == 0


def test_the_model_column_stores_none_as_sql_null(client):
    """JSON(none_as_null): a Python None is NULL in the database (NOT the JSON value null), so 'IS NULL' means
    'not computed' in every query — on SQLite and on PostgreSQL."""
    from server.core.database import SessionLocal
    from server.core.models import Lap
    from tests.helpers.v106_wp6 import add_driver, add_lap

    with SessionLocal() as db:
        d = add_driver(db)
        a = add_lap(db, d.id, lock_spots=None).id
        b = add_lap(db, d.id, lock_spots=[]).id
        c = add_lap(db, d.id, lock_spots=[{"wheel": "fl", "at": 1.0, "until": 2.0, "peak": -30.0}]).id
        db.commit()
        db.get(Lap, c).lock_spots = None
        db.commit()
        rows = dict(db.execute(sa.text("SELECT id, lock_spots IS NULL FROM laps WHERE id IN (:a, :b, :c)"), {"a": a, "b": b, "c": c}).all())
        assert [bool(rows[a]), bool(rows[b]), bool(rows[c])] == [True, False, True]
